from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
UPSTREAM = DATA / "upstream"
PROCESSED = DATA / "processed"
MDRM_CSV = ROOT / "preview" / "MDRM" / "MDRM_CSV.csv"
CHANGES_PATH = DATA / "changes.json"
LABELS_PATH = DATA / "labels.json"
CATALOG_PATH = PROCESSED / "catalog.json"
SCORES_PATH = PROCESSED / "scores.json"
METRICS_PATH = PROCESSED / "metrics.json"
DECISIONS_PATH = PROCESSED / "decisions.json"
WEB_DIR = Path(__file__).resolve().parent / "web"
