"""Evidence-grounded classification of differences between aligned instructions."""
from functools import lru_cache
from threading import Lock
import json
import re

import numpy as np

from y9c_review.paths import DATA

CLASSES = ('scope', 'threshold', 'wording')
LABELS = {
    'scope': 'Scope or classification',
    'threshold': 'Threshold or formula',
    'wording': 'Likely editorial',
    'review': 'Needs review',
}
MARGIN = 0.10
TRAINING = DATA / 'semantic_change_training.json'
_LOCK = Lock()


def evidence_pair(before, after):
    from y9c_review.comparison import word_diff

    diff = word_diff(before, after)
    excerpts, edits = [], []
    for side in ('before', 'after'):
        runs = diff[side]
        changes = [index for index, run in enumerate(runs) if run['changed']]
        edits.append(' … '.join(runs[index]['text'] for index in changes)[:360])
        windows = []
        for index in changes[:2]:
            left = runs[index - 1]['text'].split()[-11:] if index else []
            center = runs[index]['text'].split()[:35]
            right = runs[index + 1]['text'].split()[:11] if index + 1 < len(runs) else []
            windows.append(' '.join(left + center + right))
        if not windows:
            # Insertions/deletions can leave the opposite side without a changed run.
            # Use matching neighboring text supplied by the other side's edit window.
            counterpart = diff['after' if side == 'before' else 'before']
            first_edit = next((index for index, run in enumerate(counterpart) if run['changed']), None)
            if first_edit is None:
                continue
            neighbors = []
            if first_edit:
                neighbors.extend(counterpart[first_edit - 1]['text'].split()[-15:])
            if first_edit + 1 < len(counterpart):
                neighbors.extend(counterpart[first_edit + 1]['text'].split()[:15])
            windows.append(' … '.join(' '.join(neighbors[offset:offset + 15]) for offset in range(0,len(neighbors),15)))
        excerpts.append(' … '.join(windows)[:900])
    return {
        'before': excerpts[0] if len(excerpts) == 2 else '',
        'after': excerpts[1] if len(excerpts) == 2 else '',
        'removed': edits[0], 'added': edits[1],
    }


def _features(model, pairs):
    from y9c_review.train import _encode

    texts = []
    for pair in pairs:
        texts.extend([
            'Earlier instruction: '+pair['before'][:450]+' Revised instruction: '+pair['after'][:450],
            pair['removed'], pair['added'],
        ])
    vectors = _encode(model, texts).reshape(len(pairs), 3, -1)
    joint, removed, added = vectors.transpose(1, 0, 2)
    return np.concatenate((joint, removed, added, np.abs(removed - added)), axis=1)


@lru_cache(maxsize=1)
def _head(model):
    pairs = json.loads(TRAINING.read_text(encoding='utf-8'))['pairs']
    features = _features(model, [evidence_pair(*pair) for label in CLASSES for pair in pairs[label]])
    targets = np.repeat(np.eye(len(CLASSES)), [len(pairs[label]) for label in CLASSES], axis=0)
    # Dual ridge solution keeps the solve proportional to the small training set.
    centered = features - features.mean(axis=0)
    weights = centered.T @ np.linalg.solve(centered @ centered.T + np.eye(len(features)) * .25, targets - targets.mean(axis=0))
    return features.mean(axis=0), weights, targets.mean(axis=0)


def classify_changes(changes, model=None):
    results, pending = {}, []
    for change in changes:
        key = change['key']
        if change['alignment'] != 'matched_item' or not change.get('before') or not change.get('after'):
            results[key] = {
                'category': 'review', 'label': LABELS['review'],
                'reason': 'Verify the section match before classifying the wording change.',
            }
            continue
        pair = evidence_pair(change['before']['text'], change['after']['text'])
        if not (pair['removed'] or pair['added']):
            continue
        pending.append((key, pair))
    if not pending:
        return results

    if model is None:
        from y9c_review.document_model import encoder
        model = encoder()
    with _LOCK:
        center, weights, intercept = _head(model)
        scores = (_features(model, [pair for _, pair in pending]) - center) @ weights + intercept
    for (key, pair), row in zip(pending, scores):
        first, second = np.argsort(row)[-2:][::-1]
        margin = float(row[first] - row[second])
        category = CLASSES[first] if margin >= MARGIN else 'review'
        results[key] = {
            'category': category, 'label': LABELS[category],
            'reason': 'The top two categories scored too closely to present a classification.' if category == 'review'
                      else 'Model suggestion based on the paired excerpts and the detected wording change.',
            'margin': round(margin, 3), 'evidence': pair,
            'baseline_label': LABELS[lexical_baseline(pair)],
        }
    return results


def lexical_baseline(pair):
    """A simple comparison baseline using changed terms and numeric units."""
    import difflib

    removed, added = pair['removed'].casefold(), pair['added'].casefold()
    if re.sub(r'\W+', '', removed) == re.sub(r'\W+', '', added):
        return 'wording'
    if re.search(r'\$\s*\d|\d[\d.,]*\s*percent|\d[\d.,]*\s*%', removed+' '+added):
        return 'threshold'
    if difflib.SequenceMatcher(None, removed, added).ratio() >= .8:
        return 'wording'
    return 'scope'
