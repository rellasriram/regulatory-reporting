import unittest
from unittest.mock import patch

import numpy as np

from y9c_review.semantic_change import classify_changes, evidence_pair


class SemanticChangeTests(unittest.TestCase):
    def test_insertion_keeps_context_on_both_sides(self):
        pair = evidence_pair(
            'Exclude loans used to purchase securities. Report them on line 9.',
            'Exclude loans used to purchase securities, including margin loans. Report them on line 9.',
        )
        self.assertIn('including margin loans', pair['added'])
        self.assertIn('purchase', pair['before'])
        self.assertIn('purchase', pair['after'])

    def test_unmatched_passage_does_not_call_model(self):
        with patch('y9c_review.document_model.encoder') as load:
            result = classify_changes([{'key':'test','alignment':'check_alignment'}])
        self.assertEqual(result['test']['category'], 'review')
        load.assert_not_called()

    def test_close_scores_require_review(self):
        change = {
            'key':'test','alignment':'matched_item',
            'before':{'text':'Report fixed rate loans.'},
            'after':{'text':'Report fixed rate loans and adjustable rate loans.'},
        }
        with patch('y9c_review.semantic_change._head', return_value=(np.zeros(2), np.zeros((2,3)), np.array([.5,.49,.01]))),              patch('y9c_review.semantic_change._features', return_value=np.ones((1,2))):
            result = classify_changes([change], model=object())['test']
        self.assertEqual(result['category'], 'review')
        self.assertIn('adjustable rate loans', result['evidence']['after'])
