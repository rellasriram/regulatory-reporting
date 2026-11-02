"""Load the catalog and the public lineage into the local Neo4j database."""

from __future__ import annotations

import os
import time

from y9c_review.catalog import load_catalog
from y9c_review.changes import load_changes
from y9c_review.lineage import EDGES

RELATION_TYPES = {"SUMS_TO", "EXCLUDES", "STAYS_ON", "CARVE_OUT", "THRESHOLD", "DOES_NOT_INCLUDE"}


def connection():
    return (
        os.environ.get("NEO4J_URI", "bolt://localhost:7688"),
        os.environ.get("NEO4J_USER", "neo4j"),
        os.environ.get("NEO4J_PASSWORD", "y9c-review-local"),
    )


def load_graph(catalog: dict | None = None) -> dict:
    from neo4j import GraphDatabase

    catalog = catalog or load_catalog()
    changes = load_changes()
    uri, user, password = connection()
    driver = GraphDatabase.driver(uri, auth=(user, password), connection_timeout=3)
    try:
        driver.verify_connectivity()
        with driver.session() as session:
            session.run("MATCH (n) DETACH DELETE n")
            for line in catalog["lines"]:
                session.run(
                    """
                    MERGE (l:Line {id: $id})
                    SET l.schedule = $schedule, l.line_number = $line_number,
                        l.caption = $caption, l.review = $review, l.notes = $notes
                    """,
                    id=line["id"],
                    schedule=line["schedule"],
                    line_number=line["line_number"],
                    caption=line["caption"],
                    review=line["review"],
                    notes=line["notes"],
                )
                for series in line["series"]:
                    session.run(
                        """
                        MATCH (l:Line {id: $id})
                        MERGE (s:Series {code: $code})
                        SET s.name = $name, s.start = $start, s.excerpt = $excerpt,
                            s.in_extract = $in_extract
                        MERGE (l)-[:REPORTED_AS]->(s)
                        """,
                        id=line["id"],
                        code=series["code"],
                        name=series["name"],
                        start=series["start"],
                        excerpt=(series["excerpt"] or "")[:400],
                        in_extract=series["in_mdrm_extract"],
                    )
            for edge in EDGES:
                if edge["type"] not in RELATION_TYPES:
                    raise ValueError(edge["type"])
                session.run(
                    f"""
                    MATCH (a:Line {{id: $src}}), (b:Line {{id: $dst}})
                    MERGE (a)-[r:{edge["type"]}]->(b)
                    SET r.note = $note, r.basis = $basis
                    """,
                    src=edge["src"],
                    dst=edge["dst"],
                    note=edge["note"],
                    basis=edge["basis"],
                )
            for change_id, change in changes.items():
                session.run(
                    """
                    MERGE (c:Change {id: $id})
                    SET c.title = $title, c.status = $status, c.file_no = $file_no
                    """,
                    id=change_id,
                    title=change["tab_title"],
                    status=change["status"],
                    file_no=change["file_no"],
                )
                for passage in change["passages"]:
                    session.run(
                        """
                        MATCH (c:Change {id: $change_id})
                        MERGE (p:Passage {id: $id})
                        SET p.label = $label, p.text = $text
                        MERGE (c)-[:HAS_PASSAGE]->(p)
                        """,
                        change_id=change_id,
                        id=passage["id"],
                        label=passage["label"],
                        text=passage["text"],
                    )
                    for line_id in passage["names"]:
                        session.run(
                            """
                            MATCH (p:Passage {id: $passage_id}), (l:Line {id: $line_id})
                            MERGE (p)-[:NAMES]->(l)
                            """,
                            passage_id=passage["id"],
                            line_id=line_id,
                        )
            nodes = session.run("MATCH (n) RETURN count(n) AS nodes").single()["nodes"]
            rels = session.run("MATCH ()-[r]->() RETURN count(r) AS rels").single()["rels"]
        return {"ok": True, "uri": uri, "nodes": nodes, "relationships": rels}
    finally:
        driver.close()


TRACE_CYPHER = """
MATCH (focus:Line {id: $line})
OPTIONAL MATCH (focus)-[:REPORTED_AS]->(series:Series)
OPTIONAL MATCH (focus)-[rel]->(other:Line)
OPTIONAL MATCH (passage:Passage)-[:NAMES]->(focus)
OPTIONAL MATCH (change:Change)-[:HAS_PASSAGE]->(passage)
RETURN focus, collect(DISTINCT series) AS series,
       collect(DISTINCT {type: type(rel), note: rel.note, basis: rel.basis,
                         id: other.id, schedule: other.schedule,
                         line_number: other.line_number, caption: other.caption}) AS links,
       collect(DISTINCT {id: passage.id, label: passage.label, change: change.id}) AS passages
""".strip()


def _driver():
    from neo4j import GraphDatabase

    uri, user, password = connection()
    return uri, GraphDatabase.driver(uri, auth=(user, password), connection_timeout=3)


def _identity(kind: str, node) -> str:
    if kind == "Series":
        return node.get("code") or ""
    return node.get("id") or ""


def _public_node(kind: str, node) -> dict | None:
    identity = _identity(kind, node)
    if not identity:
        return None
    if kind == "Series":
        title, detail, schedule = identity, (node.get("name") or "")[:100], ""
    elif kind == "Line":
        title = f"{node.get('schedule') or ''} {node.get('line_number') or ''}".strip()
        detail = (node.get("caption") or "")[:110]
        schedule = node.get("schedule") or ""
    elif kind == "Passage":
        title, detail, schedule = node.get("label") or identity, "", ""
    else:
        title = node.get("file_no") or identity
        detail = node.get("title") or ""
        schedule = ""
    return {"id": identity, "kind": kind, "title": title, "detail": detail, "schedule": schedule}


def fetch_all() -> dict:
    """Every node and relationship in the project database."""
    uri, driver = _driver()
    cypher = "MATCH (n) RETURN labels(n)[0] AS kind, n"
    edge_cypher = """
    MATCH (a)-[r]->(b)
    RETURN labels(a)[0] AS ak, a, labels(b)[0] AS bk, b, type(r) AS type, r.note AS note
    """.strip()
    try:
        driver.verify_connectivity()
        with driver.session() as session:
            nodes = []
            seen = set()
            for row in session.run(cypher):
                node = _public_node(row["kind"], row["n"])
                if node is None or node["id"] in seen:
                    continue
                seen.add(node["id"])
                nodes.append(node)
            edges = []
            used = set()
            for row in session.run(edge_cypher):
                source = _identity(row["ak"], row["a"])
                target = _identity(row["bk"], row["b"])
                if not source or not target:
                    continue
                key = (source, target, row["type"])
                if key in used:
                    continue
                used.add(key)
                edges.append({
                    "source": source,
                    "target": target,
                    "type": row["type"],
                    "note": row["note"] or "",
                })
        return {
            "ok": True,
            "uri": uri,
            "browser": "http://localhost:7475",
            "cypher": cypher,
            "nodes": nodes,
            "edges": edges,
        }
    except Exception as exc:
        return {"ok": False, "uri": uri, "browser": "http://localhost:7475", "error": str(exc), "cypher": cypher, "nodes": [], "edges": []}
    finally:
        driver.close()


def fetch_graph(change_id: str, line_id: str | None = None) -> dict:
    """Neighborhood of one change file, read live from Neo4j."""
    uri, driver = _driver()
    cypher = """
    MATCH (c:Change {id: $change})-[:HAS_PASSAGE]->(p:Passage)
    OPTIONAL MATCH (p)-[:NAMES]->(named:Line)
    RETURN c, collect(DISTINCT p) AS passages, collect(DISTINCT named) AS named
    """.strip()
    try:
        driver.verify_connectivity()
        with driver.session() as session:
            row = session.run(cypher, change=change_id).single()
            if row is None or row["c"] is None:
                return {"ok": False, "uri": uri, "error": f"No change {change_id} in Neo4j.", "cypher": cypher, "nodes": [], "edges": []}
            change = row["c"]
            nodes = {
                change["id"]: {
                    "id": change["id"],
                    "kind": "Change",
                    "title": change.get("file_no") or change["id"],
                    "detail": change.get("title") or "",
                }
            }
            edges = []
            line_ids = set()
            for passage in row["passages"]:
                if passage is None:
                    continue
                nodes[passage["id"]] = {
                    "id": passage["id"],
                    "kind": "Passage",
                    "title": passage.get("label") or passage["id"],
                    "detail": "",
                }
                edges.append({"source": change["id"], "target": passage["id"], "type": "HAS_PASSAGE", "note": ""})
            for line in row["named"]:
                if line is None:
                    continue
                line_ids.add(line["id"])
                nodes[line["id"]] = _line_node(line)
            name_rows = session.run(
                """
                MATCH (p:Passage)-[:NAMES]->(l:Line)
                WHERE p.id IN $ids
                RETURN p.id AS source, l.id AS target
                """,
                ids=[node_id for node_id, node in nodes.items() if node["kind"] == "Passage"],
            )
            for name in name_rows:
                edges.append({"source": name["source"], "target": name["target"], "type": "NAMES", "note": ""})
            if line_id and line_id not in line_ids:
                focus = session.run("MATCH (l:Line {id: $id}) RETURN l", id=line_id).single()
                if focus and focus["l"] is not None:
                    line_ids.add(line_id)
                    nodes[line_id] = _line_node(focus["l"])
            if line_ids:
                for series in session.run(
                    """
                    MATCH (l:Line)-[:REPORTED_AS]->(s:Series)
                    WHERE l.id IN $ids
                    RETURN l.id AS line, s.code AS code, s.name AS name, s.start AS start
                    """,
                    ids=list(line_ids),
                ):
                    code = series["code"]
                    nodes[code] = {
                        "id": code,
                        "kind": "Series",
                        "title": code,
                        "detail": (series["name"] or "")[:80],
                    }
                    edges.append({"source": series["line"], "target": code, "type": "REPORTED_AS", "note": series["start"] or ""})
                for rel in session.run(
                    """
                    MATCH (a:Line)-[r]->(b:Line)
                    WHERE a.id IN $ids OR b.id IN $ids
                    RETURN a.id AS source, b.id AS target, type(r) AS type, r.note AS note,
                           a.schedule AS asched, a.line_number AS anum, a.caption AS acap,
                           b.schedule AS bsched, b.line_number AS bnum, b.caption AS bcap
                    """,
                    ids=list(line_ids),
                ):
                    if rel["source"] not in nodes:
                        nodes[rel["source"]] = {
                            "id": rel["source"], "kind": "Line",
                            "title": f"{rel['asched']} {rel['anum']}",
                            "detail": rel["acap"] or "",
                        }
                    if rel["target"] not in nodes:
                        nodes[rel["target"]] = {
                            "id": rel["target"], "kind": "Line",
                            "title": f"{rel['bsched']} {rel['bnum']}",
                            "detail": rel["bcap"] or "",
                        }
                    edges.append({
                        "source": rel["source"],
                        "target": rel["target"],
                        "type": rel["type"],
                        "note": rel["note"] or "",
                    })
        return {
            "ok": True,
            "uri": uri,
            "browser": "http://localhost:7475",
            "cypher": cypher,
            "nodes": list(nodes.values()),
            "edges": edges,
            "focus": line_id,
        }
    except Exception as exc:
        return {"ok": False, "uri": uri, "browser": "http://localhost:7475", "error": str(exc), "cypher": cypher, "nodes": [], "edges": []}
    finally:
        driver.close()


def _line_node(line) -> dict:
    return {
        "id": line["id"],
        "kind": "Line",
        "title": f"{line.get('schedule') or ''} {line.get('line_number') or ''}".strip(),
        "detail": (line.get("caption") or "")[:90],
    }


def trace_line(line_id: str) -> dict:
    uri, driver = _driver()
    try:
        driver.verify_connectivity()
        with driver.session() as session:
            row = session.run(TRACE_CYPHER, line=line_id).single()
        if row is None or row["focus"] is None:
            return {"ok": False, "uri": uri, "cypher": TRACE_CYPHER, "error": f"No line {line_id}.", "steps": []}
        focus = row["focus"]
        steps = [{
            "kind": "Line",
            "title": f"{focus.get('schedule')} {focus.get('line_number')}",
            "detail": focus.get("caption") or "",
        }]
        for series in row["series"]:
            if series is None:
                continue
            steps.append({
                "kind": "Series",
                "title": series.get("code") or "",
                "detail": series.get("name") or "",
            })
        for link in row["links"]:
            if not link or not link.get("type") or not link.get("id"):
                continue
            steps.append({
                "kind": link["type"],
                "title": f"{link.get('schedule')} {link.get('line_number')}",
                "detail": link.get("note") or "",
            })
        for passage in row["passages"]:
            if not passage or not passage.get("id"):
                continue
            steps.append({
                "kind": "Named by",
                "title": passage.get("label") or passage["id"],
                "detail": f"Change file {passage.get('change') or ''}",
            })
        return {"ok": True, "uri": uri, "cypher": TRACE_CYPHER, "line": line_id, "steps": steps}
    except Exception as exc:
        return {"ok": False, "uri": uri, "cypher": TRACE_CYPHER, "error": str(exc), "steps": []}
    finally:
        driver.close()


def graph_status() -> dict:
    uri, user, password = connection()
    try:
        from neo4j import GraphDatabase

        driver = GraphDatabase.driver(uri, auth=(user, password), connection_timeout=2)
        try:
            driver.verify_connectivity()
            with driver.session() as session:
                nodes = session.run("MATCH (n) RETURN count(n) AS nodes").single()["nodes"]
            return {"ok": True, "uri": uri, "nodes": nodes}
        finally:
            driver.close()
    except Exception as exc:
        return {"ok": False, "uri": uri, "error": str(exc)}


def wait_and_load(attempts: int = 30) -> dict:
    last = {"ok": False, "error": "not started"}
    for _ in range(attempts):
        try:
            return load_graph()
        except Exception as exc:
            last = {"ok": False, "error": str(exc)}
            if "Unauthorized" in last["error"] or "Authentication" in last["error"]:
                break
            time.sleep(2)
    return last


def main():
    result = wait_and_load()
    if not result.get("ok"):
        raise SystemExit(
            "Could not load Neo4j at bolt://localhost:7688. "
            "Start it with: docker compose up -d\n"
            f"{result.get('error', '')}"
        )
    print(
        f"Loaded {result['nodes']} nodes and {result['relationships']} relationships "
        f"into {result['uri']}"
    )


if __name__ == "__main__":
    main()


def local_public_graph() -> dict:
    """Use the same supplied catalog, passages, and public edges without Neo4j."""
    from y9c_review.catalog import load_catalog
    from y9c_review.changes import load_changes
    from y9c_review.lineage import EDGES
    nodes, edges = {}, []
    for line in load_catalog()['lines']:
        nodes[line['id']] = {**_line_node(line), 'schedule': line['schedule']}
        for series in line.get('series', []):
            sid = 'series:' + series['code']
            nodes[sid] = {'id': sid, 'kind': 'Series', 'title': series['code'], 'detail': series.get('name', '')}
            edges.append({'source': line['id'], 'target': sid, 'type': 'REPORTED_AS', 'note': series.get('name', '')})
    for cid, change in load_changes().items():
        nodes[cid] = {'id': cid, 'kind': 'Change', 'title': change['tab_title'], 'detail': change.get('cite', '')}
        for passage in change['passages']:
            pid = cid + ':' + passage['id']
            nodes[pid] = {'id': pid, 'kind': 'Passage', 'title': passage['label'], 'detail': passage['text']}
            edges.append({'source': cid, 'target': pid, 'type': 'HAS_PASSAGE', 'note': passage['label']})
            for lid in passage.get('names', []):
                if lid in nodes:
                    edges.append({'source': pid, 'target': lid, 'type': 'NAMES', 'note': passage['text']})
    edges.extend({'source': e['src'], 'target': e['dst'], 'type': e['type'], 'note': e['note']} for e in EDGES if e['src'] in nodes and e['dst'] in nodes)
    return {'ok': True, 'source': 'local public catalog', 'nodes': list(nodes.values()), 'edges': edges}


def local_trace(line_id, change_id='ndfi-2026'):
    from y9c_review.catalog import line_by_id, load_catalog
    from y9c_review.changes import load_changes
    from y9c_review.lineage import trace_for
    lines = line_by_id(load_catalog())
    if line_id not in lines:
        return {'ok': False, 'error': 'This line is not in the reporting catalog.', 'steps': []}
    changes = load_changes()
    trace = trace_for(lines[line_id], lines, changes.get(change_id, changes['ndfi-2026']))
    return {'ok': True, 'source': 'local public catalog', 'line': line_id,
            'steps': [{'kind': s['k'], 'title': s['t'], 'detail': s['d']} for s in trace['steps']], 'tasks': trace['tasks']}
