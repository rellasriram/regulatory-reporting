"""The implementation engine must execute user data/rules, not fixed example totals."""
import json
import csv
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from y9c_review import implementation as impl
from y9c_review.serve import create_app

class ImplementationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        shutil.copytree(impl.WORKSPACE/'sources',self.root/'sources')
        shutil.copy2(impl.WORKSPACE/'config.json',self.root/'config.json')
        self.patch=patch.object(impl,'WORKSPACE',self.root);self.patch.start()
    def tearDown(self):self.patch.stop();self.temp.cleanup()
    def test_sources_execute_and_graph_has_no_dangling_edges(self):
        r=impl.run();self.assertEqual([x['proposed'] for x in r['results']],[625,325,125])
        self.assertTrue(all(c['pass'] for c in r['checks']))
        ids={n['id'] for n in r['graph']['nodes']}
        self.assertTrue(all(e['source'] in ids and e['target'] in ids for e in r['graph']['edges']))
        self.assertIsNone(r['model']);self.assertIn('parameters',r['results'][0]['queries']['proposed'])
    def test_source_edit_changes_values_and_persists(self):
        c=impl.config();rows=impl.sources(c)[1]['rows'];rows[0]['amount_usd_thousands']=75
        stream=io.StringIO();writer=csv.DictWriter(stream,fieldnames=[x['name'] for x in c['columns']]);writer.writeheader();writer.writerows(rows);manual=stream.getvalue()
        saved=impl.upload('adjustments',manual.encode(),'edited.csv')
        self.assertEqual(saved['revision'],c['revision']+1)
        self.assertEqual(impl.run()['results'][0]['proposed'],675)
        with self.assertRaisesRegex(ValueError,'unique across'):
            impl.upload('adjustments',manual.replace('ADJ001','LN001').encode(),'duplicate.csv')
        self.assertEqual(impl.run()['results'][0]['proposed'],675)
    def test_new_mapping_and_rules_need_no_code_changes(self):
        c=impl.config();c['mappings'].append({**c['mappings'][0],'code':'TESTSERIES','filters':{next(iter(c['mappings'][1]['filters'])):'GB'}})
        impl.save(c,c['revision']);r=impl.run()
        self.assertEqual(r['results'][-1]['proposed'],300)
        c=impl.config();c['rules']['proposed']['categories']=[];impl.save(c,c['revision'])
        self.assertTrue(all(x['proposed']==0 for x in impl.run()['results']))
    def test_parameter_values_cannot_execute_sql(self):
        c=impl.config();c['rules']['proposed']['categories']=["other_ndfi'); DROP TABLE positions;--"]
        impl.save(c,c['revision']);self.assertEqual(impl.run()['results'][0]['proposed'],0)
    def test_source_paths_and_stale_config_rejected(self):
        c=impl.config();c['sources'][0]['path']='../outside.csv'
        with self.assertRaises(ValueError):impl.save(c,c['revision'])
        with self.assertRaisesRegex(ValueError,'Workspace changed'):impl.save(impl.config(),-1)
    def test_model_proposal_is_validated_executed_and_recorded(self):
        passage={'id':1,'schedule':'HC-C','item':'9.a','document':'doc','version':'2026','side':'selected','key':'HC-C::9.a','title':'NDFI loans','page':1,'end_page':1,'text':'Report the appropriate NDFI loans.'}
        proposal={'summary':'A candidate category rule','rationale':'User requested narrower coverage.','categories':['other_ndfi'],'sources':['loans','adjustments'],'citations':[1],'limitations':'Scenario only.'}
        with patch('y9c_review.qa.status',return_value={'available':True,'models':['local-model'],'default_model':'local-model'}),patch('y9c_review.qa.ollama',return_value={'message':{'content':json.dumps(proposal)}}) as model,patch.object(impl,'evidence',return_value=[passage]):
            r=impl.run({'use_model':True,'persist':True,'question':'Limit to other NDFI','code':'BHCKJ454'})
        self.assertEqual(model.call_count,1);self.assertEqual(r['results'][0]['proposed'],125)
        self.assertEqual(r['model']['model'],'local-model');self.assertTrue((self.root/'runs'/(r['run_id']+'.json')).exists())
        self.assertNotEqual(r['config']['rules']['proposed'],r['configured_config']['rules']['proposed'])
        proposal['categories']=['invented-category']
        with patch('y9c_review.qa.status',return_value={'available':True,'models':['local-model'],'default_model':'local-model'}),patch('y9c_review.qa.ollama',return_value={'message':{'content':json.dumps(proposal)}}),patch.object(impl,'evidence',return_value=[passage]):
            with self.assertRaisesRegex(ValueError,'unknown source or category'):impl.run({'use_model':True,'code':'BHCKJ454'})
    def test_unmapped_identifier_cannot_borrow_another_rule(self):
        with self.assertRaisesRegex(ValueError,'No implementation mapping'):
            impl.run({'use_model':True,'code':'BHCK9999'})

    def test_old_page_redirects_to_one_workspace(self):
        client=create_app().test_client();response=client.get('/impact');self.assertEqual(response.status_code,302);self.assertEqual(response.location,'/')
        r=client.get('/api/implementation');self.assertEqual(r.status_code,200)
        self.assertEqual(client.get('/api/impact').status_code,404)
