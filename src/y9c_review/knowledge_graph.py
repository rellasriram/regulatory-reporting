"""Read and explore versioned Atlas graphs in Neo4j."""

import json
import re

from neo4j import READ_ACCESS, unit_of_work
from neo4j.graph import Node, Path, Relationship

from y9c_review.documents import get_document
from y9c_review.graph_load import _driver


def generic_graph(identifier, payload):
    """Build source-cited structure from indexed instructions for an additional report."""
    from y9c_review.report_workspaces import REPORTS

    meta = payload['document']
    code = REPORTS[meta['report']][0]
    nodes = {identifier: {'id': identifier, 'kind': 'report', 'label': code,
                          'title': meta['filename'], 'document': identifier}}
    edges = set()

    def add(key, kind, label, **properties):
        nodes.setdefault(key, {'id': key, 'kind': kind, 'label': label, **properties})

    def link(source, target, kind):
        edges.add((source, target, kind))

    schedule = None
    for section in payload['sections']:
        page, content = section['page'], section['text']
        page_id = f'{identifier}:page:{page}'
        add(page_id, 'evidence', f'PDF page {page}', document=identifier, page=page)
        found = re.search(r'(?mi)^\s*Schedule\s+([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*)\b(?=\s|[—–:])', content)
        if found:
            schedule = found[1].upper()
        parent = identifier
        if schedule:
            parent = f'{identifier}:schedule:{schedule}'
            add(parent, 'schedule', f'Schedule {schedule}', document=identifier, page=page)
            link(identifier, parent, 'CONTAINS')
        link(parent, page_id, 'HAS_EVIDENCE')
        item_matches = list(re.finditer(r'(?mi)^\s*(?:Line\s+)?Item\s+(\d+[A-Z]?(?:[.()]\w+)*)(?=\s|[.:])', content))
        groups = [(page_id, content[:item_matches[0].start()] if item_matches else content)]
        for index, match in enumerate(item_matches):
            item_id = f'{page_id}:item:{match[1]}'
            add(item_id, 'line_item', f'Item {match[1]}', document=identifier, page=page)
            link(parent, item_id, 'HAS_ITEM')
            link(item_id, page_id, 'DEFINED_BY')
            end = item_matches[index + 1].start() if index + 1 < len(item_matches) else len(content)
            groups.append((item_id, content[match.start():end]))
        for source, text in groups:
            for mdrm in set(re.findall(r'\b(?:BH[A-Z]{2}|RCFD|RCON|RCFN|RCFA|RSSD|RIAD)[A-Z0-9]{4}\b', text)):
                add(mdrm, 'mdrm', mdrm)
                link(source, mdrm, 'EXPLICIT_CODE')
    return {'nodes': list(nodes.values()), 'edges': [
        {'source': a, 'target': b, 'type': kind} for a, b, kind in sorted(edges)
    ]}


def validate_snapshot(identifier):
    meta = get_document(identifier)['document']
    if meta['kind'] != 'instructions':
        raise ValueError('Choose an indexed instruction version.')
    return meta


def graph_overview(identifier, kind):
    meta = validate_snapshot(identifier)
    _, driver = _driver()
    try:
        with driver.session(default_access_mode=READ_ACCESS) as session:
            snapshot = session.run(
                'MATCH (s:AtlasSnapshot {id:$snapshot}) RETURN s.id AS id',
                snapshot=identifier,
            ).single()
            result = {'document': meta, 'synced': snapshot is not None, 'types': [],
                      'relationships': [], 'nodes': []}
            if snapshot is None:
                return result
            result['types'] = session.run(
                '''MATCH (n:AtlasNode {snapshot:$snapshot})
                RETURN n.kind AS kind, count(n) AS count ORDER BY kind''', snapshot=identifier,
            ).data()
            result['relationships'] = session.run(
                '''MATCH (:AtlasNode {snapshot:$snapshot})-[r:ATLAS_RELATIONSHIP]->(:AtlasNode {snapshot:$snapshot})
                RETURN r.kind AS kind, count(r) AS count ORDER BY kind''', snapshot=identifier,
            ).data()
            result['nodes'] = session.run(
                '''MATCH (n:AtlasNode {snapshot:$snapshot, kind:$kind})
                WHERE $after = '' OR n.atlas_id > $after
                RETURN n.atlas_id AS id, n.label AS label ORDER BY id LIMIT 101''',
                snapshot=identifier, kind=kind[0], after=kind[1],
            ).data()
            return result
    finally:
        driver.close()


def neighborhood(identifier, focus, direction, relationship=''):
    validate_snapshot(identifier)
    if direction not in ('both', 'in', 'out'):
        raise ValueError('Choose a graph direction.')
    _, driver = _driver()
    try:
        with driver.session(default_access_mode=READ_ACCESS) as session:
            result = session.run(
                '''MATCH (n:AtlasNode {snapshot:$snapshot, atlas_id:$focus})
                OPTIONAL MATCH (n)-[r:ATLAS_RELATIONSHIP]-(m:AtlasNode {snapshot:$snapshot})
                WHERE ($direction = 'both' OR ($direction = 'out' AND startNode(r) = n)
                    OR ($direction = 'in' AND endNode(r) = n))
                  AND ($relationship = '' OR r.kind = $relationship)
                RETURN n,r,m ORDER BY r.kind,m.atlas_id LIMIT 80''',
                snapshot=identifier, focus=focus, direction=direction, relationship=relationship,
            )
            return graph_result(result.fetch(80), identifier)
    finally:
        driver.close()


def search_nodes(identifier, term):
    validate_snapshot(identifier)
    term = term.strip()[:120]
    if not term:
        return {'matches': []}
    _, driver = _driver()
    try:
        with driver.session(default_access_mode=READ_ACCESS) as session:
            rows = session.run(
                """MATCH (n:AtlasNode {snapshot:$snapshot})
                WHERE toLower(n.atlas_id) CONTAINS toLower($term)
                   OR toLower(n.label) CONTAINS toLower($term)
                   OR toLower(n.title) CONTAINS toLower($term)
                RETURN n.atlas_id AS id, n.label AS label, n.kind AS kind, n.title AS title
                ORDER BY CASE WHEN toLower(n.atlas_id) = toLower($term) THEN 0
                              WHEN toLower(n.label) = toLower($term) THEN 1 ELSE 2 END, id
                LIMIT 30""", snapshot=identifier, term=term,
            ).data()
            return {'matches': rows}
    finally:
        driver.close()


# Strip literals and comments before checking prohibited clauses. An EXPLAIN
# check below also verifies the actual Neo4j plan's read/write classification.
_LITERALS = re.compile(r"""'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|`(?:``|[^`])*`|//[^\n]*|/\*.*?\*/""", re.S)
_UNSAFE = re.compile(r'\b(CALL|LOAD|CREATE|MERGE|SET|DETACH|DELETE|REMOVE|DROP|ALTER|GRANT|DENY|REVOKE|FOREACH|USE|SHOW|TERMINATE|PROFILE|EXPLAIN|INSERT|FINISH)\b', re.I)


def query_graph(identifier, statement, parameters=None):
    validate_snapshot(identifier)
    if not isinstance(statement, str) or not statement.strip() or len(statement) > 10000:
        raise ValueError('Enter a read-only Cypher query of up to 10,000 characters.')
    tokens = _LITERALS.sub(' ', statement)
    if ';' in tokens or _UNSAFE.search(tokens):
        raise ValueError('Run one read-only Cypher query. Writes, procedures, and imports are disabled.')
    _, driver = _driver()
    try:
        with driver.session(default_access_mode=READ_ACCESS) as session:
            @unit_of_work(timeout=8)
            def read(tx):
                params = {**(parameters or {}), 'snapshot': identifier}
                plan = tx.run('EXPLAIN ' + statement, params).consume()
                if plan.query_type != 'r':
                    raise ValueError('The query must be read-only.')
                result = tx.run(statement, params)
                return graph_result(result.fetch(101), identifier)

            return session.execute_read(read)
    finally:
        driver.close()


def graph_result(records, snapshot):
    nodes, edges = {}, {}

    def convert(value):
        if isinstance(value, Node):
            key = value.get('atlas_id')
            if key and value.get('snapshot') == snapshot:
                nodes[key] = {'id': key, **{
                    prop: value.get(prop) for prop in ('kind', 'label', 'title', 'document', 'page', 'dictionary_type', 'target_code', 'lineage_origin', 'preview_json')
                }}
                return key
            return value.get('atlas_id') or str(value.element_id)
        if isinstance(value, Relationship):
            source, target = convert(value.start_node), convert(value.end_node)
            if source in nodes and target in nodes:
                edges[value.element_id] = {'source': source, 'target': target, 'type': value.get('kind', value.type)}
            return value.get('kind', value.type)
        if isinstance(value, Path):
            return [convert(entity) for entity in (*value.nodes, *value.relationships)]
        if isinstance(value, list):
            return [convert(item) for item in value]
        if isinstance(value, dict):
            return {key: convert(item) for key, item in value.items()}
        if isinstance(value, (str, int, float, bool)) or value is None:
            return value
        return str(value)

    rows = [{key: convert(value) for key, value in record.items()} for record in records[:100]]
    return {'nodes': list(nodes.values()), 'edges': list(edges.values()),
            'rows': rows, 'truncated': len(records) > 100}


_TABLE_PATH = """
MATCH p=(field:AtlasNode {snapshot:$snapshot,kind:'mdrm'})
 -[:ATLAS_RELATIONSHIP {kind:'CALCULATED_BY'}]->(rule:AtlasNode {snapshot:$snapshot})
 -[delegation:ATLAS_RELATIONSHIP*0..1]->(logic:AtlasNode {snapshot:$snapshot})
 -[:ATLAS_RELATIONSHIP {kind:'READS'}]->(column:AtlasNode {snapshot:$snapshot,kind:'column'})
 -[:ATLAS_RELATIONSHIP {kind:'COLUMN_OF'}]->(source:AtlasNode {snapshot:$snapshot,kind:'table'})
WHERE all(link IN delegation WHERE link.kind = 'USES_CLASSIFICATION')
  AND NOT source.atlas_id STARTS WITH 'dictionary:'
"""
_SCHEDULE_PATH = """
MATCH p=(schedule:AtlasNode {snapshot:$snapshot,kind:'schedule',atlas_id:$value})
 -[reference:ATLAS_RELATIONSHIP]->(line:AtlasNode {snapshot:$snapshot})
 -[mapping:ATLAS_RELATIONSHIP]->(field:AtlasNode {snapshot:$snapshot,kind:'mdrm'})
WHERE reference.kind IN ['HAS_ITEM','HAS_EVIDENCE']
  AND mapping.kind IN ['EXPLICIT_CODE','CATALOG_MAPPING','REPORTED_AS']
  AND (line.kind = 'line_item' OR
       (line.kind = 'evidence' AND line.label =~ '(?i)^(?:m[.]?)?[0-9].*'))
  AND ($item = '' OR line.label = $item)
"""
_QUESTIONS = {
    'table': _TABLE_PATH + """
 AND source.label = $value
RETURN DISTINCT field.atlas_id AS MDRM, column.label AS Column, logic.label AS Rule, coalesce(source.lineage_origin, "Configured lineage") AS Lineage, p
ORDER BY MDRM, Column LIMIT 101""",
    'sources': _TABLE_PATH + """
 AND field.atlas_id = $value
RETURN DISTINCT source.label AS `Source table`, column.label AS Column, logic.label AS Rule, coalesce(source.lineage_origin, "Configured lineage") AS Lineage, p
ORDER BY `Source table`, Column LIMIT 101""",
    'schedule': _SCHEDULE_PATH + """
RETURN DISTINCT line.label AS `Line item`, field.atlas_id AS MDRM, mapping.kind AS Evidence, p
ORDER BY `Line item`, MDRM LIMIT 101""",
    'columns': """
MATCH p=(n:AtlasNode {snapshot:$snapshot,kind:'column'})
 -[:ATLAS_RELATIONSHIP {kind:'COLUMN_OF'}]->(source:AtlasNode {snapshot:$snapshot,kind:'table',label:$value})
RETURN DISTINCT n.label AS Column, n.title AS Definition,
       coalesce(n.lineage_origin, 'Configured lineage') AS Lineage, p
ORDER BY Column LIMIT 101""",
    'validation': """
MATCH p=(target:AtlasNode {snapshot:$snapshot,kind:'mdrm'})
 -[:ATLAS_RELATIONSHIP {kind:'VALIDATED_BY'}]->(check:AtlasNode {snapshot:$snapshot})
 -[:ATLAS_RELATIONSHIP {kind:'REFERENCES_MDRM'}]->(input:AtlasNode {snapshot:$snapshot,kind:'mdrm'})
WHERE $value IN [target.atlas_id,input.atlas_id]
RETURN DISTINCT target.atlas_id AS Target, check.label AS `Published edit`, input.atlas_id AS Input, p
ORDER BY Target, `Published edit`, Input LIMIT 101""",
}


def investigation_options(identifier, schedule=''):
    if schedule:
        query = _SCHEDULE_PATH + ' RETURN DISTINCT line.label AS label ORDER BY label LIMIT 101'
        rows = query_graph(identifier, query, {'value': schedule, 'item': ''})['rows']
        return {'items': [row['label'] for row in rows]}
    rows = query_graph(identifier, """
        MATCH (n:AtlasNode {snapshot:$snapshot})
        WHERE n.kind IN ['schedule','table'] AND NOT n.atlas_id STARTS WITH 'dictionary:'
        RETURN DISTINCT CASE WHEN n.kind = 'table' THEN n.label ELSE n.atlas_id END AS id,
                        n.label AS label, n.kind AS kind ORDER BY kind, label, id LIMIT 100
    """)['rows']
    return {'schedules': [row for row in rows if row['kind'] == 'schedule'],
            'tables': [row for row in rows if row['kind'] == 'table']}


def investigate(identifier, question, value, item=''):
    statement = _QUESTIONS.get(question)
    if not statement or not isinstance(value, str) or not value.strip():
        raise ValueError('Choose a question and reporting scope.')
    parameters = {'value': value.strip(), 'item': item}
    result = query_graph(identifier, statement, parameters)
    result['cypher'] = re.sub(r'\$(value|item)\b', lambda match: json.dumps(parameters[match[1]]), statement.strip())
    for row in result['rows']:
        row.pop('p', None)
    return result
