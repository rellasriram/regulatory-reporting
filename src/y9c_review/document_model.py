"""Local transformer ranking over newly uploaded evidence, independent of demo labels."""
from functools import lru_cache
from threading import Lock

MODEL_NAME = 'sentence-transformers/all-MiniLM-L6-v2'
MODEL_REVISION = '1110a243fdf4706b3f48f1d95db1a4f5529b4d41'


class ModelUnavailable(RuntimeError):
    """The pinned encoder could not be initialized from the local cache."""


_LOCK = Lock()
_ENCODER_INIT = Lock()

@lru_cache(maxsize=1)
def _cached_encoder():
    from sentence_transformers import SentenceTransformer
    # No implicit network downloads during an analyst run.
    import torch
    device = 'mps' if torch.backends.mps.is_available() else 'cpu'
    try:
        return SentenceTransformer(
            MODEL_NAME, revision=MODEL_REVISION, device=device, local_files_only=True,
        )
    except (OSError, RuntimeError, ValueError) as exc:
        raise ModelUnavailable('Unable to initialize the pinned MiniLM encoder.') from exc


def encoder():
    # functools caching does not suppress concurrent first-load calls.
    with _ENCODER_INIT:
        return _cached_encoder()


def rank_impacts(before, after, key):
    from y9c_review.documents import compare, get_document
    result = compare(before, after)
    change = next((c for c in result['changes'] if c['key'] == key), None)
    if not change:
        raise ValueError('This section has no text changes in the selected comparison.')
    # Use changed lines rather than the unchanged bulk of a long instruction.
    changed = '\n'.join(line[1:] for line in change['diff'].splitlines() if line.startswith(('+', '-')) and not line.startswith(('+++', '---')))
    sections = [s for s in get_document(after)['sections'] if s['item'] and s['key'] != key]
    if not sections:
        return {'model': 'all-MiniLM-L6-v2', 'results': [], 'method': 'No other extracted line items available.'}
    with _LOCK:
        model = encoder()
        vectors = model.encode([changed[:3000]] + [(s['title'] + ' ' + s['text'])[:1400] for s in sections], normalize_embeddings=True, show_progress_bar=False)
    scores = vectors[1:] @ vectors[0]
    order = scores.argsort()[::-1][:8]
    return {'model': 'sentence-transformers/all-MiniLM-L6-v2',
            'method': 'Frozen transformer cosine similarity over changed text and extracted instruction passages. Truncated model context; relevance candidates, not verified dependencies or calibrated probabilities.',
            'results': [{**{k: sections[int(i)][k] for k in ('key', 'schedule', 'part', 'item', 'title', 'page')}, 'score': round(float(scores[i]), 3)} for i in order]}
