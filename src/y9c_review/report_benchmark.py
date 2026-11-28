"""Evaluate report-wide MDRM retrieval against the existing case-study labels."""

from collections import defaultdict
from math import ceil
import random
import re

import numpy as np
import torch

from y9c_review.catalog import load_mdrm, review_lines
from y9c_review.documents import CODE
from y9c_review.labels import gold_for, load_labels
from y9c_review.textutil import content_tokens, strip_identifiers
from y9c_review.train import MODEL_NAME, SEED, _bm25, _encode, _logits, _pairs, _train_head


def report_candidates(form, inventory):
    """Keep form attribution and appendix-only candidates distinguishable."""
    references = defaultdict(list)
    for section in form['sections']:
        for code in set(section['explicit_codes']):
            references[code].append({
                field: section[field] for field in ('schedule', 'part', 'item', 'title', 'page')
            })
    definitions = load_mdrm(set(references) | {entry['code'] for entry in inventory['items']})
    candidates = {}
    for entry in inventory['items']:
        code = entry['code']
        refs = references[code]
        if not refs and not entry['explicit']:
            continue
        description = strip_identifiers(' '.join(dict.fromkeys([
            definitions.get(code, {}).get('name', ''),
            *(ref['title'] for ref in refs),
            *(ref['title'] for ref in entry['references'] if not refs),
        ]))).strip()
        candidates[code] = {'text': description, 'form_references': refs}
    public_inputs = {
        entry['code']: {
            code for check in entry.get('validation_checks', []) for code in check['referenced_codes']
            if code in candidates and code != entry['code']
        }
        for entry in inventory['items'] if entry['code'] in candidates
    }
    for code, inputs in public_inputs.items():
        candidates[code]['validation_inputs'] = sorted(inputs)
    return candidates


def ranking_metrics(order, gold):
    ranks = {code: rank for rank, code in enumerate(order, 1)}
    matched = {
        line: min((ranks[code] for code in codes if code in ranks), default=None)
        for line, codes in sorted(gold.items())
    }
    found = sorted(rank for rank in matched.values() if rank is not None)
    target = ceil(.8 * len(gold))
    return {
        'top_10': order[:10],
        'matched_line_ranks': matched,
        'labeled_line_recall_at_10': sum(rank <= 10 for rank in found) / len(gold) if gold else None,
        'mdrms_to_open_for_80_percent_labeled_line_recall': found[target - 1] if target and len(found) >= target else None,
        'flags_in_zero_action_case': min(10, len(order)) if not gold else None,
    }


def evaluate(candidates, cases, catalog, model):
    lines = review_lines(catalog)
    training_queries = _encode(model, [line['query_text_stripped'] for line in lines])
    training_docs = _encode(model, [line['doc_text_stripped'] for line in lines])
    torch.manual_seed(SEED)
    head = _train_head(training_queries, training_docs, _pairs(len(lines), random.Random(SEED)))
    codes = sorted(candidates)
    corpus = [candidates[code]['text'] for code in codes]
    embeddings = _encode(model, corpus)
    positions = {code: index for index, code in enumerate(codes)}
    contextual = embeddings.copy()
    graph_covered = 0
    for i, code in enumerate(codes):
        neighbors = [positions[neighbor] for neighbor in candidates[code].get('validation_inputs', [])
                     if neighbor in positions]
        if neighbors:
            # Fixed one-hop aggregation. Keep the original field definition dominant.
            vector = .75 * embeddings[i] + .25 * embeddings[neighbors].mean(axis=0)
            contextual[i] = vector / max(float(np.linalg.norm(vector)), 1e-12)
            graph_covered += 1
    tokens = [content_tokens(item) for item in corpus]
    catalog_codes = {line['id']: [series['code'] for series in line['series']] for line in lines}
    labels = load_labels()
    def rank(queries):
        query_embeddings = _encode(model, queries)
        lexical = np.asarray([_bm25(content_tokens(query), tokens) for query in queries]).max(axis=0)
        semantic = (embeddings @ query_embeddings.T).max(axis=1)
        graph_semantic = (contextual @ query_embeddings.T).max(axis=1)
        learned = np.stack([
            _logits(head, np.repeat(query[None, :], len(codes), axis=0), embeddings)
            for query in query_embeddings
        ]).max(axis=0)
        return {
            name: [codes[i] for i in sorted(range(len(codes)), key=lambda i: (-scores[i], codes[i]))]
            for name, scores in (('bm25', lexical), ('cosine', semantic), ('learned_head', learned), ('graph_context_cosine', graph_semantic))
        }

    results = {}
    for case_id, case in cases.items():
        passages = [passage['text'] for passage in case['passages']]
        queries = [strip_identifiers(passage) for passage in passages]
        methods = rank(queries)
        explicit = {code for passage in passages for code in CODE.findall(passage)}
        methods['head_with_explicit_codes'] = sorted(
            methods['learned_head'], key=lambda code: code not in explicit
        )
        # This gate uses supplied lifecycle metadata. It is separate from text ranking.
        methods['head_with_lifecycle_gate'] = (
            [] if case['status'] == 'not_in_effect' else methods['head_with_explicit_codes']
        )
        gold = {line: catalog_codes[line] for line in gold_for(case_id, labels)}
        robustness = {}
        if gold:
            # Apply extraction artifacts after identifier removal and hold the candidates,
            # labels, and fitted head fixed. Keep explicit-code and lifecycle gates out
            # of this comparison so the results isolate the text scoring stage.
            variants = {
                'word_wrap_hyphenation': [
                    re.sub(r'\b([A-Za-z]{5})([A-Za-z]{7,})\b', r'\1-\n\2', query)
                    for query in queries
                ],
                'repeated_page_header': [
                    'Board of Governors of the Federal Reserve System\n'
                    'Financial Statements for Holding Companies\n' + query
                    for query in queries
                ],
            }
            for name, perturbed_queries in variants.items():
                robustness[name] = {
                    method: {
                        **ranking_metrics(order, gold),
                        'top_10_retained': len(set(order[:10]) & set(methods[method][:10])),
                        'clean_recall_at_10': ranking_metrics(
                            methods[method], gold
                        )['labeled_line_recall_at_10'],
                    }
                    for method, order in rank(perturbed_queries).items()
                }
        results[case_id] = {
            'source': case['cite'],
            'lifecycle_status': case['status'],
            'unresolved_labeled_lines': [line for line, series in gold.items() if not set(series) & candidates.keys()],
            'methods': {name: ranking_metrics(order, gold) for name, order in methods.items()},
            'robustness': robustness,
        }
    return {
        'model': MODEL_NAME,
        'candidate_count': len(codes),
        'training_line_count': len(lines),
        'graph_context': {
            'targets_with_validation_inputs': graph_covered,
            'neighbor_weight': .25,
            'protocol': (
                'One-hop aggregation mixes MiniLM field embeddings with the mean of their published '
                'validation input embeddings and renormalizes. Cosine is the matched text-only baseline. '
                'Edges are directed from check target to input, with no label-derived edges or fitted graph weights.'
            ),
        },
        'protocol': (
            'The head trains on dictionary-to-item pairs. Each notice ranks the same pinned report '
            'MDRM pool. A labeled line is found when one of its catalog MDRMs is retrieved. '
            'Unmatched labels stay in the recall denominator. Labels cover the original study scope, '
            'so other positive-case suggestions are unjudged. The cases are a small retrospective '
            'study, and the lifecycle gate uses supplied status metadata.'
        ),
        'robustness_protocol': (
            'Synthetic hyphenated line wraps and repeated page headers are applied to identifier-stripped '
            'queries in labeled cases. Candidate descriptions, gold labels and fitted weights stay fixed. '
            'Top-ten retention counts shared field IDs versus each method’s clean ranking. '
            'These stress tests measure sensitivity to simulated extraction artifacts.'
        ),
        'cases': results,
    }
