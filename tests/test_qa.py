import unittest
from unittest.mock import patch
from y9c_review import qa

class AssistantTests(unittest.TestCase):
    def test_item_without_schedule_requests_clarification(self):
        r=qa.answer('Does Memorandum item 10 apply to everyone?')
        self.assertEqual(r['mode'],'Clarification needed')
        self.assertFalse(r['supported'])
    @patch.object(qa,'status',return_value={'available':True,'models':['test'],'default_model':'test'})
    @patch.object(qa,'retrieve',return_value=([{'id':1,'filename':'test.pdf','version':'2026','schedule':'HC-C','item':'9.a','page':1,'end_page':1,'text':'source'}],[]))
    @patch.object(qa,'ollama',return_value={'message':{'content':'{"answer":"Claim [99]", "citations":[99],"supported":true}'}})
    def test_unknown_citations_rejected(self,*mocks):
        r=qa.answer('Explain Schedule HC-C')
        self.assertFalse(r['supported']);self.assertEqual(r['mode'],'evidence only')
    @patch.object(qa,'status',return_value={'available':False,'error':'Offline'})
    def test_offline_model_is_explicit(self,*mocks):
        with self.assertRaisesRegex(ValueError,'Offline'):qa.answer('Explain Schedule HC-C')

    @patch.object(qa,'documents',return_value=[])
    @patch.object(qa,'retrieve',return_value=([{'id':1,'schedule':'HC-C','item':'M.10','text':'Applies to holding companies with $10 billion or more in assets.'}],[]))
    @patch.object(qa,'ollama')
    def test_fast_mode_skips_generator_and_caches(self,generator,retrieval,library):
        qa._ANSWERS.clear()
        a=qa.answer('Explain Schedule HC-C Memorandum item 10',mode='fast')
        b=qa.answer('Explain Schedule HC-C Memorandum item 10',mode='fast')
        generator.assert_not_called();self.assertEqual(retrieval.call_count,1)
        self.assertTrue(b['cached']);self.assertIn('10 billion',a['answer'])

    def test_memorandum_identity_and_parent_evidence(self):
        import numpy as np
        from unittest.mock import MagicMock
        model=MagicMock();model.encode.return_value=np.array([[1.,0.]])
        common={'document':'doc','filename':'test.pdf','version':'2026','kind':'instructions','schedule':'HC-C','part':'','page':1,'end_page':1,'codes':[]}
        chunks=[{**common,'key':'memo','item':'M.10.a','text':'As defined for Schedule HC-C, item 9(a).'}, {**common,'key':'leases','item':'10.a','text':'Consumer leases.'}, {**common,'key':'parent','item':'9.a','text':'For holding companies with $10 billion or more in total assets.'}]
        with patch.object(qa,'documents',return_value=[{'id':'doc','kind':'instructions'}]),patch.object(qa,'corpus',return_value=(chunks,np.array([[.3,0],[.8,0],[.1,0]]))),patch.object(qa,'encoder',return_value=model):
            result,_=qa.retrieve('In Schedule HC-C, do Memorandum items 10.a apply to every company?')
        self.assertEqual(result[0]['item'],'M.10.a');self.assertEqual(result[1]['item'],'9.a')

    @patch.object(qa, 'documents', return_value=[{'id': 'doc', 'kind': 'instructions'}])
    @patch.object(qa, 'ollama')
    def test_sample_question_uses_executed_values_without_generation(self, generator, library):
        resolved = {'code': 'BHCKJ454', 'sources': [], 'dictionary': {
            'code': 'BHCKJ454', 'type': 'configured_sample', 'baseline': 100, 'candidate': 625,
            'difference': 525, 'units': 'USD thousands', 'tables': [], 'case_expression': 'CASE',
            'record_contributions': [], 'note': 'Synthetic records only.',
        }}
        with patch('y9c_review.report_context.resolve', return_value=resolved) as resolve:
            result = qa.answer('What is the sample calculation for BHCKJ454?')
        resolve.assert_called_once_with('What is the sample calculation for BHCKJ454?', 'doc', None)
        generator.assert_not_called()
        self.assertIn('525 USD thousands', result['answer'])
        self.assertIn('[D]', result['answer'])

    @patch.object(qa, 'documents', return_value=[{'id': 'doc', 'kind': 'instructions'}])
    @patch.object(qa, 'retrieve')
    def test_unknown_identifier_does_not_retrieve_unrelated_evidence(self, retrieve, library):
        with patch('y9c_review.report_context.resolve', return_value={
            'code': 'BHZZZZZZ', 'unresolved_identifier': True,
        }):
            result = qa.answer('What does BHZZZZZZ mean?')
        retrieve.assert_not_called()
        self.assertFalse(result['supported'])
        self.assertEqual(result['sources'], [])

    @patch('y9c_review.comparison.section_comparison')
    def test_selected_comparison_cites_exact_added_words(self, pair):
        metadata = {'id': 'doc', 'filename': 'instructions.pdf', 'version': '2026-09-30'}
        section = {'schedule': 'HC-C', 'item': '4', 'page': 118, 'end_page': 118}
        pair.return_value = {
            'before_document': metadata, 'after_document': metadata, 'before': section, 'after': section,
            'diff': {'before': [], 'after': [{'text': 'including margin loans', 'changed': True}]},
            'highlight_pages': {'before': [], 'after': [{'page': 119, 'words': 3}]},
        }
        context = {'schedule': 'HC-C', 'item': '4', 'change_key': 'HC-C::4', 'baseline': 'previous'}
        result = qa.screen_comparison('What changed in Schedule HC-C, item 4?', 'doc', context)
        self.assertIn('including margin loans', result['answer'])
        self.assertEqual(result['sources'][0]['page'], 119)
        self.assertIsNone(qa.screen_comparison('What changed in Schedule HC-C, item 5?', 'doc', context))
