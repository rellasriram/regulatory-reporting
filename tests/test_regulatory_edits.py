import unittest
from y9c_review.regulatory_edits import parse_rows,canonical_item

class RegulatoryEditTests(unittest.TestCase):
    def test_target_and_referenced_codes_have_published_provenance(self):
        text='Validity (V) Edits for the FR Y-9C\nHeader\nFRY9C\n20201231\n99991231\nNo Change\nHC-R(I)\nValidity\n5210\nHC-R(I)26\nBHCA8274\nThe sum of items 19A and 25 must equal 26.\n(bhcap859 + bhcap865) eq bhca8274\n'
        rows=parse_rows(text,500,'doc','2026-09-30');self.assertEqual(len(rows),1)
        row=rows[0];self.assertEqual(row['target_code'],'BHCA8274');self.assertEqual(row['schedule'],'HC-R');self.assertEqual(row['part'],'I')
        self.assertEqual(row['referenced_codes'],['BHCAP859','BHCAP865']);self.assertEqual(row['page'],500)
        self.assertEqual(canonical_item(row,[{'schedule':'HC-R','part':'I','item':'26'}]),'26')
    def test_form_column_suffix_does_not_become_an_invented_subitem(self):
        edit={'schedule':'HC-C','part':'','raw_item':'9b(1)A'}
        self.assertEqual(canonical_item(edit,[{'schedule':'HC-C','part':'','item':'9.b.(1)'}]),'9.b.(1)')
    def test_non_edit_pages_are_not_treated_as_validation_rows(self):
        self.assertEqual(parse_rows('Ordinary instruction text FRY9C\n20260331',1,'doc','2026'),[])
