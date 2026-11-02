"""Score any loaded schedule with the frozen MiniLM encoder.

The linear head was fit on the 28-line review list and is not applied to
lines outside that list. Everywhere else the score is cosine similarity of
the frozen embeddings, with identifiers removed. Answers quote a stored
passage, a dictionary line, or a graph note. They are not generated.
"""

from __future__ import annotations

import json

import numpy as np

from y9c_review.catalog import load_catalog
from y9c_review.changes import load_changes
from y9c_review.lineage import EDGES
from y9c_review.paths import METRICS_PATH, SCORES_PATH
from y9c_review.textutil import content_tokens, strip_identifiers
from y9c_review.train import MODEL_NAME, _encode, _encoder

SCHEDULES = {
    "HC": "Balance sheet",
    "HC-C": "Loans and lease financing receivables",
    "HC-R": "Regulatory capital",
}

_CACHE: dict = {}


def _bundle():
    if _CACHE:
        return _CACHE
    catalog = load_catalog()
    model = _encoder()
    lines = catalog["lines"]
    line_text = [strip_identifiers(line.get("query_text") or line["caption"])[:1200] for line in lines]
    line_vectors = _encode(model, line_text)
    snippets = []
    for change_id, change in load_changes().items():
        for passage in change["passages"]:
            snippets.append({
                "kind": "passage",
                "source": passage["label"],
                "change": change_id,
                "text": passage["text"],
            })
    for edge in EDGES:
        snippets.append({
            "kind": "graph",
            "source": f"{edge['type']} {edge['src']} → {edge['dst']}",
            "change": "",
            "text": edge["note"],
        })
    for line in lines:
        name = line["series"][0]["name"] if line["series"] else ""
        snippets.append({
            "kind": "line",
            "source": f"{line['schedule']} {line['line_number']}",
            "change": "",
            "text": " ".join(part for part in (line["caption"], name, line.get("notes") or "") if part)[:700],
            "line_id": line["id"],
        })
    snippet_vectors = _encode(model, [item["text"] for item in snippets])
    _CACHE.update({
        "model": model,
        "lines": lines,
        "line_vectors": line_vectors,
        "snippets": snippets,
        "snippet_vectors": snippet_vectors,
    })
    return _CACHE


def _queries(change_id: str, text: str) -> tuple[list[str], str]:
    custom = (text or "").strip()
    if custom:
        return [strip_identifiers(custom)[:2000]], "Pasted text"
    change = load_changes()[change_id]
    passages = [strip_identifiers(passage["text"])[:2000] for passage in change["passages"]]
    return passages or [change.get("question") or ""], change["tab_title"]


def _stored_head(change_id: str) -> dict[str, dict]:
    if not SCORES_PATH.exists() or change_id not in load_changes():
        return {}
    scores = json.loads(SCORES_PATH.read_text(encoding="utf-8"))
    block = scores.get("changes", {}).get(change_id, {}).get("lines", {})
    ordered = sorted(block, key=lambda line_id: block[line_id].get("frozen_stripped", 0), reverse=True)
    keyword = sorted(block, key=lambda line_id: block[line_id].get("keyword", 0), reverse=True)
    head_rank = {line_id: index + 1 for index, line_id in enumerate(ordered)}
    word_rank = {line_id: index + 1 for index, line_id in enumerate(keyword)}
    return {
        line_id: {
            "head": round(float(record.get("frozen_stripped", 0)), 3),
            "head_rank": head_rank[line_id],
            "head_of": len(block),
            "stored_keyword_rank": word_rank[line_id],
        }
        for line_id, record in block.items()
    }


def rank_schedule(schedule: str, change_id: str, text: str = "") -> dict:
    if schedule not in SCHEDULES:
        raise ValueError(schedule)
    bundle = _bundle()
    queries, source = _queries(change_id, text)
    query_vectors = _encode(bundle["model"], queries)
    chosen = [
        (index, line)
        for index, line in enumerate(bundle["lines"])
        if line["schedule"] == schedule
    ]
    if not chosen:
        return {"ok": False, "error": f"No lines loaded for {schedule}."}
    matrix = np.stack([bundle["line_vectors"][index] for index, _ in chosen])
    cosine = matrix @ query_vectors.T
    best = cosine.max(axis=1)
    asked_sets = [set(content_tokens(query)) for query in queries]
    overlap = []
    for _, line in chosen:
        have = set(content_tokens(line.get("query_text") or line["caption"]))
        overlap.append(max((len(asked & have) for asked in asked_sets if asked), default=0))
    order = sorted(range(len(chosen)), key=lambda index: (-best[index], -overlap[index]))
    word_order = sorted(range(len(chosen)), key=lambda index: -overlap[index])
    word_rank = {word_order[position]: position + 1 for position in range(len(word_order))}
    named = {
        line_id
        for passage in load_changes()[change_id]["passages"]
        for line_id in passage["names"]
    }
    if (text or "").strip():
        named = set()
    stored = _stored_head(change_id) if not (text or "").strip() else {}
    rows = []
    for position, index in enumerate(order, start=1):
        line = chosen[index][1]
        prior = stored.get(line["id"], {})
        rows.append({
            "id": line["id"],
            "schedule": line["schedule"],
            "line": line["line_number"],
            "caption": line["caption"],
            "mdrm": " · ".join(series["code"] for series in line["series"]) or "—",
            "call_code": line.get("call_code") or "",
            "cosine": round(float(best[index]), 3),
            "cosine_rank": position,
            "word_rank": word_rank[index],
            "head": prior.get("head"),
            "head_rank": prior.get("head_rank"),
            "head_of": prior.get("head_of"),
            "named": line["id"] in named,
        })
    return {
        "ok": True,
        "model": MODEL_NAME,
        "schedule": schedule,
        "schedule_title": SCHEDULES[schedule],
        "query_source": source,
        "method": (
            "Frozen all-MiniLM-L6-v2 embeddings. The score is cosine similarity "
            "after MDRM codes and item references are removed. "
            "The trained linear head is shown only for lines in the original 28-line review list."
        ),
        "candidate_count": len(rows),
        "lines": rows,
    }


def _overlap(question: str, text: str) -> float:
    asked = content_tokens(question)
    if not asked:
        return 0.0
    have = set(content_tokens(text))
    return len([token for token in asked if token in have]) / len(asked)


def answer(change_id: str, question: str) -> dict:
    asked = (question or "").strip()
    if len(content_tokens(asked)) < 2:
        return {
            "answered": False,
            "text": "Ask in the words of a line, a passage, or a relationship. The reply quotes one of those, or it stops.",
            "source": None,
            "kind": None,
            "score": 0,
            "model": MODEL_NAME,
        }
    bundle = _bundle()
    # Keep item numbers in the question. Stripping them makes "item 10" look like a generic holding-company question.
    vector = _encode(bundle["model"], [asked[:800]])[0]
    raw = bundle["snippet_vectors"] @ vector
    ranked = raw.copy()
    for index, snippet in enumerate(bundle["snippets"]):
        if snippet["kind"] == "passage" and snippet["change"] == change_id:
            ranked[index] += 0.06
    for index in np.argsort(-ranked):
        snippet = bundle["snippets"][index]
        score = float(raw[index])
        if score < 0.28:
            break
        if _overlap(asked, snippet["text"]) >= 0.34:
            return {
                "answered": True,
                "text": snippet["text"],
                "source": snippet["source"],
                "kind": snippet["kind"],
                "score": round(score, 3),
                "model": MODEL_NAME,
            }
    return {
        "answered": False,
        "text": "Nothing loaded for this review is close enough to answer that. The reply stops rather than inventing a line, a formula, or a general-ledger mapping.",
        "source": None,
        "kind": None,
        "score": round(float(raw.max()), 3),
        "model": MODEL_NAME,
    }


def model_card() -> dict:
    metrics = {}
    if METRICS_PATH.exists():
        metrics = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
    ndfi = metrics.get("change_case_study", {}).get("ndfi-2026", {})
    frozen = ndfi.get("frozen_stripped", {})
    keyword = ndfi.get("keyword", {})
    cosine = ndfi.get("cosine_stripped", {})
    tuned = ndfi.get("finetuned_stripped", {})
    definition = metrics.get("definition_retrieval", {}).get("without_identifiers", {})
    return {
        "model": MODEL_NAME,
        "trained_on": metrics.get("what_was_trained", ""),
        "finetune": metrics.get("finetune", ""),
        "definition_recall_at_1": definition.get("recall_at_1"),
        "ndfi": {
            "candidates": frozen.get("n_candidates"),
            "item_9a_head_rank": frozen.get("relevant_ranks", {}).get("HC-C:9.a"),
            "item_9a_cosine_rank": cosine.get("relevant_ranks", {}).get("HC-C:9.a"),
            "item_9a_keyword_rank": keyword.get("relevant_ranks", {}).get("HC-C:9.a"),
            "item_9a_finetune_rank": tuned.get("relevant_ranks", {}).get("HC-C:9.a"),
            "keyword_precision_at_5": keyword.get("precision_at_5"),
            "head_precision_at_5": frozen.get("precision_at_5"),
        },
    }


def report_schedule(schedule: str, change_id: str) -> dict:
    if schedule not in SCHEDULES:
        raise ValueError(schedule)
    catalog = load_catalog()
    named = {}
    for passage in load_changes().get(change_id, {}).get("passages", []):
        for line_id in passage["names"]:
            named.setdefault(line_id, passage["text"])
    rows = []
    ids = set()
    for line in catalog["lines"]:
        if line["schedule"] != schedule:
            continue
        ids.add(line["id"])
        rows.append({
            "id": line["id"],
            "line": line["line_number"],
            "caption": line["caption"],
            "mdrm": " · ".join(series["code"] for series in line["series"]),
            "call_code": line.get("call_code") or "",
            "part": line.get("part") or "",
            "column": line.get("column") or "",
            "named": bool(named.get(line["id"])),
            "passage": named.get(line["id"]) or "",
        })
    edges = [
        {"src": edge["src"], "dst": edge["dst"], "type": edge["type"], "note": edge["note"]}
        for edge in EDGES
        if edge["src"] in ids or edge["dst"] in ids
    ]
    return {
        "schedule": schedule,
        "title": SCHEDULES[schedule],
        "form": "FR Y-9C",
        "official": "https://www.federalreserve.gov/apps/reportingforms/Report/Index/FR_Y-9C",
        "lines": rows,
        "edges": edges,
    }


def schedule_choices() -> list[dict]:
    counts: dict[str, int] = {key: 0 for key in SCHEDULES}
    for line in load_catalog()["lines"]:
        if line["schedule"] in counts:
            counts[line["schedule"]] += 1
    return [
        {"id": key, "title": title, "lines": counts[key]}
        for key, title in SCHEDULES.items()
    ]
