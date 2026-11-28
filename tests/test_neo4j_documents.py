import unittest
from unittest.mock import MagicMock,patch
from neo4j.exceptions import ServiceUnavailable

from y9c_review.neo4j_documents import FIELD_CHECKS, field_checks, sync, validation_paths

class MirrorTests(unittest.TestCase):
    def test_section_key_cannot_overwrite_node_identity(self):
        driver=MagicMock(); session=driver.session.return_value.__enter__.return_value
        payload={'nodes':[{'id':'doc:HC-C::9.a','key':'HC-C::9.a','kind':'evidence'}],'edges':[]}
        with patch('y9c_review.neo4j_documents._driver',return_value=('local',driver)),patch('y9c_review.neo4j_documents.graph',return_value=payload),patch('y9c_review.neo4j_documents.get_document',return_value={'document':{'filename':'test','version':'2026'}}):
            sync('snapshot')
        node_call=next(c for c in session.run.call_args_list if 'rows' in c.kwargs)
        row=node_call.kwargs['rows'][0]
        self.assertEqual(row['key'],'doc:HC-C::9.a')
        self.assertNotIn('key',row['properties'])
        self.assertIn('atlas_id:row.key',node_call.args[0])

    def test_field_checks_reads_only_the_selected_snapshot(self):
        driver = MagicMock()
        session = driver.session.return_value.__enter__.return_value
        snapshot, records = MagicMock(), MagicMock()
        snapshot.single.return_value = {'run_id': 'run'}
        records.data.return_value = [{'target': 'BHCK3300', 'input': 'BHCK2948',
                                      'check': 'Edit 1', 'document': 'snapshot', 'page': 10}]
        session.run.side_effect = [snapshot, records]
        with patch('y9c_review.neo4j_documents._driver', return_value=('local', driver)), \
             patch('y9c_review.neo4j_documents.get_document', return_value={'document': {}}):
            result = field_checks('snapshot', 'BHCK2948')
        self.assertEqual(result, {'synced': True, 'run_id': 'run', 'paths': records.data.return_value})
        self.assertEqual(session.run.call_args.args, (FIELD_CHECKS,))
        self.assertEqual(session.run.call_args.kwargs, {'snapshot':'snapshot','code':'BHCK2948'})
        driver.close.assert_called_once()

    def test_offline_neo4j_returns_local_paths_without_browser_link(self):
        edit = {'target_code': 'BHCK3300', 'referenced_codes': ['BHCK2948'],
                'type': 'Validity', 'edit_number': '1', 'page': 10}
        with patch('y9c_review.neo4j_documents.field_checks', side_effect=ServiceUnavailable), \
             patch('y9c_review.regulatory_edits.checks', return_value=[edit]):
            result = validation_paths('snapshot', 'BHCK2948')
        self.assertFalse(result['connected'])
        self.assertIsNone(result['browser_url'])
        self.assertEqual(result['source'], 'local')
        self.assertEqual(result['paths'][0]['target'], 'BHCK3300')
        self.assertEqual(result['paths'][0]['page'], 10)
