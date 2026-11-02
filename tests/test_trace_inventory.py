import unittest
from unittest.mock import patch
from y9c_review.trace_inventory import inventory

class TraceInventoryTests(unittest.TestCase):
    def test_form_codes_have_explicit_provenance_and_mapping_coverage(self):
        def doc(identifier,kind,sections):return {'document':{'id':identifier,'version':'2026-09-30','kind':kind},'sections':sections}
        section={'key':'HC::1','schedule':'HC','part':'','item':'1','page':2,'title':'Cash','explicit_codes':[],'catalog_codes':['BHCK0001']}
        report=doc('instructions','instructions',[section]);form=doc('form','form',[{**section,'explicit_codes':['BHCK0002'],'catalog_codes':[]}])
        with patch('y9c_review.regulatory_edits.checks',return_value=[]),patch('y9c_review.trace_inventory.get_document',side_effect=lambda i:{'instructions':report,'form':form}[i]),patch('y9c_review.trace_inventory.documents',return_value=[form['document']]),patch('y9c_review.trace_inventory.config',return_value={'mappings':[{'code':'BHCK0001','schedule':'HC','item':'1'}]}):
            result=inventory('instructions')
        entries={i['code']:i for i in result['items']}
        self.assertFalse(entries['BHCK0001']['explicit']);self.assertTrue(entries['BHCK0001']['mapped'])
        self.assertTrue(entries['BHCK0002']['explicit']);self.assertEqual(entries['BHCK0002']['coverage'],'evidence_only')
        self.assertEqual(entries['BHCK0002']['references'][0]['document'],'form')
    def test_different_date_form_is_not_silently_used(self):
        report={'document':{'id':'i','version':'2025-04-01','kind':'instructions'},'sections':[]}
        with patch('y9c_review.regulatory_edits.checks',return_value=[]),patch('y9c_review.trace_inventory.get_document',return_value=report),patch('y9c_review.trace_inventory.documents',return_value=[{'id':'f','version':'2026-09-30','kind':'form'}]),patch('y9c_review.trace_inventory.config',return_value={'mappings':[]}):
            self.assertEqual(inventory('i')['counts']['identifiers'],0)
