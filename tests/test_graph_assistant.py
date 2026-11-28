import json
import unittest
from unittest.mock import patch

from y9c_review.generated_lineage import attach_generated_field
from y9c_review.graph_assistant import graph_answer


class GraphAssistantTests(unittest.TestCase):
    def test_generated_field_has_scoped_table_column_and_observations(self):
        nodes, edges = {}, []
        attach_generated_field(nodes, edges, {
            'code':'BHCK3300', 'schedule':'HC', 'label':'Total assets',
        }, '2026-09')
        self.assertEqual({node['kind'] for node in nodes.values()}, {'table','logic','column','mdrm'})
        column = next(node for node in nodes.values() if node['label'] == 'value_bhck3300')
        self.assertEqual(column['lineage_origin'], 'Generated lineage')
        rows = json.loads(column['preview_json'])
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]['Reporting month'], '2026-09')
        self.assertTrue(any(edge['type']=='COLUMN_OF' and edge['source']==column['id'] for edge in edges))

    def test_model_output_cannot_choose_an_unmentioned_table(self):
        with patch('y9c_review.graph_assistant.investigation_options', return_value={'tables': [{'id':'unrelated_table','label':'unrelated_table'}], 'schedules': []}), \
             patch('y9c_review.graph_assistant.model_plan', return_value={'question':'table','value':'unrelated_table'}), \
             patch('y9c_review.graph_assistant.investigate') as execute:
            result = graph_answer('report', 'Find the upstream dependencies')
        execute.assert_not_called()
        self.assertNotIn('result', result)

    def test_mdrm_source_question_executes_only_the_scoped_investigation(self):
        rows = [{'Source table':'reporting.y9c_hc_positions','Column':'value_bhck3300','Lineage':'Generated lineage'}]
        with patch('y9c_review.graph_assistant.investigation_options', return_value={'tables': [], 'schedules': []}), \
             patch('y9c_review.graph_assistant.investigate', return_value={'rows':rows,'truncated':False}) as execute:
            result = graph_answer('report', 'Which columns does BHCK3300 read?')
        execute.assert_called_once_with('report','sources','BHCK3300','')
        self.assertEqual(result['result']['rows'], rows)
        self.assertIn('Generated lineage', result['answer'])

    def test_selected_field_title_resolves_a_follow_up(self):
        rows = [{'Target':'BHCK3300','Input':'BHCK2948'}]
        with patch('y9c_review.graph_assistant.investigation_options', return_value={'tables': [], 'schedules': []}), \
             patch('y9c_review.graph_assistant.search_nodes', return_value={
                 'matches': [{'id':'BHCK3300','title':'Total assets'}],
             }), patch('y9c_review.graph_assistant.investigate', return_value={'rows':rows,'truncated':False}) as execute:
            result = graph_answer('report', 'Show cross-references for the total assets field.', 'BHCK3300')
        execute.assert_called_once_with('report','validation','BHCK3300','')
        self.assertEqual(result['result']['rows'], rows)
