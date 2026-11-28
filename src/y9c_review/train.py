"""Train the ranking head and write scores the review screen reads.

The Federal Register notices are not in the training pairs. The head learns
which catalog line a dictionary description belongs to, then ranks an unseen
notice against those lines. That is the proposal's fallback when one notice
cannot be both the training set and the held-out change.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import math
import random
from collections import Counter

import numpy as np
import torch
from torch import nn

from y9c_review.catalog import load_catalog, review_lines
from y9c_review.changes import load_changes
from y9c_review.labels import gold_for, is_relevant, load_labels
from y9c_review.paths import METRICS_PATH, PROCESSED, SCORES_PATH
from y9c_review.textutil import content_tokens, strip_identifiers

from y9c_review.document_model import MODEL_NAME, MODEL_REVISION
SEED = 7


class Head(nn.Module):
    def __init__(self, dim: int):
        super().__init__()
        self.lin = nn.Linear(dim * 3, 1)

    def forward(self, left: torch.Tensor, right: torch.Tensor) -> torch.Tensor:
        features = torch.cat([left, right, (left - right).abs()], dim=-1)
        return self.lin(features).squeeze(-1)


def _device() -> str:
    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def _encoder():
    from sentence_transformers import SentenceTransformer

    preferred = _device()
    try:
        return SentenceTransformer(MODEL_NAME, revision=MODEL_REVISION, device=preferred)
    except Exception:
        return SentenceTransformer(MODEL_NAME, revision=MODEL_REVISION, device="cpu")


def _encode(model, texts: list[str]) -> np.ndarray:
    if not texts:
        return np.zeros((0, model.get_sentence_embedding_dimension()), dtype=np.float32)
    vectors = model.encode(
        texts,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False,
    )
    return np.asarray(vectors, dtype=np.float32)


def _pairs(n: int, rng: random.Random, skip_query: int | None = None, negatives: int = 4):
    built = []
    for query in range(n):
        if query == skip_query:
            continue
        built.append((query, query, 1.0))
        others = [doc for doc in range(n) if doc != query]
        rng.shuffle(others)
        for doc in others[:negatives]:
            built.append((query, doc, 0.0))
    return built


def _train_head(query_emb: np.ndarray, doc_emb: np.ndarray, pairs: list[tuple[int, int, float]]) -> Head:
    dim = query_emb.shape[1]
    head = Head(dim)
    positives = sum(label for _, _, label in pairs)
    negatives = len(pairs) - positives
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=torch.tensor([negatives / max(positives, 1.0)]))
    optimizer = torch.optim.Adam(head.parameters(), lr=5e-3, weight_decay=1e-2)
    left = torch.tensor(np.stack([query_emb[q] for q, _, _ in pairs]))
    right = torch.tensor(np.stack([doc_emb[d] for _, d, _ in pairs]))
    target = torch.tensor([label for _, _, label in pairs])
    head.train()
    for _ in range(80):
        optimizer.zero_grad()
        loss = loss_fn(head(left, right), target)
        loss.backward()
        optimizer.step()
    head.eval()
    return head


def _logits(head: Head, query_emb: np.ndarray, doc_emb: np.ndarray) -> np.ndarray:
    with torch.no_grad():
        left = torch.tensor(query_emb)
        right = torch.tensor(doc_emb)
        return head(left, right).numpy()


def _loo_definition(query_emb: np.ndarray, doc_emb: np.ndarray) -> dict:
    n = query_emb.shape[0]
    reciprocal = []
    hits = 0
    for held in range(n):
        rng = random.Random(SEED + held)
        head = _train_head(query_emb, doc_emb, _pairs(n, rng, skip_query=held))
        scores = _logits(head, np.repeat(query_emb[held: held + 1], n, axis=0), doc_emb)
        order = np.argsort(-scores)
        rank = int(np.where(order == held)[0][0]) + 1
        hits += int(rank == 1)
        reciprocal.append(1.0 / rank)
    return {
        "n_lines": n,
        "recall_at_1": hits / n,
        "mrr": float(np.mean(reciprocal)),
        "protocol": "Leave one catalog line out. The query is that line's MDRM wording. The candidates are the review lines.",
    }


def _bm25(query_tokens: list[str], documents: list[list[str]], k1: float = 1.2, b: float = 0.75) -> list[float]:
    count = len(documents)
    average = sum(len(doc) for doc in documents) / count
    document_frequency: Counter[str] = Counter()
    for doc in documents:
        document_frequency.update(set(doc))
    scores = []
    for doc in documents:
        frequency = Counter(doc)
        length = len(doc) or 1
        score = 0.0
        for token in query_tokens:
            if token not in frequency:
                continue
            df = document_frequency[token]
            idf = math.log(1 + (count - df + 0.5) / (df + 0.5))
            tf = frequency[token]
            score += idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * length / average))
        scores.append(score)
    return scores


def _case_metrics(scores: dict[str, float], relevant: set[str]) -> dict:
    ordered = sorted(scores, key=scores.get, reverse=True)
    ranks = {line_id: index + 1 for index, line_id in enumerate(ordered)}
    top5 = ordered[:5]
    top10 = ordered[:10]
    irrelevant = [line_id for line_id in top5 if line_id not in relevant]
    result = {
        "n_candidates": len(scores),
        "n_relevant": len(relevant),
        "relevant_in_top_5": sum(line_id in relevant for line_id in top5),
        "irrelevant_in_top_5": len(irrelevant),
        "precision_at_5": sum(line_id in relevant for line_id in top5) / 5,
        "relevant_ranks": {line_id: ranks[line_id] for line_id in sorted(relevant, key=lambda item: ranks[item])},
    }
    if relevant:
        result["recall_at_10"] = sum(line_id in top10 for line_id in relevant) / len(relevant)
        result["mrr"] = float(np.mean([1.0 / ranks[line_id] for line_id in relevant]))
    else:
        result["recall_at_10"] = None
        result["mrr"] = None
        result["note"] = "No line is relevant. Every line in the top 5 is a false alarm."
    return result


def _round(value):
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _finetune_scores(lines: list[dict], changes: dict) -> dict | None:
    """Adapt the last transformer layer on the same dictionary pairs. Notices stay out."""
    try:
        from transformers import AutoModel, AutoTokenizer
    except Exception as exc:
        return {"error": str(exc)}

    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME, revision=MODEL_REVISION)
    encoder = AutoModel.from_pretrained(MODEL_NAME, revision=MODEL_REVISION)
    device = torch.device(_device() if _device() != "mps" else "cpu")
    # The last-layer update is small. CPU keeps the professor's run from depending on MPS.
    encoder.to(device)
    for param in encoder.parameters():
        param.requires_grad = False
    for param in encoder.encoder.layer[-1].parameters():
        param.requires_grad = True
    head = Head(encoder.config.hidden_size).to(device)
    optimizer = torch.optim.Adam(
        [param for param in list(encoder.parameters()) + list(head.parameters()) if param.requires_grad],
        lr=2e-5,
    )
    rng = random.Random(SEED)
    pairs = _pairs(len(lines), rng)
    queries = [line["query_text_stripped"] for line in lines]
    docs = [line["doc_text_stripped"] for line in lines]
    loss_fn = nn.BCEWithLogitsLoss()

    def pool(texts: list[str]) -> torch.Tensor:
        batch = tokenizer(texts, padding=True, truncation=True, max_length=128, return_tensors="pt").to(device)
        hidden = encoder(**batch).last_hidden_state
        mask = batch["attention_mask"].unsqueeze(-1).float()
        return (hidden * mask).sum(1) / mask.sum(1).clamp(min=1e-9)

    encoder.train()
    head.train()
    order = list(range(len(pairs)))
    for _ in range(1):
        rng.shuffle(order)
        for start in range(0, len(order), 16):
            batch_ids = order[start: start + 16]
            left_text = [queries[pairs[index][0]] for index in batch_ids]
            right_text = [docs[pairs[index][1]] for index in batch_ids]
            target = torch.tensor([pairs[index][2] for index in batch_ids], device=device)
            optimizer.zero_grad()
            pooled_left = torch.nn.functional.normalize(pool(left_text), dim=-1)
            pooled_right = torch.nn.functional.normalize(pool(right_text), dim=-1)
            loss = loss_fn(head(pooled_left, pooled_right), target)
            loss.backward()
            optimizer.step()

    encoder.eval()
    head.eval()
    with torch.no_grad():
        doc_bank = torch.nn.functional.normalize(pool(docs), dim=-1)
        scored = {}
        for change_id, change in changes.items():
            passage_text = [strip_identifiers(passage["text"]) for passage in change["passages"]]
            passage_bank = torch.nn.functional.normalize(pool(passage_text), dim=-1)
            best = torch.full((len(lines),), -1e9, device=device)
            best_passage = [0] * len(lines)
            for index in range(passage_bank.shape[0]):
                left = passage_bank[index].unsqueeze(0).expand(len(lines), -1)
                logits = head(left, doc_bank)
                improved = logits > best
                best = torch.where(improved, logits, best)
                for line_index, flag in enumerate(improved.tolist()):
                    if flag:
                        best_passage[line_index] = index
            probs = torch.sigmoid(best).detach().cpu().numpy()
            scored[change_id] = {
                lines[line_index]["id"]: {
                    "score": float(probs[line_index]),
                    "passage_id": change["passages"][best_passage[line_index]]["id"],
                }
                for line_index in range(len(lines))
            }
    return scored


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=PROCESSED)
    args = parser.parse_args()
    scores_path = args.output_dir / SCORES_PATH.name
    metrics_path = args.output_dir / METRICS_PATH.name
    torch.manual_seed(SEED)
    np.random.seed(SEED)
    catalog_lines = review_lines(load_catalog())
    changes = load_changes()
    labels = load_labels()
    print(f"Encoding {len(catalog_lines)} review lines with {MODEL_NAME}")
    model = _encoder()

    query_with = _encode(model, [line["query_text"] for line in catalog_lines])
    doc_with = _encode(model, [line["doc_text"] for line in catalog_lines])
    query_stripped = _encode(model, [line["query_text_stripped"] for line in catalog_lines])
    doc_stripped = _encode(model, [line["doc_text_stripped"] for line in catalog_lines])
    doc_tokens = [content_tokens(line["doc_text"]) for line in catalog_lines]

    print("Leave-one-line-out on dictionary descriptions")
    definition = {
        "with_identifiers": _loo_definition(query_with, doc_with),
        "without_identifiers": _loo_definition(query_stripped, doc_stripped),
    }

    final_with = _train_head(query_with, doc_with, _pairs(len(catalog_lines), random.Random(SEED)))
    final_stripped = _train_head(query_stripped, doc_stripped, _pairs(len(catalog_lines), random.Random(SEED)))

    score_blob = {"model": MODEL_NAME, "ui_method": "frozen_stripped", "changes": {}}
    metrics_cases = {}
    for change_id, change in changes.items():
        raw_passages = [passage["text"] for passage in change["passages"]]
        stripped_passages = [strip_identifiers(text) for text in raw_passages]
        passage_with = _encode(model, raw_passages)
        passage_stripped = _encode(model, stripped_passages)
        logits_with = []
        logits_stripped = []
        cosine_with = []
        cosine_stripped = []
        keyword = []
        for index, _passage in enumerate(raw_passages):
            repeated_with = np.repeat(passage_with[index: index + 1], len(catalog_lines), axis=0)
            repeated_stripped = np.repeat(passage_stripped[index: index + 1], len(catalog_lines), axis=0)
            logits_with.append(_logits(final_with, repeated_with, doc_with))
            logits_stripped.append(_logits(final_stripped, repeated_stripped, doc_stripped))
            cosine_with.append(passage_with[index] @ doc_with.T)
            cosine_stripped.append(passage_stripped[index] @ doc_stripped.T)
            keyword.append(_bm25(content_tokens(raw_passages[index]), doc_tokens))
        stack = {
            "frozen_with_ids": np.vstack(logits_with),
            "frozen_stripped": np.vstack(logits_stripped),
            "cosine_with_ids": np.vstack(cosine_with),
            "cosine_stripped": np.vstack(cosine_stripped),
            "keyword": np.vstack(keyword),
        }
        line_scores = {}
        for method, matrix in stack.items():
            best_index = matrix.argmax(axis=0)
            best_value = matrix.max(axis=0)
            for line_index, line in enumerate(catalog_lines):
                record = line_scores.setdefault(line["id"], {})
                value = float(best_value[line_index])
                if method.startswith("frozen"):
                    value = float(1 / (1 + math.exp(-value)))
                record[method] = value
                if method == "frozen_stripped":
                    record["passage_id"] = change["passages"][int(best_index[line_index])]["id"]
        score_blob["changes"][change_id] = {"lines": line_scores}
        relevant = {line_id for line_id, label in gold_for(change_id, labels).items() if is_relevant(label)}
        metrics_cases[change_id] = {
            method: _case_metrics(
                {line_id: scores[method] for line_id, scores in line_scores.items()},
                relevant,
            )
            for method in stack
        }

    print("Fine-tuning the last transformer layer for one epoch")
    finetuned = _finetune_scores(catalog_lines, changes)
    if isinstance(finetuned, dict) and "error" not in finetuned:
        for change_id, lines in finetuned.items():
            for line_id, payload in lines.items():
                score_blob["changes"][change_id]["lines"][line_id]["finetuned_stripped"] = payload["score"]
            relevant = {line_id for line_id, label in gold_for(change_id, labels).items() if is_relevant(label)}
            metrics_cases[change_id]["finetuned_stripped"] = _case_metrics(
                {line_id: payload["score"] for line_id, payload in lines.items()},
                relevant,
            )
        finetune_note = "Last encoder layer plus the classification head, one epoch, identifiers removed. Notices were not in this training set."
    else:
        finetune_note = f"Fine-tune did not finish: {finetuned}"

    metrics = {
        "model": MODEL_NAME,
        "what_was_trained": (
            "Dictionary description paired with its own catalog line, against other lines on the review list. "
            "The NDFI notice, the March 2025 not-final letter, and edit 6896 were not training text."
        ),
        "definition_retrieval": definition,
        "change_case_study": metrics_cases,
        "finetune": finetune_note,
        "relevance_rule": "In-scope and boundary labels count as lines an analyst should open. Out of scope is every other review line.",
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    scores_path.write_text(json.dumps(score_blob), encoding="utf-8")
    metrics_path.write_text(json.dumps(_round(metrics), indent=2), encoding="utf-8")
    print(f"Wrote {scores_path}")
    print(f"Wrote {metrics_path}")
    for change_id, methods in metrics_cases.items():
        frozen = methods["frozen_stripped"]
        keyword = methods["keyword"]
        print(
            f"{change_id}: frozen recall@10={frozen['recall_at_10']} "
            f"irrelevant@5={frozen['irrelevant_in_top_5']} | "
            f"keyword recall@10={keyword['recall_at_10']} irrelevant@5={keyword['irrelevant_in_top_5']}"
        )


if __name__ == "__main__":
    main()
