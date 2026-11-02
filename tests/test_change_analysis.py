import unittest
from unittest.mock import patch,MagicMock
import numpy as np
import torch
from y9c_review.change_analysis import analyze
from y9c_review.train import Head
from y9c_review.serve import create_app

class ChangeAnalysisTests(unittest.TestCase):
    def test_live_head_scores_inputs_instead_of_stored_notice_scores(self):
        model=MagicMock();model.encode.return_value=np.array([[1.,0.]],dtype=np.float32)
        head=Head(2)
        with torch.no_grad():head.lin.weight.zero_();head.lin.bias.zero_();head.lin.weight[0,4:]=-1
        lines=[{'id':x,'schedule':'HC-C','line_number':str(i),'caption':x,'series':[],'doc_text_stripped':x,'query_text':x} for i,x in enumerate(['matching','other'],1)]
        b={'model':model,'head':head,'lines':lines,'docs':np.array([[1.,0.],[0.,1.]],dtype=np.float32)}
        with patch('y9c_review.change_analysis.bundle',return_value=b),patch('y9c_review.implementation.current',return_value={'results':[],'run_id':'run','sample_data':True}):
            a=analyze({'mode':'notice','text':'This is changed reporting guidance.'})
            model.encode.return_value=np.array([[0.,1.]],dtype=np.float32)
            z=analyze({'mode':'notice','text':'This is different reporting guidance.'})
        self.assertEqual(a['items'][0]['id'],'matching');self.assertEqual(z['items'][0]['id'],'other')
        self.assertEqual(a['candidate_count'],2);self.assertIn('classification head',a['model'])
    def test_version_diff_preview_is_not_used_as_word_runs(self):
        section={'key':'HC-C::9.a','schedule':'HC-C','item':'9.a','page':1,'text':'Include loans to nondepository financial institutions.'}
        changed={**section,'text':'Include loans to nondepository financial institutions and consumer credit firms.'}
        comparison={'changes':[{'wording_changed':True,'before':section,'after':changed,'diff':'--- baseline\n+++ selected','alignment':'matched_item'}]}
        model=MagicMock();model.encode.side_effect=lambda texts,**kwargs:np.ones((len(texts),2),dtype=np.float32)
        head=Head(2)
        lines=[{'id':'item','schedule':'HC-C','line_number':'9.a','caption':'Loans','series':[],'doc_text_stripped':'loans','query_text':'loans'}]
        b={'model':model,'head':head,'lines':lines,'docs':np.ones((1,2),dtype=np.float32)}
        with patch('y9c_review.mdrm_impact.overview',return_value={'items':[],'dictionary_count':0}),patch('y9c_review.documents.compare',return_value=comparison),patch('y9c_review.documents.get_document',return_value={'document':{'version':'2026'},'sections':[changed]}),patch('y9c_review.change_analysis.bundle',return_value=b),patch('y9c_review.implementation.current',return_value={'results':[],'run_id':'test','sample_data':True}):
            result=analyze({'mode':'versions','before':'old','after':'new'})
        self.assertEqual(result['candidate_count'],1)
        self.assertGreater(result['scored_chunks'],0)
        self.assertIn('consumer credit',result['items'][0]['passage']['text'])

    def test_identical_versions_are_rejected(self):
        with self.assertRaises(ValueError):analyze({'mode':'versions','before':'same','after':'same'})
    def test_no_differences_does_not_invent_ranked_findings(self):
        with patch('y9c_review.documents.compare',return_value={'changes':[]}),patch('y9c_review.documents.get_document',return_value={'document':{'version':'2026'}}),patch('y9c_review.change_analysis.bundle') as model:
            r=analyze({'mode':'versions','before':'old','after':'new'})
        self.assertEqual(r['items'],[]);model.assert_not_called()
    def test_home_has_separate_implementation_workspace(self):
        client=create_app().test_client();r=client.get('/');html=r.get_data(as_text=True);r.close()
        self.assertIn('Run analysis',html);self.assertIn('data-page="impact"',html);self.assertIn('id="knowledge-network"',html);self.assertIn('id="impact-brief"',html)
        self.assertNotIn('id="review-metrics"',html);self.assertNotIn('Original pages with word highlights',html);self.assertNotIn('Implementation configuration JSON',html);self.assertNotIn('Save this proposal',html)
