"""Build the review catalog from the schedule dictionary and the Fed MDRM extract."""

from __future__ import annotations

import csv
import json
from datetime import datetime

from y9c_review.paths import CATALOG_PATH, MDRM_CSV, PROCESSED, UPSTREAM
from y9c_review.textutil import clean_mdrm, parse_mdrm_date, split_series, strip_identifiers

# Decision lines for an HC-C change. Lien-level and loan-modification detail stays
# in the catalog for lineage, and is not scored unless a notice names that subline.
REVIEW_LINES = {
    "1", "2", "2.a", "2.b", "3", "4", "4.a", "4.b", "4.c", "6", "7",
    "9.a", "9.b.(1)", "9.b.(2)", "9.b.(3)", "10", "11", "12",
    "M.2", "M.3", "M.10.a", "M.10.b", "M.10.c", "M.10.d", "M.10.e",
}


def _open_csv(path):
    handle = path.open(newline="", encoding="utf-8", errors="replace")
    first = handle.readline()
    if first.startswith("Mnemonic"):
        handle.seek(0)
    return handle


def load_mdrm(codes: set[str]) -> dict[str, dict]:
    wanted = {}
    for code in codes:
        mnemonic, item = split_series(code)
        wanted.setdefault((mnemonic, item), set()).add(code)
    found: dict[str, dict] = {}
    with _open_csv(MDRM_CSV) as handle:
        for row in csv.DictReader(handle):
            key = (row.get("Mnemonic") or "", row.get("Item Code") or "")
            if key not in wanted:
                continue
            form = row.get("Reporting Form") or ""
            if "Y-9C" not in form and "FR Y-9C" not in form:
                continue
            end = parse_mdrm_date(row.get("End Date") or "")
            start = parse_mdrm_date(row.get("Start Date") or "")
            record = {
                "name": (row.get("Item Name") or "").strip(),
                "form": form.strip(),
                "start": start,
                "end": end,
                "confidential": (row.get("Confidentiality") or "").strip(),
                "excerpt": clean_mdrm(row.get("Description") or ""),
            }
            for code in wanted[key]:
                current = found.get(code)
                if current is None or (record["end"] >= "9999-01-01" and start >= current["start"]):
                    found[code] = record
    return found


def _series_list(row: dict, mdrm: dict[str, dict]) -> list[dict]:
    columns = (
        ("mdrm_total", "A"),
        ("mdrm_domestic", "B"),
        ("mdrm_foreign", "foreign"),
    )
    # Balance-sheet and HC-R files use different headers.
    if "mdrm" in row and "mdrm_total" not in row:
        columns = (("mdrm", "A"),)
    series = []
    for field, column in columns:
        code = (row.get(field) or "").strip()
        if not code or code == "-":
            continue
        meta = mdrm.get(code, {})
        series.append({
            "code": code,
            "column": column,
            "name": meta.get("name", ""),
            "form": meta.get("form", ""),
            "start": meta.get("start", row.get("start_date") or ""),
            "end": meta.get("end", ""),
            "confidential": meta.get("confidential", ""),
            "excerpt": meta.get("excerpt", ""),
            "in_mdrm_extract": code in mdrm,
        })
    return series


def _line_from_schedule(row: dict, mdrm: dict[str, dict], schedule: str) -> dict:
    number = row["line_number"].strip()
    caption = row["item_description"].strip()
    notes = (row.get("notes") or "").strip()
    series = _series_list(row, mdrm)
    return _assemble(
        line_id=f"{schedule}:{number}",
        schedule=schedule,
        line_number=number,
        caption=caption,
        notes=notes,
        category=(row.get("category") or "").strip(),
        start_date=(row.get("start_date") or "").strip(),
        ties_to=(row.get("ties_to_hc_line") or "").strip(),
        series=series,
        review=number in REVIEW_LINES,
    )


def _number(raw: str) -> str:
    text = (raw or "").strip()
    if text.endswith("."):
        text = text[:-1]
    return text


def _assemble(line_id, schedule, line_number, caption, notes, category, start_date, ties_to, series, review, call_code="") -> dict:
    series_bits = []
    guidance_bits = []
    for item in series:
        series_bits.append(" ".join(part for part in (item["code"], item["name"], item["excerpt"]) if part))
        guidance_bits.append(" ".join(part for part in (item["name"], item["excerpt"]) if part))
    doc = " ".join(part for part in (caption, category, notes, " ".join(series_bits)) if part)
    query = " ".join(part for part in (caption, " ".join(guidance_bits)) if part)
    return {
        "id": line_id,
        "schedule": schedule,
        "line_number": line_number,
        "caption": caption,
        "notes": notes,
        "category": category,
        "start_date": start_date or (series[0]["start"] if series else ""),
        "ties_to": ties_to,
        "series": series,
        "review": review,
        "call_code": (call_code or "").strip(),
        "part": "",
        "column": "",
        "doc_text": doc,
        "query_text": query,
        "doc_text_stripped": strip_identifiers(doc),
        "query_text_stripped": strip_identifiers(query),
    }


def _codes_in_schedule(path) -> set[str]:
    codes = set()
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            for field in ("mdrm_total", "mdrm_domestic", "mdrm_foreign", "mdrm", "mdrm_code"):
                code = (row.get(field) or "").strip()
                if code and code != "-":
                    codes.add(code)
    return codes


def build_catalog() -> dict:
    if not MDRM_CSV.exists():
        raise FileNotFoundError(
            f"MDRM extract not found at {MDRM_CSV}. "
            "Keep the Federal Reserve MDRM_CSV.csv in preview/MDRM/."
        )
    hcc_path = UPSTREAM / "HC_C_LOANS.csv"
    hc_path = UPSTREAM / "HC_BALANCE_SHEET.csv"
    hcr_path = UPSTREAM / "HC_R_CAPITAL.csv"
    extra_codes = (
        _codes_in_schedule(hcc_path)
        | _codes_in_schedule(hc_path)
        | _codes_in_schedule(hcr_path)
        | {"BHCKD958"}
    )
    mdrm = load_mdrm(extra_codes)

    lines = []
    with hcc_path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            lines.append(_line_from_schedule(row, mdrm, "HC-C"))

    with hc_path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            number = _number(row["line_number"])
            if not number or number.upper() == "NOT APPLICABLE":
                continue
            series = _series_list(
                {"mdrm_total": row.get("mdrm_code", ""), "mdrm_domestic": "-", "mdrm_foreign": "-"},
                mdrm,
            )
            line = _assemble(
                line_id=f"HC:{number}",
                schedule="HC",
                line_number=number,
                caption=row["item_description"].strip(),
                notes=(row.get("notes") or "").strip(),
                category=(row.get("category") or "").strip(),
                start_date=(row.get("start_date") or "").strip(),
                ties_to=(row.get("ties_to_line") or "").strip(),
                series=series,
                review=number in {"12", "4.c"},
                call_code=row.get("call_mdrm") or "",
            )
            lines.append(line)

    with hcr_path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            number = _number(row["line_number"])
            if not number:
                continue
            part = (row.get("part") or "Part I").replace("Part ", "").strip() or "I"
            column = (row.get("column") or "").strip()
            line_id = f"HC-R:{part}:{number}"
            if column and column != "-":
                line_id = f"{line_id}:{column}"
            series = _series_list(
                {"mdrm_total": row.get("mdrm_code", ""), "mdrm_domestic": "-", "mdrm_foreign": "-"},
                mdrm,
            )
            line = _assemble(
                line_id=line_id,
                schedule="HC-R",
                line_number=number,
                caption=row["item_description"].strip(),
                notes=(row.get("notes") or "").strip(),
                category=(row.get("category") or "").strip(),
                start_date=(row.get("start_date") or "").strip(),
                ties_to="",
                series=series,
                review=False,
                call_code=row.get("call_mdrm") or "",
            )
            line["part"] = part
            line["column"] = "" if column == "-" else column
            lines.append(line)

    d958 = mdrm.get("BHCKD958", {})
    line = _assemble(
        line_id="HC-R:D958",
        schedule="HC-R",
        line_number="II.1.c",
        caption=d958.get("name") or "HC-R Part II item 1.c",
        notes=(
            "Named as the target of quality edit 6896 in the March 31, 2025 transmittal. "
            "The caption is the MDRM item name. The edit formula is not in that letter."
        ),
        category="Regulatory capital",
        start_date=d958.get("start", ""),
        ties_to="",
        series=[{
            "code": "BHCKD958",
            "column": "A",
            "name": d958.get("name", ""),
            "form": d958.get("form", "FR Y-9C"),
            "start": d958.get("start", ""),
            "end": d958.get("end", ""),
            "confidential": d958.get("confidential", ""),
            "excerpt": d958.get("excerpt", ""),
            "in_mdrm_extract": "BHCKD958" in mdrm,
        }],
        review=True,
    )
    line["part"] = "II"
    line["column"] = "A"
    lines.append(line)

    missing = sorted(code for code in extra_codes if code not in mdrm)
    catalog = {
        "built_at": datetime.now().isoformat(timespec="seconds"),
        "sources": {
            "schedule": "https://github.com/andenick/bank-data-dictionary (MIT): HC_C_LOANS.csv, HC_BALANCE_SHEET.csv, HC_R_CAPITAL.csv",
            "mdrm": "Federal Reserve MDRM CSV in preview/MDRM/, https://www.federalreserve.gov/apps/mdrm/download_mdrm.htm",
        },
        "mdrm_codes_requested": len(extra_codes),
        "mdrm_codes_found": len(extra_codes) - len(missing),
        "mdrm_codes_missing": missing,
        "lines": lines,
    }
    PROCESSED.mkdir(parents=True, exist_ok=True)
    CATALOG_PATH.write_text(json.dumps(catalog, indent=2), encoding="utf-8")
    return catalog


def load_catalog() -> dict:
    if not CATALOG_PATH.exists():
        return build_catalog()
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def review_lines(catalog: dict | None = None) -> list[dict]:
    catalog = catalog or load_catalog()
    return [line for line in catalog["lines"] if line["review"]]


def line_by_id(catalog: dict | None = None) -> dict[str, dict]:
    catalog = catalog or load_catalog()
    return {line["id"]: line for line in catalog["lines"]}


def main():
    catalog = build_catalog()
    review = sum(1 for line in catalog["lines"] if line["review"])
    print(
        f"Catalog: {len(catalog['lines'])} lines, {review} on the review list. "
        f"MDRM codes found {catalog['mdrm_codes_found']} of {catalog['mdrm_codes_requested']}."
    )
    if catalog["mdrm_codes_missing"]:
        print("Missing from the MDRM extract:", ", ".join(catalog["mdrm_codes_missing"][:12]))


if __name__ == "__main__":
    main()
