"""Non-destructive Neo4j mirror of the full document evidence graph."""
from y9c_review.documents import get_document
from y9c_review.implementation import unified_graph as graph
from y9c_review.graph_load import _driver


def sync(identifier):
    payload=graph(identifier)
    metadata=get_document(identifier)['document']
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
        return {'ok':True,'nodes':len(rows),'relationships':len(payload['edges']),'browser':'http://localhost:7475',
                'cypher':f"MATCH (a:AtlasNode {{snapshot: '{identifier}'}})-[r:ATLAS_RELATIONSHIP]->(b) RETURN a,r,b LIMIT 100"}
    finally: driver.close()
