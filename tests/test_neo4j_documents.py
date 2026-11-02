import unittest
from unittest.mock import MagicMock,patch
from y9c_review.neo4j_documents import sync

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
