import unittest
import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import patch
from y9c_review import reporting_dictionary as dictionary
from y9c_review import implementation as impl

class ReportingDictionaryTests(unittest.TestCase):
    def test_case_sql_reconciles_to_actual_source_calculations(self):
        c=impl.config();loaded=impl.sources(c);expected=impl.execute(c,loaded)
        db=sqlite3.connect(':memory:')
        for source in loaded:
            table=impl.identifier(source['table'].replace('.','__'))
            db.execute('CREATE TABLE '+table+' ('+', '.join(impl.identifier(x['name'])+' '+('TEXT' if x['type']=='text' else 'REAL') for x in c['columns'])+')')
            for row in source['rows']:db.execute('INSERT INTO '+table+' VALUES ('+','.join('?' for _ in c['columns'])+')',[row[x['name']] for x in c['columns']])
        for m,r in zip(c['mappings'],expected):
            for side in ('baseline','proposed'):
                query=dictionary.case_query(c,m,c['rules'][side])
                self.assertIn('CASE',query['sql'])
                self.assertEqual(db.execute(query['sql']).fetchone()[0],r[side])
        db.close()
    def test_empty_scope_case_returns_zero(self):
        c=impl.config();rule={**c['rules']['baseline'],'categories':[],'sources':[]}
        self.assertIn('1 = 0',dictionary.case_query(c,c['mappings'][0],rule)['expression'])
    def test_unknown_mdrm_does_not_receive_official_formula(self):
        with patch.object(dictionary,'listing',return_value={'items':[]}):
            with self.assertRaisesRegex(ValueError,'MDRM not found'):dictionary.detail('doc','old','UNKNOWN')

    def test_generated_contract_executes_only_the_selected_mdrm(self):
        entries=[{'code':'BHCK1234','mapped':False,'dictionary_type':'generated_contract','references':[]},{'code':'BHCK5678','mapped':False,'dictionary_type':'generated_contract','references':[]}]
        with tempfile.TemporaryDirectory() as temp,patch.object(impl,'WORKSPACE',Path(temp)):
            data={'items':entries}
            first=dictionary.generated_detail(data,entries[0]);second=dictionary.generated_detail(data,entries[1])
            for detail in (first,second):
                self.assertEqual(len(detail['result']['records']),3)
                self.assertEqual(detail['result']['delta'],sum(r['delta'] for r in detail['result']['records']))
                self.assertTrue(all(r['mdrm_code']==detail['entry']['code'] for r in detail['result']['records']))
                self.assertIn(detail['entry']['code'],detail['rules']['proposed']['sql'])
                self.assertIn('candidate_eligible',detail['rules']['proposed']['sql'])
                self.assertTrue(detail['sample_data']);self.assertTrue(detail['needs_review'])
            self.assertEqual(len(list((Path(temp)/'dictionary').glob('*.csv'))),1)

    def test_form_mnemonics_follow_column_prefix_changes(self):
        import pymupdf
        from y9c_review.documents import form_column_codes
        pdf=pymupdf.open();page=pdf.new_page()
        for x,y,text in [(330,100,'BHCK'),(430,100,'BHDM'),(330,140,'J454'),(430,140,'J454'),(430,200,'BHCK'),(430,240,'K163'),(100,240,'FDIC')]:page.insert_text((x,y),text)
        codes=[code for y,code in form_column_codes(page)]
        self.assertIn('BHCKJ454',codes);self.assertIn('BHDMJ454',codes)
        self.assertIn('BHCKK163',codes);self.assertNotIn('BHDMK163',codes)
        self.assertFalse(any(c.endswith('FDIC') for c in codes));pdf.close()

    def test_impact_brief_preserves_negative_drivers_and_reconciliation_failure(self):
        body={'result':{'baseline':100,'proposed':80,'delta':-20,'records':[{'record_id':'removed','baseline':30,'proposed':0,'delta':-30},{'record_id':'added','baseline':0,'proposed':10,'delta':10}]},'entry':{'validation_checks':[],'referenced_by_checks':[{'target_code':'BHCK9999'},{'target_code':'BHCK9999'}]},'units':'USD thousands','run_id':'test','changes':[],'dependencies':[],'sources':[]}
        brief=dictionary.impact_brief(body)
        self.assertTrue(brief['reconciliation']['pass'])
        self.assertEqual(brief['business']['drivers'][0]['difference'],-30)
        self.assertEqual(brief['published_checks']['downstream_mdrms'],['BHCK9999'])
        self.assertEqual(brief['developer']['regression_cases'][1]['expected_candidate'],10)
        body['result']['delta']=0
        self.assertFalse(dictionary.impact_brief(body)['reconciliation']['pass'])

    def test_item4_contract_does_not_turn_validation_inequality_into_equality(self):
        codes=['BHDM1766','BHCK1763','BHCK1764']
        entries=[{'code':code,'mapped':False,'dictionary_type':'generated_contract','references':[]} for code in codes]
        with tempfile.TemporaryDirectory() as temp,patch.object(impl,'WORKSPACE',Path(temp)):
            result=dictionary.generated_detail({'items':entries},entries[0])
            self.assertNotIn('rollup',result)
            self.assertNotIn('BHCK1763',result['rules']['proposed']['sql'])
            self.assertNotIn('BHCK1764',result['rules']['proposed']['sql'])
            self.assertEqual(len(result['result']['records']),3)
            self.assertTrue(all(row['mdrm_code']=='BHDM1766' for row in result['result']['records']))
            self.assertEqual(result['result']['proposed'],sum(row['proposed'] for row in result['result']['records']))

    def test_record_predicate_explanations_reconcile_with_executed_inclusion(self):
        config=impl.config();loaded=impl.sources(config)
        for mapping,result in zip(config['mappings'],impl.execute(config,loaded)):
            for record in result['records']:
                predicates=dictionary.record_predicates(record,config,mapping)
                for side,flag in [('baseline','baseline_included'),('proposed','proposed_included')]:
                    self.assertEqual(all(test['pass'] for test in predicates[side]),record[flag],(mapping['code'],record['record_id'],side))

    def test_reference_highlights_require_actual_pdf_matches(self):
        import pymupdf
        from y9c_review import documents
        with tempfile.TemporaryDirectory() as temp,patch.object(documents,'STORE',Path(temp)):
            pdf=pymupdf.open();page=pdf.new_page();page.insert_text((50,50),'BHCK1764');pdf.new_page();pdf.save(Path(temp)/'evidence.pdf');pdf.close()
            entry={'code':'BHCK1764','item':'','references':[{'document':'evidence','page':page,'kind':'instructions','method':'explicit_pdf','item':''} for page in (1,2)]}
            dictionary.verify_reference_highlights(entry)
            self.assertEqual(entry['references'][0]['highlight_count'],1)
            self.assertEqual(entry['references'][1]['highlight_count'],0)
            self.assertEqual(entry['references'][0]['highlight_spec'],{'mark':'BHCK1764'})
