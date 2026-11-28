"""Non-destructive Neo4j mirror of the full document evidence graph."""
from y9c_review.documents import get_document
from y9c_review.implementation import unified_graph as graph
from y9c_review.graph_load import _driver


def sync(identifier):
    source = get_document(identifier)
    metadata = source['document']
    if metadata.get('kind', 'instructions') != 'instructions':
        raise ValueError('Choose an indexed instruction version.')
    if metadata.get('report', 'fr-y9c') == 'fr-y9c':
        payload = graph(identifier)
        for node in payload['nodes']:
            if node['id'] == identifier:
                node.update(kind='report', label='FR Y-9C')
            elif node.get('kind') == 'evidence' and (
                node['id'].startswith('implementation:item:') or
                (node['id'].startswith(identifier + ':') and node.get('key')
                 and not node['key'].split(':')[-1].startswith('general'))
            ):
                node['kind'] = 'line_item'
    else:
        from y9c_review.knowledge_graph import generic_graph
        payload = generic_graph(identifier, source)
    uri,driver=_driver()
    try:
        driver.verify_connectivity()
        with driver.session() as session:
            session.run('CREATE INDEX atlas_snapshot_identity IF NOT EXISTS FOR (n:AtlasNode) ON (n.snapshot,n.atlas_id)').consume()
            session.run('MERGE (s:AtlasSnapshot {id:$id}) SET s.filename=$name, s.version=$version, s.run_id=$run_id',id=identifier,name=metadata['filename'],version=metadata['version'],run_id=payload.get('run_id','configured')).consume()
            rows=[{'key':n['id'],'properties':{k:v for k,v in n.items() if k not in ('id','key') and isinstance(v,(str,int,float,bool))}} for n in payload['nodes']]
            for offset in range(0,len(rows),500):
                session.run('UNWIND $rows AS row MERGE (n:AtlasNode {snapshot:$snapshot,atlas_id:row.key}) SET n += row.properties, n.key=row.key',rows=rows[offset:offset+500],snapshot=identifier).consume()
            # Remove only obsolete generated nodes from this snapshot's earlier schema.
            session.run('MATCH (n:AtlasNode {snapshot:$snapshot}) WHERE n.atlas_id IS NULL DETACH DELETE n',snapshot=identifier).consume()
            # Retire only generated nodes absent from this refreshed workspace snapshot.
            session.run('MATCH (n:AtlasNode {snapshot:$snapshot}) WHERE NOT n.atlas_id IN $keys DETACH DELETE n',snapshot=identifier,keys=[n['id'] for n in payload['nodes']]).consume()
            # Migrate the previous standalone prototype into the unified graph.
            session.run("MATCH (n:AtlasImplementation {scenario:'synthetic-demo'}) DETACH DELETE n").consume()
            # Relationships are generated from the active workspace rule; replace
            # only this snapshot's generated edges so removed predicates do not linger.
            session.run('MATCH (:AtlasNode {snapshot:$snapshot})-[r:ATLAS_RELATIONSHIP]->() DELETE r',snapshot=identifier).consume()
            for offset in range(0,len(payload['edges']),1000):
                session.run('''UNWIND $rows AS row MATCH (a:AtlasNode {snapshot:$snapshot,atlas_id:row.source}), (b:AtlasNode {snapshot:$snapshot,atlas_id:row.target})
                MERGE (a)-[r:ATLAS_RELATIONSHIP {kind:row.type}]->(b) SET r.note=coalesce(row.note,'')''',rows=payload['edges'][offset:offset+1000],snapshot=identifier).consume()
        return {'ok':True,'nodes':len(payload['nodes']),'relationships':len(payload['edges']),'browser':'http://localhost:7475',
                'cypher':f"MATCH (a:AtlasNode {{snapshot: '{identifier}'}})-[r:ATLAS_RELATIONSHIP]->(b) RETURN a,r,b LIMIT 100"}
    finally: driver.close()


FIELD_CHECKS = """
MATCH (:AtlasSnapshot {id: $snapshot})
CALL {
    MATCH (target:AtlasNode {snapshot: $snapshot, atlas_id: $code})
          -[:ATLAS_RELATIONSHIP {kind: 'VALIDATED_BY'}]->(check:AtlasNode {snapshot: $snapshot})
    MATCH (check)-[:ATLAS_RELATIONSHIP {kind: 'REFERENCES_MDRM'}]->(input:AtlasNode {snapshot: $snapshot})
    RETURN target, check, input
    UNION
    MATCH (check:AtlasNode {snapshot: $snapshot})
          -[:ATLAS_RELATIONSHIP {kind: 'REFERENCES_MDRM'}]->(input:AtlasNode {snapshot: $snapshot, atlas_id: $code})
    MATCH (target:AtlasNode {snapshot: $snapshot})-[:ATLAS_RELATIONSHIP {kind: 'VALIDATED_BY'}]->(check)
    RETURN target, check, input
}
RETURN DISTINCT target.atlas_id AS target, check.label AS check, input.atlas_id AS input,
                check.document AS document, check.page AS page
ORDER BY target, check, input, page
LIMIT 100
"""


def field_checks(identifier, code):
    """Read the published check paths incident to a field in a synchronized snapshot."""
    if not code:
        raise ValueError('Select a reporting field.')
    metadata = get_document(identifier)['document']
    if metadata.get('report', 'fr-y9c') != 'fr-y9c':
        raise ValueError('Published validation paths are available for FR Y-9C.')
    _, driver = _driver()
    try:
        with driver.session() as session:
            snapshot = session.run(
                'MATCH (s:AtlasSnapshot {id: $snapshot}) RETURN s.run_id AS run_id',
                snapshot=identifier,
            ).single()
            if snapshot is None:
                return {'synced': False, 'paths': []}
            records = session.run(FIELD_CHECKS, snapshot=identifier, code=code)
            return {'synced': True, 'run_id': snapshot['run_id'], 'paths': records.data()}
    finally:
        driver.close()


BROWSER_URL = 'http://localhost:7475/browser/'


def available_browser_url():
    """Advertise the optional browser only after its HTTP endpoint answers."""
    from urllib.request import ProxyHandler, build_opener

    try:
        with build_opener(ProxyHandler({})).open(BROWSER_URL, timeout=1) as response:
            return BROWSER_URL if response.status == 200 else None
    except OSError:
        return None


def validation_paths(identifier, code):
    """Prefer a synchronized graph and keep published evidence available offline."""
    from neo4j.exceptions import DriverError, Neo4jError
    from y9c_review.regulatory_edits import checks

    try:
        result = field_checks(identifier, code)
        connected = True
    except (DriverError, Neo4jError, OSError):
        result = {'synced': False}
        connected = False
    if result['synced']:
        return {**result, 'source': 'neo4j', 'connected': connected,
                'browser_url': available_browser_url()}
    paths = {
        (edit['target_code'], f"{edit['type']} edit {edit['edit_number']}", referenced, edit['page'])
        for edit in checks(identifier) for referenced in edit['referenced_codes']
        if code in (edit['target_code'], referenced)
    }
    return {
        'source': 'local', 'connected': connected, 'synced': False,
        'browser_url': available_browser_url() if connected else None,
        'paths': [
            {'target': target, 'check': label, 'input': referenced, 'document': identifier, 'page': page}
            for target, label, referenced, page in sorted(paths)[:100]
        ],
    }
