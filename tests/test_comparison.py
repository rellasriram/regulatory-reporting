import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import pymupdf
from y9c_review import documents
from y9c_review.comparison import word_diff,section_comparison
from y9c_review.serve import create_app
from test_documents import pdf

class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.store=patch.object(documents,'STORE',Path(self.temp.name)); self.store.start()
        # comparison uses the same store dynamically in production; isolate it here too.
        self.other=patch('y9c_review.comparison.STORE',Path(self.temp.name));self.other.start()
        self.client=create_app().test_client()
    def tearDown(self):
        self.store.stop();self.other.stop();self.temp.cleanup()
    def pair(self):
        text='Report all loans to financial institutions in columns A and B. Include balances at the reporting date. '
        a=documents.ingest(pdf(text+'The threshold is ten billion dollars.'),'old.pdf','2025-04-01')
        b=documents.ingest(pdf(text+'The threshold is twenty billion dollars.'),'new.pdf','2026-09-30')
        return a,b
    def test_word_diff_excludes_line_wrapping(self):
        d=word_diff('Report financial insti-\ntutions and loans.','Report financial institutions and loans.')
        self.assertFalse(d['wording_changed'])
    def test_change_summary_and_exact_page_highlights(self):
        a,b=self.pair();d=section_comparison(a['id'],b['id'],'HC-C::9.a')
        self.assertEqual(d['diff']['added_words'],1);self.assertEqual(d['diff']['removed_words'],1)
        self.assertEqual(d['highlight_pages']['before'][0]['page'],1)
        self.assertEqual(d['highlight_pages']['after'][0]['page'],1)
        response=self.client.get(f"/api/compare/section?before={a['id']}&after={b['id']}&key=HC-C::9.a")
        self.assertEqual(response.status_code,200)
        response=self.client.get(f"/api/documents/{b['id']}/pages/1.png?before={a['id']}&after={b['id']}&key=HC-C::9.a&side=after")
        self.assertEqual(response.status_code,200);self.assertEqual(response.mimetype,'image/png')
        wrong=self.client.get(f"/api/documents/{a['id']}/pages/1.png?before={a['id']}&after={b['id']}&key=HC-C::9.a&side=after")
        self.assertEqual(wrong.status_code,404)
    def test_added_section_has_no_baseline_highlights(self):
        a,b=self.pair()
        with self.assertRaises(ValueError):section_comparison(a['id'],b['id'],'missing')

class ComparisonAlignmentTests(unittest.TestCase):
    def test_guidance_identity_survives_pagination(self):
        from y9c_review.comparison import comparable_sections
        base={'schedule':'HC-C','part':'','item':'','explicit_codes':[],'catalog_codes':[],'title':'General','page':1,'end_page':1}
        a=comparable_sections([{**base,'key':'HC-C::general','text':'Report the balance. Include loans.'}])
        b=comparable_sections([{**base,'key':'HC-C::general','text':'Report the balance.'},{**base,'page':2,'end_page':2,'key':'HC-C::general:2','text':'Include loans.'}])
        self.assertEqual(a[0]['key'],b[0]['key']);self.assertEqual(a[0]['fingerprint'],b[0]['fingerprint'])
    def test_word_reordering_not_silently_discarded(self):
        from y9c_review.comparison import alignment
        a='Include loans. Exclude leases.';b='Exclude loans. Include leases.';d=word_diff(a,b)
        self.assertTrue(d['wording_changed']);self.assertTrue(d['possible_reorder'])
        self.assertEqual(alignment({'text':a,'item':'1'},{'text':b,'item':'1'},d)[0],'check_alignment')

    def test_long_comparison_preserves_edit_offsets(self):
        prefix = ' '.join(['opening'] * 5000)
        suffix = ' '.join(['closing'] * 5000)
        result = word_diff(f'{prefix} old {suffix}', f'{prefix} new {suffix}')
        self.assertEqual(result['changed_a'], [5000])
        self.assertEqual(result['changed_b'], [5000])
        self.assertEqual(result['added_words'], 1)
        self.assertEqual(result['removed_words'], 1)

    def test_instruction_comparison_excludes_the_published_validation_appendix(self):
        from y9c_review.comparison import review_sections
        section = {
            'key': 'HC::general', 'schedule': 'HC', 'part': '', 'item': '',
            'page': 4, 'end_page': 4, 'text': 'Report assets.',
            'explicit_codes': [], 'catalog_codes': [],
        }
        appendix = {**section, 'key': 'HC::general:2', 'page': 12, 'end_page': 12,
                    'text': 'Validity edit table; this is not instruction wording.'}
        payload = {'document': {'kind': 'instructions', 'id': 'doc'}, 'sections': [section, appendix]}
        with patch('y9c_review.regulatory_edits.checks', return_value=[{'page': 12}]):
            result = review_sections(payload)
        self.assertEqual([row['text'] for row in result], ['Report assets.'])
