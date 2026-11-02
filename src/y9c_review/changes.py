import json

from y9c_review.paths import CHANGES_PATH


def load_changes() -> dict:
    raw = json.loads(CHANGES_PATH.read_text(encoding="utf-8"))
    for change_id, change in raw.items():
        change["id"] = change_id
    return raw
