import unittest
from y9c_review.mdrm_impact import structural_impacts

class MdrmImpactTests(unittest.TestCase):
    def test_full_inventory_attribution_is_not_limited_to_study_codes(self):
        entries=[{'code':'BHCK9999','references':[{'schedule':'HC-L','part':'','item':'2.a'}],'mapped':False},{'code':'BHCK8888','references':[{'schedule':'HC-C','part':'','item':'2.a'}],'mapped':False}]
        change={'key':'HC-L::2','after':{'schedule':'HC-L','part':'','item':'2','title':'Commitments','explicit_codes':[]},'alignment':'matched_item'}
        rows=structural_impacts([change],entries)
        self.assertEqual([r['code'] for r in rows],['BHCK9999']);self.assertEqual(rows[0]['changes'][0]['basis'],'inherited_scope')
    def test_exact_item_and_scope_are_explained_separately(self):
        entries=[{'code':'BHCK9999','references':[{'schedule':'HC-L','part':'I','item':'2.a'}],'mapped':False}]
        direct={'key':'x','after':{'schedule':'HC-L','part':'I','item':'2.a','title':'Commitments','explicit_codes':[]}}
        self.assertEqual(structural_impacts([direct],entries)[0]['changes'][0]['basis'],'direct_item')
        other={**direct,'after':{**direct['after'],'part':'II'}}
        self.assertEqual(structural_impacts([other],entries),[])

    def test_broad_guidance_is_not_counted_as_line_item_impact(self):
        from unittest.mock import patch
        from y9c_review.mdrm_impact import overview
        entries=[{'code':'BHCK9999','references':[{'schedule':'HC-L','part':'','item':'2.a'}],'mapped':False}]
        change={'key':'general','after':{'schedule':'HC-L','part':'','item':'','title':'Guidance','explicit_codes':[]}}
        with patch('y9c_review.mdrm_impact.inventory',return_value={'items':entries}):result=overview([change],'doc')
        self.assertEqual(result['items'],[]);self.assertEqual(len(result['scope_candidates']),1)
