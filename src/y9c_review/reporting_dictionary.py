"""Sample data dictionary and executable CASE lineage for report investigations.

Configured mappings retain their real sample files. Other discovered identifiers
receive an explicitly synthetic staging-contract example, never an inferred bank rule.
"""
import csv
import hashlib
import json
import sqlite3
from pathlib import Path
from threading import RLock
from y9c_review import implementation as impl
from y9c_review.trace_inventory import inventory

_LOCK=RLock()
COLUMN_DESCRIPTIONS={
 'loan_id':'Unique position identifier; joins a reporting contribution to its source record.',
 'amount_usd_thousands':'Position amount in USD thousands; the aggregation measure.',
 'counterparty_type':'Internal sample counterparty classification used by the inclusion rule.',
 'booking_office_country':'Booking-office country; used for domestic-office scope, not borrower domicile.',
 'secured_real_estate':'Sample exclusion flag for positions secured by real estate.',
 'margin_loan':'Sample exclusion flag for margin loans.'}

def literal(value):
    if isinstance(value,bool):return '1' if value else '0'
    if isinstance(value,(float,int)):return str(value)
    return "'"+str(value).replace("'","''")+"'"

def case_query(c,m,rule):
    field=lambda name:'p.'+impl.identifier(name)
    terms=[]
    for f in (rule['filters'],m['filters']):
        terms += [field(k)+' = '+literal(v) for k,v in f.items()]
    terms += ['p."_source" IN ('+', '.join(map(literal,rule['sources']))+')' if rule['sources'] else '1 = 0',
              field(rule['category_column'])+' IN ('+', '.join(map(literal,rule['categories']))+')' if rule['categories'] else '1 = 0']
    expression='CASE\n    WHEN '+'\n     AND '.join(terms)+'\n    THEN '+field(m['measure'])+'\n    ELSE 0\n  END'
    inputs='\n  UNION ALL\n'.join('  SELECT *, '+literal(s['id'])+' AS "_source" FROM '+impl.identifier(s['table'].replace('.','__')) for s in c['sources'])
    sql='WITH reporting_input AS (\n'+inputs+'\n)\nSELECT SUM(\n  '+expression+'\n) AS '+impl.identifier(m['code'])+'\nFROM reporting_input AS p;'
    # SQLite physical names use __ to represent the warehouse schema separator.
    return {'expression':expression,'sql':sql,'terms':terms}

def _sample_file(entries):
    folder=impl.WORKSPACE/'dictionary';folder.mkdir(exist_ok=True)
    path=folder/'reporting_positions.csv'
    codes=sorted(e['code'] for e in entries if not e['mapped'])
    signature=hashlib.sha256(json.dumps(['independent-staging-v2',codes]).encode()).hexdigest()
    stamp=folder/'manifest.json'
    with _LOCK:
        if not path.exists() or not stamp.exists() or json.loads(stamp.read_text()).get('signature')!=signature:
            temp=path.with_suffix('.tmp')
            with temp.open('w',newline='') as stream:
                writer=csv.DictWriter(stream,fieldnames=['position_id','mdrm_code','amount_usd_thousands','baseline_eligible','candidate_eligible','classification_reason'])
                writer.writeheader()
                for code in codes:
                    seed=int(hashlib.sha256(code.encode()).hexdigest()[:6],16)
                    rows=[('A',50+seed%450,1,1,'Included in both sample scopes'),('B',10+seed%90,0,1,'Candidate classification includes this sample position'),('C',25+seed%75,0,0,'Excluded in both sample scopes')]
                    for suffix,amount,before,after,reason in rows:
                        writer.writerow(dict(position_id=code+'-'+suffix,mdrm_code=code,amount_usd_thousands=amount,baseline_eligible=before,candidate_eligible=after,classification_reason=reason))
            temp.replace(path);stamp.write_text(json.dumps({'signature':signature,'sample_data':True,'note':'Generated staging-contract example. Eligibility flags are illustrative inputs, not model-extracted regulatory classifications.'}))
    return path

def metadata_for(entries):
    from y9c_review.paths import MDRM_CSV
    from y9c_review.catalog import load_mdrm
    if not MDRM_CSV.exists():return {}
    codes=sorted(e['code'] for e in entries)
    signature=hashlib.sha256(json.dumps([codes,MDRM_CSV.stat().st_mtime_ns]).encode()).hexdigest()[:16]
    folder=impl.WORKSPACE/'dictionary';folder.mkdir(exist_ok=True)
    path=folder/('mdrm-metadata-'+signature+'.json')
    with _LOCK:
        if path.exists():return json.loads(path.read_text())
        result=load_mdrm(set(codes));path.write_text(json.dumps(result));return result


def listing(document,baseline=None):
    data=inventory(document,baseline)
    metadata=metadata_for(data['items'])
    for e in data['items']:
        e['definition']=metadata.get(e['code'])
        refs=e['references'];best=next((r for r in refs if r['item'] and r['method']=='study_catalog'),next((r for r in refs if r['item']),refs[0] if refs else {}))
        m=e.get('mapping',{})
        e.update(schedule=m.get('schedule',best.get('schedule','Unresolved')),item=m.get('item',best.get('item','')),label=m.get('label',(e.get('definition') or {}).get('name') or best.get('title',e['code'])),dictionary_type='configured_sample' if e['mapped'] else 'generated_contract',calculation_available=True)
    _sample_file(data['items'])
    data['counts']['sample_contracts']=len(data['items'])-data['counts']['mapped']
    data['note']='Every entry has an executable sample CASE contract. Three use configured loan-source mappings; other entries use generated staging data and illustrative eligibility flags. These are not official formulas or institutional mappings.'
    return data

def detail(document,baseline,code):
    data=listing(document,baseline);entry=next((e for e in data['items'] if e['code']==code),None)
    if not entry:raise ValueError('MDRM not found in the selected dictionary.')
    verify_reference_highlights(entry)
    if not entry['mapped']:return generated_detail(data,entry)
    run=impl.current({'document':document,**({'baseline':baseline} if baseline else {})});m=next(r for r in run['results'] if r['code']==code);c=run['config']
    rules={side:case_query(c,m,c['rules'][side]) for side in ('baseline','proposed')}
    fields=[]
    for col in c['columns']:
        used=col['name'] in {m['measure'],c['primary_key'],c['rules']['baseline']['category_column'],c['rules']['proposed']['category_column'],*m['filters'],*c['rules']['baseline']['filters'],*c['rules']['proposed']['filters']}
        if used:fields.append({**col,'description':COLUMN_DESCRIPTIONS.get(col['name'],'Configured input field.'),'role':'measure' if col['name']==m['measure'] else 'key' if col['name']==c['primary_key'] else 'predicate'})
    changes=[]
    for key,label in [('categories','Counterparty inclusion'),('sources','Contributing source datasets'),('filters','Exclusion conditions')]:
        a,b=c['rules']['baseline'][key],c['rules']['proposed'][key]
        changes.append({'label':label,'field':c['rules']['proposed']['category_column'] if key=='categories' else '_source' if key=='sources' else ', '.join(sorted(set(a)|set(b))),'before':a,'after':b,'changed':a!=b})
    changes.append({'label':'MDRM-specific applicability','field':', '.join(m['filters']) or 'Consolidated scope','before':m['filters'],'after':m['filters'],'changed':False})
    for source in run['sources']:
        source['baseline_used']=source['id'] in c['rules']['baseline']['sources']
        source['candidate_used']=source['id'] in c['rules']['proposed']['sources']
    for record in m['records']:
        record['predicate_evaluations']=record_predicates(record,c,m)
    return package(entry,run['units'],m,rules,fields,run['sources'],changes,run.get('model'),run['run_id'],run['checks'])

def generated_detail(data,entry):
    path=_sample_file(data['items'])
    with path.open() as stream:rows=[r for r in csv.DictReader(stream) if r['mdrm_code']==entry['code']]
    for r in rows:
        for k in ('amount_usd_thousands','baseline_eligible','candidate_eligible'):r[k]=float(r[k])
    db=sqlite3.connect(':memory:');db.execute('CREATE TABLE reporting_positions (position_id TEXT,mdrm_code TEXT,amount_usd_thousands REAL,baseline_eligible INTEGER,candidate_eligible INTEGER,classification_reason TEXT)')
    db.executemany('INSERT INTO reporting_positions VALUES (?,?,?,?,?,?)',[tuple(r[k] for k in ['position_id','mdrm_code','amount_usd_thousands','baseline_eligible','candidate_eligible','classification_reason']) for r in rows])
    rules={};totals={}
    try:
        for side,column in [('baseline','baseline_eligible'),('proposed','candidate_eligible')]:
            expression=f'CASE\n    WHEN p.mdrm_code = {literal(entry["code"])}\n     AND p.{column} = 1\n    THEN p.amount_usd_thousands\n    ELSE 0\n  END'
            sql='SELECT SUM('+expression+') AS '+impl.identifier(entry['code'])+'\nFROM reporting_positions AS p;'
            rules[side]={'expression':expression,'sql':sql,'terms':[f'p.mdrm_code = {literal(entry["code"])}',f'p.{column} = 1']};totals[side]=db.execute(sql).fetchone()[0] or 0
    finally:db.close()
    records=[{**r,'record_id':r['position_id'],'_source':'reporting_positions','_table':'sample.reporting_positions','baseline':r['amount_usd_thousands']*r['baseline_eligible'],'proposed':r['amount_usd_thousands']*r['candidate_eligible'],'delta':r['amount_usd_thousands']*(r['candidate_eligible']-r['baseline_eligible']),'baseline_included':bool(r['baseline_eligible']),'proposed_included':bool(r['candidate_eligible'])} for r in rows]
    for record in records:
        record['predicate_evaluations']={side:[{'field':'mdrm_code','actual':record['mdrm_code'],'expected':entry['code'],'pass':record['mdrm_code']==entry['code']},{'field':flag,'actual':record[flag],'expected':1,'pass':record[flag]==1}] for side,flag in [('baseline','baseline_eligible'),('proposed','candidate_eligible')]}
    result={**totals,'delta':totals['proposed']-totals['baseline'],'records':records}
    fields=[{'name':name,'type':kind,'role':role,'description':description} for name,kind,role,description in [('position_id','text','key','Unique synthetic staging position.'),('mdrm_code','text','predicate','Explicit sample attribution to this reporting identifier.'),('amount_usd_thousands','number','measure','Synthetic contribution amount in USD thousands.'),('baseline_eligible','boolean','predicate','Illustrative baseline classification decision.'),('candidate_eligible','boolean','predicate','Illustrative candidate classification decision. Must be replaced by verified business classification logic.'),('classification_reason','text','annotation','Explanation of the generated sample classification.')]]
    source={'id':'reporting_positions','table':'sample.reporting_positions','label':'Generated reporting staging contract','filename':path.name,'format':'csv','baseline_used':True,'candidate_used':True,'row_count':len(rows),'rows':rows,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    return package(entry,'USD thousands',result,rules,fields,[source],[{'label':'Classification decision field','field':'candidate_eligible','before':'baseline_eligible = 1','after':'candidate_eligible = 1','changed':True}],None,'generated-'+source['sha256'][:12],[{'name':'Record deltas reconcile','pass':sum(r['delta'] for r in records)==result['delta']}])

def package(entry,units,result,rules,fields,sources,changes,model,run_id,checks):
    dependencies=[]
    for source in sources:
        for field in fields:
            if field['role']!='annotation':dependencies.append({'table':source['table'],'source_id':source['id'],'column':field['name'],'role':field['role'],'format':source['format']})
    body={'entry':entry,'units':units,'result':result,'rules':rules,'columns':fields,'sources':sources,'changes':changes,'model':model,'run_id':run_id,'checks':checks,'dependencies':dependencies,'sample_data':True,'needs_review':True,'note':'Generated staging eligibility is illustrative, not a model conclusion about a report change.' if entry['dictionary_type']=='generated_contract' else 'Configured sample CASE logic. A model proposal is unapproved and must be verified against the exact source change.'}
    body['impact_brief']=impact_brief(body)
    return body


def impact_brief(body):
    """Auditable sample reconciliation, never a regulatory approval decision."""
    result=body['result']; records=result.get('records',[])
    changed=sorted((r for r in records if r.get('delta',0)),key=lambda r:abs(r['delta']),reverse=True)
    observed=sum(r.get('delta',0) for r in records)
    checks=body['entry'].get('validation_checks',[])
    downstream=body['entry'].get('referenced_by_checks',[])
    return {
        'status':'Review required — sample scenario, not compliance approval',
        'units':body['units'],'run_id':body['run_id'],
        'business':{'baseline':result['baseline'],'candidate':result['proposed'],'difference':result['delta'],
                    'changed_records':len(changed),'drivers':[{'record_id':r['record_id'],'table':r.get('_table'),'difference':r['delta']} for r in changed],
                    'decisions':['Confirm that the cited requirement applies to this entity and reporting date.',
                                 'Approve the classification and source scope against the original PDF.',
                                 'Reconcile the candidate amount and review dependent published checks.']},
        'developer':{'predicate_changes':[c for c in body['changes'] if c['changed']],
                     'dependencies':body['dependencies'],
                     'source_versions':[{'table':s['table'],'filename':s.get('filename'),'sha256':s.get('sha256')} for s in body['sources']],
                     'regression_cases':[{'record_id':r['record_id'],'baseline_included':r.get('baseline_included'),
                                          'candidate_included':r.get('proposed_included'),'expected_baseline':r['baseline'],
                                          'expected_candidate':r['proposed'],'expected_difference':r['delta']} for r in records]},
        'reconciliation':{'record_difference':observed,'output_difference':result['delta'],'pass':abs(observed-result['delta'])<1e-8},
        'published_checks':{'target_checks':len(checks),'referencing_checks':len(downstream),
                            'downstream_mdrms':sorted(set(c['target_code'] for c in downstream))},
        'limitation':'Regression expectations are calculated from the current sample scenario; they do not independently validate regulatory interpretation.'}


def record_predicates(record,config,mapping):
    evaluations={}
    for side in ('baseline','proposed'):
        rule=config['rules'][side]
        tests=[{'field':'_source','actual':record['_source'],'expected':rule['sources'],'pass':record['_source'] in rule['sources']},
               {'field':rule['category_column'],'actual':record[rule['category_column']],'expected':rule['categories'],'pass':record[rule['category_column']] in rule['categories']}]
        for scope in (rule['filters'],mapping['filters']):
            for field,value in scope.items():tests.append({'field':field,'actual':record[field],'expected':value,'pass':record[field]==value})
        evaluations[side]=tests
    return evaluations


def verify_reference_highlights(entry):
    """Use the renderer's exact matching logic before advertising a highlight link."""
    import re
    import pymupdf
    from y9c_review import documents
    from y9c_review.comparison import mark_rects
    code=entry['code']; readers={}
    try:
        for ref in entry['references']:
            item=re.sub(r'\.([a-z0-9]+)',r'(\1)',ref.get('item') or entry.get('item') or '',flags=re.I)
            if ref['kind']=='form':spec={'mark':code[4:]+','+code}
            elif ref['method']=='published_edit_target' or not item:spec={'mark':code}
            else:spec={'phrase':'Line Item '+item}
            ref['highlight_spec']=spec;ref['highlight_count']=0
            identifier=ref['document']
            if identifier not in readers:
                path=documents.STORE/(identifier+'.pdf')
                readers[identifier]=pymupdf.open(path) if path.exists() else None
            reader=readers[identifier]
            if reader is not None and 1<=ref['page']<=len(reader):
                ref['highlight_count']=len(mark_rects(reader[ref['page']-1],spec.get('mark','').split(','),spec.get('phrase','').split('|')))
    finally:
        for reader in readers.values():
            if reader is not None:reader.close()
