"""Proposal-aligned live relevance ranking: frozen MiniLM + learned pair head.

The head uses dictionary-to-item pairs (the proposal's limited-label fallback).
It is not claimed to be trained or independently validated on unseen notices.
"""
from functools import lru_cache
import hashlib
import json
import logging
import random
import re
import time
from threading import Lock
import numpy as np
from y9c_review.paths import PROCESSED

_LOCK=Lock()
_BUNDLE={}

def bundle():
    from y9c_review.catalog import load_catalog,review_lines
    from y9c_review.document_model import encoder
    from y9c_review.train import Head,_train_head,_pairs,SEED
    import torch
    lines=review_lines(load_catalog())
    signature=hashlib.sha256(json.dumps([(l['id'],l['query_text_stripped'],l['doc_text_stripped']) for l in lines]).encode()).hexdigest()[:16]
    if _BUNDLE.get('signature')==signature:return _BUNDLE
    model=encoder()
    texts=[l['query_text_stripped'] for l in lines]+[l['doc_text_stripped'] for l in lines]
    bank=PROCESSED/('review-vectors-'+signature+'.npz');checkpoint=PROCESSED/('review-head-'+signature+'.pt')
    if bank.exists():
        with np.load(bank,allow_pickle=False) as f:vectors=f['vectors']
    else:
        vectors=model.encode(texts,normalize_embeddings=True,show_progress_bar=False,convert_to_numpy=True)
        PROCESSED.mkdir(parents=True,exist_ok=True);np.savez_compressed(bank,vectors=vectors)
    if checkpoint.exists():
        head=Head(vectors.shape[1]);head.load_state_dict(torch.load(checkpoint,map_location='cpu',weights_only=True));head.eval()
    else:
        torch.manual_seed(SEED)
        head=_train_head(vectors[:len(lines)],vectors[len(lines):],_pairs(len(lines),random.Random(SEED)))
        torch.save(head.state_dict(),checkpoint)
    _BUNDLE.update(signature=signature,model=model,head=head,lines=lines,docs=vectors[len(lines):])
    return _BUNDLE

@lru_cache(maxsize=8)
def _prepared_vectors(model, texts):
    return model.encode(texts, normalize_embeddings=True, show_progress_bar=False, convert_to_numpy=True)


def score_breakdown(head, query, field, logit):
    """Exact additive decomposition of the linear head for one embedding pair."""
    weights = head.lin.weight.detach().cpu().numpy()[0]
    bias = head.lin.bias.detach().cpu().item()
    query_weights, field_weights, difference_weights = np.split(weights, 3)
    gap = np.abs(query - field)
    return {
        'dimensions': int(query.size),
        'query_preview': query[:8].tolist(),
        'field_preview': field[:8].tolist(),
        'cosine': float(query @ field),
        'mean_absolute_gap': float(gap.mean()),
        'query_contribution': float(query @ query_weights),
        'field_contribution': float(field @ field_weights),
        'gap_contribution': float(gap @ difference_weights),
        'bias': float(bias),
        'logit': float(logit),
    }


def graph_ranking_fields(graph):
    """Rank the same MDRM identifiers that appear in the selected instruction graph."""
    from y9c_review.textutil import strip_identifiers

    lines = []
    source = graph['section']
    for row in graph['items']:
        code = row['code']
        refs = row.get('references', [])
        matching = next((ref for ref in refs if ref.get('schedule') == source.get('schedule')
                         and ref.get('item') == source.get('item')), None)
        ref = (matching if row['basis'] == 'direct_item' else None) or row.get('supporting_passage') or next(
            (item for item in refs if item.get('item') and item.get('kind') == 'form'),
            next(iter(refs), {}),
        )
        metadata = graph['field_metadata'].get(code, {})
        label = metadata.get('name') or ref.get('title') or code
        description = ' '.join(dict.fromkeys(part for part in (
            label, metadata.get('excerpt'), ref.get('title'), ref.get('text'),
        ) if part))
        stripped = strip_identifiers(description)[:1800].strip()
        if stripped:
            lines.append({
                'id': code, 'series': [{'code': code}], 'schedule': row['schedule'],
                'line_number': ref.get('item', ''), 'caption': label, 'doc_text_stripped': stripped,
                'query_text': description, 'association_basis': row['basis'], 'change_keys': row['change_keys'],
            })
    return lines


def annotate_changes(changes, model=None):
    from y9c_review.semantic_change import classify_changes

    classifications = classify_changes(changes, model)
    return [{**change, 'semantic_change':classifications.get(change['key'])} for change in changes]


def analyze(body):
    from y9c_review.document_model import ModelUnavailable

    try:
        return _analyze(body)
    except ModelUnavailable:
        logging.getLogger(__name__).exception('MiniLM is unavailable for change analysis')
        return _analyze(body, use_model=False)


def _analyze(body, *, use_model=True):
    from y9c_review.changes import load_changes
    from y9c_review.documents import compare,get_document
    from y9c_review.textutil import strip_identifiers,content_tokens
    from y9c_review.train import _logits
    from y9c_review.implementation import current as implementation
    started=time.perf_counter();chunks=[];changes=[];document=body.get('after');baseline=body.get('before');notice_id=body.get('notice')
    change_key = body.get('change_key') if body.get('mode') == 'versions' else None
    field_graph = None
    if body.get('mode')=='versions':
        if not document or not baseline or document==baseline:raise ValueError('Choose two different report versions.')
        if change_key:
            from y9c_review.comparison import section_pair, alignment
            _, _, previous, selected, delta = section_pair(baseline, document, change_key)
            if delta['wording_changed']:
                changes = [{'key':change_key, 'before':previous, 'after':selected,
                            'alignment':alignment(previous, selected, delta)[0]}]
        else:
            result = compare(baseline, document)
            changes = [c for c in result['changes'] if c['wording_changed']]
        for c in changes:
            from y9c_review.comparison import word_diff
            # Comparison rows expose a human-readable diff preview, not word runs.
            diff=word_diff((c.get('before') or {}).get('text',''),(c.get('after') or {}).get('text',''))
            for side in ('after','before'):
                s=c.get(side)
                if not s:continue
                text=' '.join(run['text'] for run in diff[side] if run['changed'])
                # Preserve small but material edits (thresholds, dates, negations) with section context.
                if text.strip() and len(text)<=40:text='Changed wording: '+text+' Section context: '+s['text'][:2000]
                words=text.split()
                for offset in range(0,len(words),140):
                    excerpt=' '.join(words[offset:offset+180])
                    if len(excerpt)>40:chunks.append({'text':excerpt,'label':s['schedule']+' '+(s['item'] or 'general guidance'),'document':document if side=='after' else baseline,'page':s['page'],'key':s['key'],'side':side,'alignment':c['alignment']})
        title=get_document(baseline)['document']['version']+' → '+get_document(document)['document']['version']
        if not change_key:
            # Ambiguous alignment can still be reviewed. Only matched numbered
            # instructions drive the report-wide ranking shown for triage.
            chunks = [chunk for chunk in chunks if chunk['alignment'] == 'matched_item']

    else:
        notices=load_changes();notice=notices.get(notice_id)
        text=str(body.get('text') or '').strip()
        if text:
            if len(text)>30000:raise ValueError('Use at most 30,000 characters of change guidance.')
            for offset in range(0,len(text.split()),140):chunks.append({'text':' '.join(text.split()[offset:offset+180]),'label':'Supplied change guidance'})
            title='Supplied change guidance'
        elif notice:
            chunks=[{'text':p['text'],'label':p['label']} for p in notice['passages']];title=notice['tab_title']
        else:raise ValueError('Choose a notice or enter change guidance.')
    if not use_model:
        from y9c_review.mdrm_impact import documented_field_graph, overview

        if document and baseline and changes:
            evidenced_keys = {chunk['key'] for chunk in chunks}
            evidenced_changes = [change for change in changes if change['key'] in evidenced_keys]
            field_graph = documented_field_graph(evidenced_changes, document, baseline)
        return {
            'title': title, 'items': [], 'changes': changes if not change_key else [],
            'change_key': change_key, 'field_graph': field_graph,
            'mdrm_impacts': overview(changes, document) if document and changes and not change_key else None,
            'document': document, 'baseline': baseline, 'model_unavailable': True,
            'elapsed_ms': round((time.perf_counter() - started) * 1000),
            'message': ('Document comparison is available. Model ranking and classification are temporarily unavailable.'
                        if body.get('mode') == 'versions' else 'Model ranking is temporarily unavailable.'),
        }
    if not chunks:return {'title':title,'items':[],'changes':annotate_changes(changes) if changes and not change_key else [],'elapsed_ms':round((time.perf_counter()-started)*1000),'message':('No reliably matched instruction passages were available to rank.' if changes else 'No wording differences were detected. No ranking was generated.')}
    total_chunks = len(chunks)
    scoped_lines = None
    if body.get('mode') == 'versions':
        from collections import defaultdict
        from y9c_review.mdrm_impact import documented_field_graph
        by_change = defaultdict(list)
        for chunk in chunks:
            if len(by_change[chunk['key']]) < 4:
                by_change[chunk['key']].append(chunk)
        evidenced_changes = [change for change in changes if change['key'] in by_change]
        field_graph = documented_field_graph(evidenced_changes, document, baseline)
        scoped_lines = graph_ranking_fields(field_graph)
        linked_keys = {key for line in scoped_lines for key in line['change_keys']}
        chunks = [chunk for key, selected_chunks in by_change.items() if key in linked_keys for chunk in selected_chunks]
        if not scoped_lines:
            return {'title':title,'items':[],'changes':annotate_changes(changes) if not change_key else [],
                    'change_key':change_key,'field_graph':field_graph,'document':document,'baseline':baseline,
                    'elapsed_ms':round((time.perf_counter()-started)*1000),
                    'message':'No documented reporting fields with text were found for this comparison.'}
    else:
        chunks = chunks[:48]
    prepared = tuple(strip_identifiers(chunk['text'])[:2000] for chunk in chunks)
    with _LOCK:
        b = bundle().copy()
        lines = scoped_lines if scoped_lines is not None else b['lines']
        docs = _prepared_vectors(b['model'], tuple(line['doc_text_stripped'] for line in lines)) if scoped_lines is not None else b['docs']
        vectors = _prepared_vectors(b['model'], prepared)
        if scoped_lines is not None:
            # Score each field only against the passages that cite or map to it.
            from collections import defaultdict
            positions = defaultdict(list)
            for index, chunk in enumerate(chunks):
                positions[chunk['key']].append(index)
            pairs = [
                (query_index, field_index)
                for field_index, line in enumerate(lines)
                for key in line['change_keys'] for query_index in positions[key]
            ]
            query_indices, field_indices = np.asarray(pairs, dtype=int).T
            scores = _logits(b['head'], vectors[query_indices], docs[field_indices])
            best = np.full(len(lines), -np.inf)
            best_passage = np.zeros(len(lines), dtype=int)
            cosines = np.full(len(lines), -np.inf)
            similarities = np.sum(vectors[query_indices] * docs[field_indices], axis=1)
            for query_index, field_index, score, cosine in zip(query_indices, field_indices, scores, similarities):
                if score > best[field_index]:
                    best[field_index] = score
                    best_passage[field_index] = query_index
                cosines[field_index] = max(cosines[field_index], cosine)
        else:
            shape = (len(vectors), len(docs), vectors.shape[1])
            queries = np.broadcast_to(vectors[:, None, :], shape).copy()
            definitions = np.broadcast_to(docs[None, :, :], shape).copy()
            logits = _logits(b['head'], queries, definitions)
            best = logits.max(axis=0)
            best_passage = logits.argmax(axis=0)
            cosines = (vectors @ docs.T).max(axis=0)
    asked=set(content_tokens(' '.join(c['text'] for c in chunks)))
    overlap=[len(asked & set(content_tokens(l['doc_text_stripped']))) for l in lines]
    keyword_order=sorted(range(len(overlap)),key=lambda i:-overlap[i]);keyword_rank={i:p+1 for p,i in enumerate(keyword_order)}
    candidate_doc=get_document(document) if document else None
    implemented = (implementation({'document':document,**({'baseline':baseline} if baseline else {})})
                   if not change_key else {'results':[], 'run_id':None, 'sample_data':True})
    items=[]
    for position,i in enumerate(np.argsort(-best),1):
        line=lines[int(i)];codes=[s['code'] for s in line['series']];passage=chunks[int(best_passage[i])]
        section=next((s for s in (candidate_doc or {}).get('sections',[]) if s['schedule']==line['schedule'] and s['item']==line['line_number']),None)
        impacts=[r for r in implemented['results'] if r['code'] in codes]
        passage_index = int(best_passage[i])
        ranking_query = prepared[passage_index]
        breakdown = score_breakdown(b['head'], vectors[passage_index], docs[i], best[i])
        ranking_definition = line['doc_text_stripped']
        passage_tokens = content_tokens(ranking_query)
        field_tokens = set(content_tokens(ranking_definition))
        shared_terms = list(dict.fromkeys(token for token in passage_tokens if token in field_tokens))[:8]

        tasks=['Verify the guidance against the cited source and confirm applicability.']
        if impacts:
            tasks+=['Review the supplied calculation mapping and affected source fields.','Reconcile record-level differences and test the reporting output.']
        else:tasks+=['Attach an implementation mapping before assessing data impact.']
        items.append({'id':line['id'],'rank':position,'association_basis':line.get('association_basis'),'schedule':line['schedule'],'item':line['line_number'],'title':line['caption'],'codes':codes,'score':round(float(1/(1+np.exp(-np.clip(best[i],-50,50)))),4),'cosine':round(float(cosines[i]),4),'keyword_rank':keyword_rank[int(i)],'shared_terms':shared_terms,'score_breakdown':breakdown,'ranking_query':ranking_query,'ranking_definition':ranking_definition,'passage':passage,'instruction':{'document':document,'page':section['page'],'key':section['key'],'text':section['text']} if section else None,'dictionary':line['query_text'],'impacts':impacts,'tasks':tasks})
    from y9c_review.mdrm_impact import overview
    attributed=overview(changes,document) if document and changes and not change_key else {'items':[],'dictionary_count':0}
    reviewed = annotate_changes(changes,b['model']) if changes and not change_key else []
    return {'mdrm_impacts':attributed,'title':title,'items':items,'changes':reviewed,'change_key':change_key,'field_graph':field_graph,'model':'all-MiniLM-L6-v2 + PyTorch classification head','method':'Frozen transformer; dictionary-pair-trained head; identifiers removed. Scores are not calibrated probabilities.','training':str(len(b['lines']))+' catalog items; description-to-item matching fallback. Notice relevance remains a separate evaluation task.','scored_chunks':len(chunks),'total_chunks':total_chunks,'candidate_count':len(items),'elapsed_ms':round((time.perf_counter()-started)*1000),'document':document,'baseline':baseline,'run_context':implemented['run_id'],'sample_data':implemented['sample_data']}
