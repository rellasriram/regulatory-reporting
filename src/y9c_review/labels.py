import json

from y9c_review.paths import LABELS_PATH


def load_labels() -> dict:
    return json.loads(LABELS_PATH.read_text(encoding="utf-8"))


def gold_for(change_id: str, labels: dict | None = None) -> dict[str, str]:
    labels = labels or load_labels()
    block = labels[change_id]
    found = {line_id: "in" for line_id in block["in"]}
    found.update({line_id: "boundary" for line_id in block["boundary"]})
    return found


def is_relevant(label: str) -> bool:
    return label in {"in", "boundary"}
