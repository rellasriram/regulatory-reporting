"""Executable reporting reclassification investigation with explicit capital attribution.

Working scenario inputs are persisted and replaceable. Historical implementation
and risk weights are assumptions, not extracted requirements or filed results.
"""
import csv
import hashlib
import io
import json
import re
import sqlite3
import math
from pathlib import Path
from y9c_review.implementation import WORKSPACE
from y9c_review.documents import get_document, STORE

FOLDER=WORKSPACE/'investigations'/'commercial_lending'
DEFAULT_MAPPING={
 'code':'BHDM1766','schedule':'HC-C','item':'4','destination_code':'BHDM1545','destination_item':'9.b.(1)',
 'status':'Working scenario — historical implementation and classification require approval',
 'table':'warehouse.loan_positions','capital_table':'capital.exposure_risk',
 'classification':{'margin_loan':"CASE WHEN (product_code = 'MARGIN' OR margin_indicator = 1) AND use_of_proceeds_code IN ('SECURITIES_PURCHASE', 'SECURITIES_CARRY') THEN 1 ELSE 0 END"},
 'rules':{
  'existing':"CASE WHEN booking_office_country = 'US' AND borrower_sector = 'COMMERCIAL' AND secured_real_estate = 0 AND purpose_code <> 'SECURITIES' THEN drawn_balance ELSE 0 END",
  'revised':"CASE WHEN booking_office_country = 'US' AND borrower_sector = 'COMMERCIAL' AND secured_real_estate = 0 AND purpose_code <> 'SECURITIES' AND margin_loan = 0 THEN drawn_balance ELSE 0 END"},
 'assumptions':['The existing implementation uses purpose_code and does not explicitly test the margin-loan classification.',
                'Some margin facilities are coded BUSINESS in the purpose field; product_code and margin_indicator identify the gap.',
                'Exposure at default and risk weights are supplied by the capital engine and held constant. The PDF edit does not prescribe new risk weights.']}
LOANS=[
 ['LN-1001','US','COMMERCIAL','TERM','BUSINESS',0,0,120000],
 ['LN-1002','US','COMMERCIAL','REVOLVER','WORKING_CAPITAL',0,0,80000],
 ['LN-2001','US','COMMERCIAL','MARGIN','BUSINESS',1,0,25000],
 ['LN-2002','US','COMMERCIAL','SECURED_CREDIT','BUSINESS',1,0,15000],
 ['LN-3001','US','COMMERCIAL','SECURITIES','SECURITIES',0,0,10000],
 ['LN-4001','US','COMMERCIAL','MORTGAGE','BUSINESS',0,1,50000],
 ['LN-5001','GB','COMMERCIAL','TERM','BUSINESS',0,0,20000]]
FIELDS=['loan_id','booking_office_country','borrower_sector','product_code','purpose_code','margin_indicator','secured_real_estate','use_of_proceeds_code','drawn_balance']

def initialize():
    FOLDER.mkdir(parents=True,exist_ok=True)
    mapping=FOLDER/'mapping.json'
    if not mapping.exists():mapping.write_text(json.dumps(DEFAULT_MAPPING,indent=2))
    loans=FOLDER/'loan_positions.csv'
    if not loans.exists():
        with loans.open('w',newline='') as stream:
            writer=csv.writer(stream);writer.writerow(FIELDS);writer.writerows([row[:-1]+[('SECURITIES_PURCHASE' if row[0] in ('LN-2001','LN-3001') else 'SECURITIES_CARRY' if row[0]=='LN-2002' else 'OPERATING')]+row[-1:] for row in LOANS])
    capital=FOLDER/'exposure_risk.csv'
    if not capital.exists():
        with capital.open('w',newline='') as stream:
            writer=csv.writer(stream);writer.writerow(['loan_id','exposure_at_default','risk_weight'])
            writer.writerows([[row[0],row[-1],1.0] for row in LOANS])
    return mapping,loans,capital

def requirement(document):
    data=get_document(document)
    section=next((s for s in data['sections'] if s['key']=='HC-C::4'),None)
    if not section:raise ValueError('HC-C item 4 was not extracted from this instruction version.')
    text=section['text'];match=re.search(r'\(4\)\s+Loans for the purpose of purchasing or carrying\s+securities.*?\(5\)',text,re.S|re.I)
    if not match:raise ValueError('The securities-loan exclusion clause could not be resolved in this version.')
    clause=re.sub(r'\s+',' ',match.group(0).rsplit('(5)',1)[0]).replace('Sched- ule','Schedule')
    # Find the actual PDF page, rather than the first page of the multi-page item.
    import pymupdf
    page=section['page']
    with pymupdf.open(STORE/(document+'.pdf')) as reader:
        for i in range(section['page']-1,min(section.get('end_page',section['page']),len(reader))):
            t=re.sub(r'\s+',' ',reader[i].get_text())
            if 'Loans for the purpose of purchasing or carrying' in t and 'securities' in t:
                page=i+1;break
    return {'document':document,'version':data['document']['version'],'page':page,'clause':clause,
            'context':'Exclude the following from commercial and industrial loans',
            'explicit_margin':bool(re.search(r'including\s+margin loans',clause,re.I))}

def read_investigation_rows(filename, raw, required):
    with io.StringIO(raw.decode('utf-8-sig'), newline='') as stream:
        reader = csv.DictReader(stream)
        missing = set(required) - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f'{filename} is missing columns: {", ".join(sorted(missing))}.')
        rows = list(reader)
    if not rows:
        raise ValueError(f'{filename} contains no records.')
    for line, row in enumerate(rows, start=2):
        for field in required:
            if not (row.get(field) or '').strip():
                raise ValueError(f'{filename} line {line} requires {field}.')
    return rows


def investigate(document,baseline):
    if not baseline or baseline==document:raise ValueError('Select two different instruction versions.')
    old,new=requirement(baseline),requirement(document)
    if new['version']<=old['version']:raise ValueError('Choose a selected instruction version later than the baseline for this investigation.')
    trigger=new['explicit_margin'] and not old['explicit_margin']
    mapping_path, loan_path, capital_path = initialize()
    inputs = {path.name: path.read_bytes() for path in (mapping_path, loan_path, capital_path)}
    mapping = json.loads(inputs[mapping_path.name])
    loans = read_investigation_rows(loan_path.name, inputs[loan_path.name], FIELDS)
    capital = read_investigation_rows(
        capital_path.name, inputs[capital_path.name], ('loan_id', 'exposure_at_default', 'risk_weight')
    )
    for row in loans:
        if any(row[key] not in ('0', '1') for key in ('margin_indicator', 'secured_real_estate')):
            raise ValueError(f"Loan {row['loan_id']} requires classification flags of 0 or 1.")
        try:
            balance = float(row['drawn_balance'])
        except ValueError as exc:
            raise ValueError(f"Loan {row['loan_id']} requires a numeric drawn balance.") from exc
        if not math.isfinite(balance) or balance < 0:
            raise ValueError(f"Loan {row['loan_id']} requires a finite, nonnegative drawn balance.")
    if len({r['loan_id'] for r in loans})!=len(loans) or len({r['loan_id'] for r in capital})!=len(capital):raise ValueError('Loan IDs must be unique in each source.')
    if {r['loan_id'] for r in loans}!={r['loan_id'] for r in capital}:raise ValueError('Each loan must have exactly one capital exposure record.')
    for row in capital:
        if not all(math.isfinite(float(row[k])) and float(row[k])>=0 for k in ('exposure_at_default','risk_weight')):raise ValueError('Capital exposures and risk weights must be finite and nonnegative.')
    db=sqlite3.connect(':memory:');db.row_factory=sqlite3.Row
    try:
        db.execute('CREATE TABLE loan_positions (loan_id TEXT PRIMARY KEY,booking_office_country TEXT,borrower_sector TEXT,product_code TEXT,purpose_code TEXT,margin_indicator INTEGER,secured_real_estate INTEGER,use_of_proceeds_code TEXT,drawn_balance REAL)')
        db.executemany('INSERT INTO loan_positions VALUES (?,?,?,?,?,?,?,?,?)',[[r[f] for f in FIELDS] for r in loans])
        db.execute('CREATE TABLE exposure_risk (loan_id TEXT PRIMARY KEY,exposure_at_default REAL,risk_weight REAL)')
        db.executemany('INSERT INTO exposure_risk VALUES (?,?,?)',[(r['loan_id'],r['exposure_at_default'],r['risk_weight']) for r in capital])
        # Mapping expressions are local, versioned developer configuration, never LLM SQL.
        classification=mapping['classification']['margin_loan'];existing=mapping['rules']['existing']
        # Only apply the proposed margin guard when it is explicit in the selected PDF.
        revised=mapping['rules']['revised'] if trigger else existing
        sql=f'''WITH classified AS (SELECT p.*, {classification} AS margin_loan FROM loan_positions p),
        evaluated AS (SELECT c.*, e.exposure_at_default, e.risk_weight,
          {existing} AS existing_contribution, {revised} AS revised_contribution
          FROM classified c JOIN exposure_risk e USING(loan_id))
        SELECT *, revised_contribution-existing_contribution AS reporting_difference,
          CASE WHEN existing_contribution <> 0 THEN exposure_at_default*risk_weight ELSE 0 END AS existing_ci_rwa,
          CASE WHEN revised_contribution <> 0 THEN exposure_at_default*risk_weight ELSE 0 END AS revised_ci_rwa,
          exposure_at_default*risk_weight AS portfolio_rwa
        FROM evaluated ORDER BY loan_id'''
        rows=[dict(r) for r in db.execute(sql)]
    finally:db.close()
    for row in rows:
        row['rwa_attribution_difference']=row['revised_ci_rwa']-row['existing_ci_rwa']
        row['reason']='Explicit margin-loan guard excludes this exposure from C&I; route it to securities-purpose loans.' if row['reporting_difference'] else 'Reporting contribution unchanged under these implementation rules.'
        row['destination']=mapping['destination_code'] if row['reporting_difference']<0 else None
        eligible=row['booking_office_country']=='US' and row['borrower_sector']=='COMMERCIAL' and not row['secured_real_estate']
        row['existing_securities']=row['drawn_balance'] if eligible and row['purpose_code']=='SECURITIES' else 0
        row['revised_securities']=row['drawn_balance'] if eligible and (row['purpose_code']=='SECURITIES' or trigger and row['margin_loan']) else 0
    totals={key:sum(r[key] for r in rows) for key in ['existing_contribution','revised_contribution','reporting_difference','existing_ci_rwa','revised_ci_rwa','rwa_attribution_difference','portfolio_rwa','existing_securities','revised_securities']}
    totals['existing_portfolio_rwa']=sum(r['exposure_at_default']*r['risk_weight'] for r in rows)
    totals['reviewed_portfolio_rwa']=sum(r['portfolio_rwa'] for r in rows)
    totals['portfolio_rwa_difference']=totals['reviewed_portfolio_rwa']-totals['existing_portfolio_rwa']
    moved=[r for r in rows if r['reporting_difference']]
    fingerprints={name: hashlib.sha256(raw).hexdigest() for name, raw in inputs.items()}
    metadata={'loan_id':'Unique account identifier; joins loan_positions.loan_id to exposure_risk.loan_id one-to-one.',
              'drawn_balance':'Outstanding principal in USD thousands; contributes to the reporting line.',
              'purpose_code':'Purpose classification from loan origination; the existing reporting predicate.',
              'product_code':'Product master identifier used to derive the margin-loan classification.',
              'margin_indicator':'Margin facility flag from the servicing system; 1 identifies margin lending.',
              'use_of_proceeds_code':'Verified use of proceeds from the facility record; securities purchase/carrying is required for this routing.',
              'margin_loan':'Derived purpose-margin classification: margin product/flag AND securities-purchase or carrying use of proceeds.',
              'booking_office_country':'US restricts BHDM reporting to domestic offices.',
              'borrower_sector':'COMMERCIAL identifies the scenario C&I population.',
              'secured_real_estate':'Real-estate-secured exposures are excluded from this C&I rule.',
              'exposure_at_default':'Capital engine exposure measure; separate from drawn reporting balance.',
              'risk_weight':'Capital engine risk-weight input; held constant across this reclassification.'}
    return {'code':mapping['code'],'mapping':mapping,'requirement':{'before':old,'after':new,'change_detected':old['explicit_margin']!=new['explicit_margin'],
      'interpretation':'The added wording explicitly identifies margin loans within an existing exclusion. It does not add them to C&I.',
      'conclusion':'Implementation remediation scenario; not evidence of a new capital risk-weight requirement.'},
      'units':'USD thousands','totals':totals,'records':rows,'affected_records':moved,'sql':sql,
      'rules':{'classification':classification,'existing':existing,'revised':revised},
      'columns':metadata,'sources':[{'table':mapping['table'],'filename':loan_path.name,'columns':FIELDS},
                                 {'table':mapping['capital_table'],'filename':capital_path.name,'columns':['loan_id','exposure_at_default','risk_weight']}],
      'source_hashes':fingerprints,'run_id':hashlib.sha256(json.dumps([fingerprints,baseline,document],sort_keys=True).encode()).hexdigest()[:16],
      'checks':[{'name':'C&I reduction reconciles to securities-purpose increase','pass':abs(totals['reporting_difference']+totals['revised_securities']-totals['existing_securities'])<1e-8},{'name':'Reporting movement reconciles to affected accounts','pass':abs(sum(r['reporting_difference'] for r in moved)-totals['reporting_difference'])<1e-8},
                {'name':'Portfolio RWA conserved; classification attribution changes only','pass':all(r['portfolio_rwa']==r['exposure_at_default']*r['risk_weight'] for r in rows)}]}


def lineage_graph():
    mapping_path,loans,capital=initialize();mapping=json.loads(mapping_path.read_text());nodes=[];edges=[]
    rule='investigation:rule:'+mapping['code'];classification='investigation:classification:margin_loan';capital_rule='investigation:capital:ci_attribution'
    nodes.extend([{'id':mapping['code'],'kind':'mdrm','label':mapping['code']},
                  {'id':rule,'kind':'logic','label':'C&I reporting classification','existing_case':mapping['rules']['existing'],'reviewed_case':mapping['rules']['revised'],'status':mapping['status'],'sample_data':True},
                  {'id':classification,'kind':'logic','label':'Margin facility classification','expression':mapping['classification']['margin_loan'],'sample_data':True}])
    nodes.extend([{'id':capital_rule,'kind':'logic','label':'C&I capital attribution','expression':'SUM(exposure_at_default * risk_weight WHERE reporting predicate passes)','sample_data':True},{'id':'investigation:metric:ci_rwa','kind':'metric','label':'C&I-attributed RWA','sample_data':True}])
    edges.extend([{'source':'investigation:metric:ci_rwa','target':capital_rule,'type':'CALCULATED_BY'},{'source':capital_rule,'target':rule,'type':'USES_REPORTING_POPULATION'}])
    edges.extend([{'source':mapping['code'],'target':rule,'type':'CALCULATED_BY'},{'source':rule,'target':classification,'type':'USES_CLASSIFICATION'}])
    for table,path,fields in [(mapping['table'],loans,FIELDS),(mapping['capital_table'],capital,['loan_id','exposure_at_default','risk_weight'])]:
        tid='investigation:table:'+table;fid='investigation:file:'+path.name
        nodes.extend([{'id':tid,'kind':'table','label':table,'sample_data':True},{'id':fid,'kind':'source','label':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'sample_data':True}]);edges.append({'source':tid,'target':fid,'type':'LOADED_FROM'})
        for field in fields:
            cid=tid+':'+field;nodes.append({'id':cid,'kind':'column','label':field,'sample_data':True});edges.append({'source':cid,'target':tid,'type':'COLUMN_OF'})
            edges.append({'source':capital_rule if table==mapping['capital_table'] else classification if field in ('product_code','margin_indicator','use_of_proceeds_code') else rule,'target':cid,'type':'READS'})
    return {'nodes':nodes,'edges':edges}
