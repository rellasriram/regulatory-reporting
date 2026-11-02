import unittest
from unittest.mock import patch
from y9c_review.report_context import resolve

class ReportContextTests(unittest.TestCase):
    def fixtures(self):
        entry={'code':'BHCK9999','schedule':'HC-L','item':'2.a','label':'Commitments','dictionary_type':'generated_contract','references':[]}
        meta={'id':'doc','filename':'instructions.pdf','version':'2026','kind':'instructions'}
        sections=[{'key':str(i),'schedule':schedule,'item':item,'part':'','page':i,'end_page':i,'text':text} for i,(schedule,item,text) in enumerate([('HC-L','2.a','Child reporting requirement.'),('HC-L','2','Parent applicability condition.'),('HC-C','9.a','Different item requirement.')],1)]
        return entry,{'document':meta,'sections':sections}
    def test_code_resolves_exact_item_and_parent(self):
        entry,doc=self.fixtures()
        with patch('y9c_review.report_context.listing',return_value={'items':[entry]}),patch('y9c_review.report_context.get_document',return_value=doc):
            result=resolve('Explain BHCK9999.','doc',{})
        self.assertEqual(result['schedule'],'HC-L');self.assertEqual(result['item'],'2.a')
        self.assertEqual([s['item'] for s in result['sources']],['2.a','2'])
    def test_explicit_other_item_overrides_current_selection(self):
        entry,doc=self.fixtures()
        with patch('y9c_review.report_context.listing',return_value={'items':[entry]}),patch('y9c_review.report_context.get_document',return_value=doc):
            result=resolve('Explain Schedule HC-C item 9.a.','doc',{'code':'BHCK9999'})
        self.assertIsNone(result['code']);self.assertEqual(result['schedule'],'HC-C');self.assertEqual(result['item'],'9.a')
        self.assertEqual(result['sources'][0]['item'],'9.a')
    def test_schedule_wide_question_is_not_forced_into_current_item(self):
        entry,doc=self.fixtures()
        with patch('y9c_review.report_context.listing',return_value={'items':[entry]}),patch('y9c_review.report_context.get_document',return_value=doc):
            result=resolve('What is Schedule HC-L?','doc',{'code':'BHCK9999'})
        self.assertIsNone(result['code']);self.assertEqual(result['item'],'')

    def test_unknown_explicit_code_does_not_reuse_previous_item(self):
        entry,doc=self.fixtures()
        with patch('y9c_review.report_context.listing',return_value={'items':[entry]}),patch('y9c_review.report_context.get_document',return_value=doc):
            result=resolve('Explain BHCK0000.','doc',{'code':'BHCK9999','schedule':'HC-L','item':'2.a'})
        self.assertTrue(result['unresolved_identifier']);self.assertIsNone(result['schedule']);self.assertEqual(result['item'],'');self.assertEqual(result['sources'],[])

    def test_calculated_fact_answer_preserves_units_and_sample_scope(self):
        from y9c_review.qa import sample_fact_answer
        data={'code':'BHCK1545','type':'generated_contract','baseline':10,'candidate':65,'difference':55,'units':'USD thousands','tables':['sample.reporting_positions'],'case_expression':'CASE WHEN candidate_eligible=1 THEN amount ELSE 0 END','record_contributions':[{'record':'position-B','delta':55}],'note':'Generated eligibility is illustrative.'}
        answer=sample_fact_answer(data)
        self.assertIn('55 USD thousands',answer);self.assertIn('[D]',answer)
        self.assertIn('generated staging contract',answer);self.assertIn('not an official regulatory formula',answer)
