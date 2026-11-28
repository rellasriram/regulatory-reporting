import unittest
from unittest.mock import patch

import pymupdf

from y9c_review.comparison import validation_edit_rects
from y9c_review.knowledge_graph import generic_graph, query_graph


class KnowledgeGraphTests(unittest.TestCase):
    def test_ffiec_graph_preserves_documented_hierarchy(self):
        payload = {
            'document': {'report': 'ffiec-031', 'filename': 'instructions.pdf'},
            'sections': [{'page': 3, 'text': 'Schedule RC-C\nLine Item 1. Include RCON1234.'}],
        }
        data = generic_graph('doc', payload)
        self.assertEqual({node['kind'] for node in data['nodes']},
                         {'report', 'schedule', 'line_item', 'evidence', 'mdrm'})
        self.assertIn({'source':'doc:page:3:item:1', 'target':'RCON1234', 'type':'EXPLICIT_CODE'}, data['edges'])
        self.assertNotIn('READS', {edge['type'] for edge in data['edges']})

    def test_query_rejects_writes_and_procedures_before_connecting(self):
        with patch('y9c_review.knowledge_graph.validate_snapshot'), patch('y9c_review.knowledge_graph._driver') as driver:
            for query in ('CREATE (:Example)', 'CALL db.labels()', 'LOAD CSV FROM "file:///notes" AS line RETURN line'):
                with self.subTest(query=query), self.assertRaises(ValueError):
                    query_graph('doc', query)
            driver.assert_not_called()

    def test_highlighting_requires_the_target_and_number_on_the_same_row(self):
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_text((50, 50), '2135    BHCK3300     BHCK2948')
            page.insert_text((50, 95), '2145    BHCK9999     BHCK2948')
            boxes = validation_edit_rects(page, '2135', 'BHCK3300')
            self.assertEqual(len(boxes), 1)
            self.assertLess(boxes[0].y1, 90)
            self.assertEqual(validation_edit_rects(page, '2135', 'BHCK9999'), [])
