"""Integration coverage for durable uploads, history, citations, and graph evolution."""
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import pymupdf
from y9c_review import documents as store
from y9c_review.serve import create_app


def pdf(text, code='BHCKJ454'):
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((50, 55), 'Schedule HC-C')
    page.insert_text((50, 140), 'Line Item 9(a) Loans to financial institutions.')
    page.insert_textbox(pymupdf.Rect(50, 165, 280, 600), text + ' ' + code, fontsize=10)
    page.insert_text((50, 750), 'HC-C-1')
    return doc.tobytes()


class DocumentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patch = patch.object(store, 'STORE', Path(self.tmp.name) / 'documents')
        self.patch.start()
        self.client = create_app().test_client()
        self.text = 'Report all loans to financial institutions in columns A and B. Include the balances outstanding at the reporting date. '

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def upload(self, text, version):
        return self.client.post('/api/documents', data={'file': (io.BytesIO(pdf(text)), '../../instructions.pdf'), 'version': version, 'kind': 'instructions'})

    def test_upload_page_citation_duplicate_and_serving(self):
        response = self.upload(self.text, '2026-06-30')
        self.assertEqual(response.status_code, 200)
        d = response.get_json()
        self.assertEqual(d['filename'], 'instructions.pdf')
        detail = self.client.get('/api/documents/' + d['id']).get_json()
        section = next(s for s in detail['sections'] if s['item'] == '9.a')
        self.assertEqual(section['page'], 1)
        self.assertEqual(section['schedule'], 'HC-C')
        self.assertIn('BHCKJ454', section['explicit_codes'])
        response = self.client.get('/api/documents/' + d['id'] + '/pdf')
        self.assertEqual(response.mimetype, 'application/pdf')
        self.assertTrue(response.data.startswith(b'%PDF-'))
        rendered = self.client.get('/api/documents/' + d['id'] + '/pages/1.png')
        self.assertEqual(rendered.mimetype, 'image/png')
        self.assertTrue(rendered.data.startswith(b'\x89PNG'))
        self.assertEqual(self.client.get('/api/documents/' + d['id'] + '/pages/99.png').status_code, 404)
        response.close()
        self.assertTrue(store.ingest((store.STORE / (d['id'] + '.pdf')).read_bytes(), 'again.pdf', '2026-06-30')['duplicate'])
        self.assertEqual(len(self.client.get('/api/documents').get_json()), 1)

    def test_comparison_and_graph_preserve_previous_evidence(self):
        a = self.upload(self.text, '2026-06-30').get_json()
        b = self.upload(self.text + ' Exclude margin loans from this reporting item.', '2026-09-30').get_json()
        result = self.client.get(f"/api/compare?before={a['id']}&after={b['id']}").get_json()
        self.assertEqual(len(result['changes']), 1)
        self.assertEqual(result['changes'][0]['status'], 'modified')
        self.assertIn('Exclude margin', result['changes'][0]['diff'])
        graph = self.client.get(f"/api/documents/{b['id']}/graph").get_json()
        types = {e['type'] for e in graph['edges']}
        self.assertTrue({'PRECEDES','REVISED_IN','EXPLICIT_CODE'} <= types)
        self.assertIn(a['id'], {n['id'] for n in graph['nodes']})
        self.assertEqual(store.get_document(a['id'])['sections'][0]['text'].count('Exclude margin'), 0)

    def test_invalid_input_and_missing_documents(self):
        self.assertEqual(self.client.post('/api/documents', data={}).status_code, 400)
        self.assertEqual(self.upload(self.text, '2026-02-31').status_code, 400)
        bad = self.client.post('/api/documents', data={'file':(io.BytesIO(b'bad'), 'bad.pdf'), 'version':'2026-01-01'})
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.client.get('/api/documents/missing/pdf').status_code, 404)
        self.assertEqual(self.client.get('/api/compare?before=x&after=y').status_code, 400)

    def test_page_furniture_does_not_trigger_changes(self):
        raw = pdf(self.text)
        d = pymupdf.open(stream=raw, filetype='pdf')
        d[0].insert_text((400, 750), 'September 2026')
        a = store.ingest(raw, 'a.pdf', '2026-06-30')
        b = store.ingest(d.tobytes(), 'b.pdf', '2026-09-30')
        self.assertEqual(store.compare(a['id'], b['id'])['changes'], [])

    def test_form_row_identifiers_and_multiple_schedules_on_one_page(self):
        d = pymupdf.open()
        page = d.new_page(width=612, height=792)
        page.insert_text((40, 80), 'Schedule HC-F—Other Assets')
        page.insert_text((40, 160), '1. Accrued interest receivable .................................... BHCK B556')
        page.insert_text((540, 160), '1.')
        page.insert_text((40, 350), 'Schedule HC-G—Other Liabilities')
        page.insert_text((40, 420), '1. Interest payable .............................................. BHCK B557')
        page.insert_text((540, 420), '1.')
        record = store.ingest(d.tobytes(), 'form.pdf', '2026-09-30', 'form')
        sections = store.get_document(record['id'])['sections']
        self.assertEqual([(s['schedule'], s['item']) for s in sections], [('HC-F', '1'), ('HC-G', '1')])
        self.assertIn('BHCKB557', sections[1]['explicit_codes'])

    def test_full_graph_includes_all_schedules_and_cross_references(self):
        raw = pymupdf.open(stream=pdf(self.text + ' See Schedule HC, item 12.'), filetype='pdf')
        page = raw.new_page(width=612, height=792)
        page.insert_text((50, 55), 'Schedule HC')
        page.insert_text((50, 140), 'Line Item 12 Total assets.')
        page.insert_textbox(pymupdf.Rect(50, 165, 280, 600), self.text + ' BHCK2170', fontsize=10)
        page.insert_text((50, 750), 'HC-1')
        d = store.ingest(raw.tobytes(), 'all.pdf', '2026-09-30')
        graph = store.graph(d['id'])
        self.assertEqual({n['label'] for n in graph['nodes'] if n['kind'] == 'schedule'}, {'HC', 'HC-C'})
        refs = [e for e in graph['edges'] if e['type'] == 'REFERENCES']
        self.assertTrue(refs)
        by_id = {n['id']:n for n in graph['nodes']}
        self.assertEqual(by_id[refs[0]['source']]['schedule'], 'HC-C')
        self.assertEqual(by_id[refs[0]['target']]['schedule'], 'HC')
        scoped = store.graph(d['id'], 'HC')
        self.assertEqual({n['label'] for n in scoped['nodes'] if n['kind'] == 'schedule'}, {'HC'})

    def test_graph_retains_entire_version_chain(self):
        versions = [store.ingest(pdf(self.text + str(i)), str(i)+'.pdf', date) for i,date in enumerate(['2026-03-31','2026-06-30','2026-09-30'])]
        g = store.graph(versions[-1]['id'])
        self.assertEqual({n['id'] for n in g['nodes'] if n['kind']=='version'}, {d['id'] for d in versions})
        self.assertEqual(len([e for e in g['edges'] if e['type']=='PRECEDES']), 2)
        self.assertEqual(len([e for e in g['edges'] if e['type']=='REVISED_IN']), 2)

    def test_public_graph_and_trace_work_without_neo4j(self):
        with patch('y9c_review.serve.fetch_all', return_value={'ok':False}):
            graph = self.client.get('/api/graph/all').get_json()
        self.assertTrue(graph['ok'])
        self.assertEqual(graph['source'], 'local public catalog')
        self.assertTrue(any(e['type']=='SUMS_TO' for e in graph['edges']))
        with patch('y9c_review.serve.trace_line', return_value={'ok':False}):
            trace = self.client.get('/api/trace?line=HC-C:9.a').get_json()
        self.assertTrue(trace['ok'])
        self.assertTrue(trace['steps'])
        self.assertTrue(trace['tasks'])

    def test_cross_document_types_cannot_be_compared(self):
        a = store.ingest(pdf(self.text), 'a.pdf', '2026-06-30')
        b = store.ingest(pdf(self.text + ' Additional text.'), 'b.pdf', '2026-09-30', 'form')
        with self.assertRaises(ValueError): store.compare(a['id'], b['id'])

if __name__ == '__main__': unittest.main()
