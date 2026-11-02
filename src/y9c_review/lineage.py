"""Public lineage for the review trace. These edges are the graph that Neo4j stores."""

from __future__ import annotations

EDGES = [
    {
        "src": "HC-C:M.10.a",
        "dst": "HC-C:9.a",
        "type": "SUMS_TO",
        "basis": "notice",
        "note": "Memorandum items 10.a through 10.e sum to Schedule HC-C item 9.a. Each subitem is defined as in the item 9.a instructions.",
    },
    {
        "src": "HC-C:M.10.b",
        "dst": "HC-C:9.a",
        "type": "SUMS_TO",
        "basis": "notice",
        "note": "Part of the Memorandum item 10 sum to item 9.a.",
    },
    {
        "src": "HC-C:M.10.c",
        "dst": "HC-C:9.a",
        "type": "SUMS_TO",
        "basis": "notice",
        "note": "Part of the Memorandum item 10 sum to item 9.a.",
    },
    {
        "src": "HC-C:M.10.d",
        "dst": "HC-C:9.a",
        "type": "SUMS_TO",
        "basis": "notice",
        "note": "Part of the Memorandum item 10 sum to item 9.a.",
    },
    {
        "src": "HC-C:M.10.e",
        "dst": "HC-C:9.a",
        "type": "SUMS_TO",
        "basis": "notice",
        "note": "Part of the Memorandum item 10 sum to item 9.a. The five subitems, not item 12, are what must equal item 9.a.",
    },
    {
        "src": "HC-C:9.a",
        "dst": "HC-C:1",
        "type": "EXCLUDES",
        "basis": "notice",
        "note": "A loan secured by real estate is reported on item 1 even when the borrower is a nondepository financial institution.",
    },
    {
        "src": "HC-C:9.a",
        "dst": "HC-C:9.b.(1)",
        "type": "EXCLUDES",
        "basis": "notice",
        "note": "Loans for purchasing or carrying securities, including margin loans, are reported on item 9.b.(1), not on item 9.a.",
    },
    {
        "src": "HC-C:9.b.(1)",
        "dst": "HC-C:2",
        "type": "STAYS_ON",
        "basis": "notice",
        "note": "Loans to depository institutions, and loans to banks in foreign countries, stay on item 2. The notice removed conflicting exclusions from the item 9.b.(1) wording.",
    },
    {
        "src": "HC-C:M.2",
        "dst": "HC-C:9.a",
        "type": "CARVE_OUT",
        "basis": "notice",
        "note": "Memorandum item 2 also picks up qualifying commercial real estate, construction, and land-development loans that are reported in item 9.a and are not secured by real estate.",
    },
    {
        "src": "HC-C:M.2",
        "dst": "HC-C:4",
        "type": "CARVE_OUT",
        "basis": "dictionary",
        "note": "Memorandum item 2 already reads commercial real estate loans reported in item 4. The NDFI notice does not rewrite item 4. It adds items 9.a and 9.b to the cross-reference.",
    },
    {
        "src": "HC-C:M.10.a",
        "dst": "HC:12",
        "type": "THRESHOLD",
        "basis": "notice",
        "note": "Memorandum item 10 is collected only if total assets, Schedule HC item 12, are $10 billion or more. Item 9.a is still collected below that threshold.",
    },
    {
        "src": "HC-C:12",
        "dst": "HC:4.c",
        "type": "DOES_NOT_INCLUDE",
        "basis": "dictionary",
        "note": "HC-C item 12 is total loans and leases net of unearned income. The allowance for credit losses is Schedule HC item 4.c, not a line on HC-C. Memorandum item 10 is a breakdown of item 9.a and is not added on top of item 12.",
    },
]


def edges_touching(line_id: str) -> list[dict]:
    return [edge for edge in EDGES if edge["src"] == line_id or edge["dst"] == line_id]


def _series_step(series: dict) -> dict:
    if series["in_mdrm_extract"]:
        detail = series["name"] or "Open series on FR Y-9C."
        if series["excerpt"]:
            detail = f"{detail} {series['excerpt']}"
        detail = f"Starts {series['start'] or 'unknown'}. {detail}"
    else:
        detail = "This code is on the schedule map and was not found in the local MDRM extract."
    return {
        "kind": "public",
        "k": f"MDRM {series['code']}",
        "t": f"Column {series['column']}",
        "d": detail[:500],
    }


def _task_for_edge(edge: dict, line: dict, other: dict) -> str | None:
    code = line["series"][0]["code"] if line["series"] else line["line_number"]
    other_code = other["series"][0]["code"] if other["series"] else other["line_number"]
    if edge["type"] == "SUMS_TO" and edge["src"] == line["id"]:
        return f"Edit: {line['line_number']} ({code}) is part of the sum to item {other['line_number']} ({other_code})."
    if edge["type"] == "EXCLUDES" and edge["src"] == line["id"]:
        return f"Negative test: a balance that belongs on item {other['line_number']} does not increment {code}."
    if edge["type"] == "STAYS_ON" and edge["src"] == line["id"]:
        return f"Regression test: balances that belong on item {other['line_number']} did not move onto {code}."
    if edge["type"] == "THRESHOLD" and edge["src"] == line["id"]:
        return f"Gate {code} on total assets of $10 billion or more ({other_code}). Do not suppress item 9.a when the gate fails."
    if edge["type"] == "CARVE_OUT" and edge["src"] == line["id"]:
        return f"Check whether qualifying balances reported on item {other['line_number']} ({other_code}) also belong in {code}."
    if edge["type"] == "DOES_NOT_INCLUDE" and edge["src"] == line["id"]:
        return f"Tie {code} to the body of the schedule. Do not add Memorandum item 10 into the total a second time, and do not subtract the allowance here."
    return None


def trace_for(line: dict, lines: dict[str, dict], change: dict) -> dict:
    steps = [{
        "kind": "public",
        "k": "Reporting line",
        "t": f"{line['schedule']} {line['line_number']}. {line['caption']}",
        "d": line["notes"] or "No schedule note beyond the caption.",
    }]
    for series in line["series"]:
        steps.append(_series_step(series))

    named = [pid for passage in change["passages"] if line["id"] in passage["names"] for pid in (passage["label"],)]
    if named:
        steps.append({
            "kind": "public",
            "k": "Named in this file",
            "t": ", ".join(named),
            "d": "The working text of this file refers to this line. A mention is not the same as an instruction to remap it.",
        })

    tasks = []
    for edge in edges_touching(line["id"]):
        other_id = edge["dst"] if edge["src"] == line["id"] else edge["src"]
        other = lines.get(other_id)
        if other is None:
            continue
        steps.append({
            "kind": "public" if edge["basis"] == "notice" else "dictionary",
            "k": edge["type"].replace("_", " ").title() + (" · dictionary" if edge["basis"] == "dictionary" else " · from the notice"),
            "t": f"{other['schedule']} {other['line_number']}. {other['caption']}",
            "d": edge["note"],
        })
        task = _task_for_edge(edge, line, other)
        if task and edge["src"] == line["id"]:
            tasks.append(task)

    if line["start_date"] >= "2026-01-01":
        code = line["series"][0]["code"] if line["series"] else line["id"]
        tasks.insert(0, f"Add {line['line_number']} ({code}). The MDRM extract starts this series on {line['start_date']}.")

    if change["id"] == "edit-6896" and line["id"] == "HC-R:D958":
        tasks = [
            "Pull the revised text of quality edit 6896. This letter names BHCKD958 and does not contain the formula.",
            "Use the MDRM name only as the dictionary caption: cash and balances due from depository institutions, 0 percent risk weight.",
        ]

    if change["status"] == "not_in_effect":
        tasks = ["No implementation task. This letter says the proposed HC-C revisions are not final."]

    steps.append({
        "kind": "gap",
        "k": "Institution source",
        "t": "No general-ledger mapping is on file",
        "d": "The public instructions and the MDRM dictionary say what the line means. They do not say which accounts in a holding company's systems roll into it.",
    })
    if change["status"] != "not_in_effect":
        tasks.append("Attach the source mapping for this series. Nothing in the public documents supplies one.")

    # De-duplicate while keeping order.
    seen = set()
    unique_tasks = []
    for task in tasks:
        if task not in seen:
            seen.add(task)
            unique_tasks.append(task)
    return {"steps": steps, "tasks": unique_tasks}
