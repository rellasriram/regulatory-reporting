from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import pymupdf

from y9c_review.serve import create_app


class ReportWorkspaceTests(unittest.TestCase):
    def test_added_report_indexes_and_compares_only_its_own_versions(self):
        with TemporaryDirectory() as directory, patch('y9c_review.documents.STORE', Path(directory)):
            client = create_app().test_client()
            library = '/api/report-workspaces'
            ffiec031 = library + '/ffiec-031'
            ffiec041 = library + '/ffiec-041'

            def upload(workspace, month, wording):
                with pymupdf.open() as pdf:
                    pdf.new_page().insert_text((50, 50), 'Instructions for Preparation of\nFFIEC 031 and FFIEC 041')
                    pdf.new_page().insert_text((50, 50), wording)
                    return client.post(workspace + '/instructions', data={
                        'reporting_month': month,
                        'file': (BytesIO(pdf.tobytes()), 'instructions.pdf'),
                    })

            with client.get('/') as home:
                self.assertIn('Reporting workspaces', home.get_data(as_text=True))
            self.assertEqual(upload(ffiec031, '2026-06', 'Include all deposits.').status_code, 400)
            self.assertEqual(client.post(ffiec031).status_code, 200)
            self.assertEqual(client.post(ffiec041).status_code, 200)
            before = upload(ffiec031, '2026-06', 'Include all deposits.').get_json()
            after = upload(ffiec031, '2026-09', 'Include insured deposits.').get_json()
            other = upload(ffiec041, '2026-09', 'Include insured deposits.').get_json()
            self.assertEqual(client.get('/api/documents').get_json(), [])
            reports = {work['id']: work for work in client.get(library).get_json()['workspaces']}
            self.assertEqual([doc['id'] for doc in reports['ffiec-031']['versions']], [after['id'], before['id']])
            self.assertEqual(client.get(ffiec031 + '/compare', query_string={
                'before': before['id'], 'after': other['id'],
            }).status_code, 400)
            response = client.get(ffiec031 + '/compare', query_string={'before': before['id'], 'after': after['id']})
            self.assertEqual(response.status_code, 200)
            result = response.get_json()
            self.assertEqual(len(result['changes']), 1)
            self.assertEqual(result['changes'][0]['key'], '2 → 2')
            self.assertEqual(result['changes'][0]['added_excerpt'], 'insured')
            export = client.post('/api/export/page-comparison.xlsx', json=result)
            self.assertEqual(export.status_code, 200)
            with ZipFile(BytesIO(export.data)) as workbook:
                self.assertIn(b'Changed Pages', workbook.read('xl/workbook.xml'))
