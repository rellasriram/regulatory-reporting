"""Turn scores and the catalog into the review file the screen shows."""

from __future__ import annotations

import json

from y9c_review.catalog import line_by_id, load_catalog
from y9c_review.changes import load_changes
from y9c_review.lineage import trace_for
from y9c_review.paths import DECISIONS_PATH, SCORES_PATH
from y9c_review.textutil import content_tokens


def load_scores() -> dict:
    if not SCORES_PATH.exists():
        raise FileNotFoundError("Missing data/processed/scores.json. Run: python -m y9c_review.train")
    return json.loads(SCORES_PATH.read_text(encoding="utf-8"))


def load_decisions() -> dict:
    if not DECISIONS_PATH.exists():
        return {}
    return json.loads(DECISIONS_PATH.read_text(encoding="utf-8"))


def save_decision(change_id: str, line_id: str, decision: str) -> dict:
    if decision not in {"in", "boundary", "out"}:
        raise ValueError(decision)
    current = load_decisions()
    current.setdefault(change_id, {})[line_id] = decision
    DECISIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
    DECISIONS_PATH.write_text(json.dumps(current, indent=2), encoding="utf-8")
    return current


def _ranks(line_scores: dict, method: str) -> dict[str, int]:
    ordered = sorted(line_scores, key=lambda line_id: line_scores[line_id].get(method, 0), reverse=True)
    return {line_id: index + 1 for index, line_id in enumerate(ordered)}


def build_change_view(change_id: str, change: dict, scores: dict, lines: dict, decisions: dict) -> dict:
    line_scores = scores["changes"][change_id]["lines"]
    model_ranks = _ranks(line_scores, "frozen_stripped")
    keyword_ranks = _ranks(line_scores, "keyword")
    passages = {passage["id"]: passage for passage in change["passages"]}
    named = {line_id for passage in change["passages"] for line_id in passage["names"]}
    keyword_top = min(keyword_ranks, key=keyword_ranks.get)
    visible = set(named)
    visible.add(keyword_top)
    for line_id in sorted(model_ranks, key=model_ranks.get)[:8]:
        visible.add(line_id)
    ordered = sorted(visible, key=lambda line_id: model_ranks[line_id])
    rows = []
    total = len(line_scores)
    for line_id in ordered:
        line = lines[line_id]
        record = line_scores[line_id]
        passage = passages[record["passage_id"]]
        model_rank = model_ranks[line_id]
        keyword_rank = keyword_ranks[line_id]
        why = (
            f"Closest passage: {passage['label']}. "
            f"Model rank {model_rank} of {total}. Keyword rank {keyword_rank} of {total}."
        )
        if line_id in named:
            why += " This file names the line."
        if keyword_rank + 4 < model_rank:
            why += " Keyword search ranks it higher on shared words."
        mark = ""
        if (line.get("start_date") or "") >= "2026-01-01":
            mark = "Added"
        elif line["line_number"] == "12" and line["schedule"] == "HC-C":
            mark = "Tie-out"
        codes = " · ".join(series["code"] for series in line["series"]) or "No MDRM code on the schedule map"
        excerpt = ""
        if line["series"] and line["series"][0]["excerpt"]:
            excerpt = line["series"][0]["excerpt"]
        before = excerpt or line["notes"] or line["caption"]
        trace = trace_for(line, lines, change)
        rows.append({
            "id": line_id,
            "rank": f"{model_rank:02d}",
            "line": line["line_number"],
            "schedule": line["schedule"],
            "caption": line["caption"],
            "mdrm": codes,
            "score": f"{record['frozen_stripped']:.2f}",
            "model_rank": model_rank,
            "keyword_rank": keyword_rank,
            "decision": decisions.get(change_id, {}).get(line_id),
            "mark": mark,
            "why": why,
            "before": before[:420],
            "after": passage["text"],
            "tasks": trace["tasks"],
            "steps": trace["steps"],
        })
    return {
        "id": change_id,
        "tab_kicker": change["tab_kicker"],
        "tab_title": change["tab_title"],
        "file_no": change["file_no"],
        "schedule": change["schedule"],
        "deadline": change["deadline"],
        "window": change["window"],
        "status": change["status"],
        "status_note": change["status_note"],
        "question": change["question"],
        "cite": change["cite"],
        "redline": [{"src": passage["label"], "html": passage["html"]} for passage in change["passages"]],
        "prompts": change["prompts"],
        "lines": rows,
        "candidate_count": total,
    }


def build_session(graph: dict | None = None) -> dict:
    scores = load_scores()
    lines = line_by_id(load_catalog())
    decisions = load_decisions()
    changes = load_changes()
    return {
        "model": scores["model"],
        "decisions": decisions,
        "ui_method": "Frozen MiniLM embeddings, classification head only. Identifiers removed before scoring.",
        "graph": graph or {"ok": False},
        "changes": [
            build_change_view(change_id, change, scores, lines, decisions)
            for change_id, change in changes.items()
        ],
    }


def answer_question(change_id: str, question: str) -> dict:
    change = load_changes()[change_id]
    asked = content_tokens(question)
    if len(asked) < 2:
        return {
            "answered": False,
            "text": "Ask with the words of the line or the instruction. This file only answers from its own passages.",
            "source": None,
        }
    best = None
    best_score = 0.0
    for passage in change["passages"]:
        have = set(content_tokens(passage["text"]))
        overlap = [token for token in asked if token in have]
        score = len(overlap) / len(asked)
        if score > best_score:
            best_score = score
            best = passage
    if best is None or best_score < 0.34:
        return {
            "answered": False,
            "text": "Nothing in the passages loaded for this file answers that. The review stops there rather than filling the gap.",
            "source": None,
        }
    lead = ""
    lowered = question.lower()
    passage_text = best["text"].lower()
    if ("hc-c" in lowered or "loan" in lowered) and "hc-c" not in passage_text and "loan" not in passage_text:
        lead = "This file does not discuss Schedule HC-C. The closest passage is the one below. "
    return {
        "answered": True,
        "text": lead + best["text"],
        "source": best["label"],
    }
