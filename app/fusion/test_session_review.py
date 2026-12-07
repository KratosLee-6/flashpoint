import json
from pathlib import Path
import tempfile
import unittest

from .reviews import ARMS
from .evaluations.session_experiment import save_json  # 实验侧 IO 帮手（测试属于实验面）
from .evaluations.session_review import prepare, summarize


class SessionReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.tasks = self.root / 'tasks.json'
        save_json(self.tasks, {'scoring': {}, 'tasks': [
            {'id': f'A{index:02d}', 'input': 'Synthetic task', 'required_observations': ['Observed'],
             'failure_conditions': ['Prohibited claim']} for index in range(1, 7)]})
        rows = [{'id': f'T{index:02d}', 'arm': arm, 'task': f'A{task:02d}',
                 'input_integrity': True, 'response': 'Valid evidence quote'}
                for index, (arm, task) in enumerate(((arm, task) for arm in ARMS for task in range(1, 7)), 1)]
        save_json(self.root / 'raw-results.json', {'run_count': 42, 'runs': rows, 'limitations': ['Synthetic tests only']})
        self.by_id = {row['id']: row for row in rows}

    def reviews(self, improve=False):
        prepare(self.root, self.tasks)
        mapping = json.loads((self.root / 'review' / 'mapping-private.json').read_text(encoding='utf-8'))
        for task, labels in mapping.items():
            judgments = []
            for label, identity in labels.items():
                arm = self.by_id[identity]['arm']
                scores = [2] * 5 if task in {'A01', 'A02', 'A04'} else []
                if improve and scores and arm != 'fusion':
                    scores[2] = 1
                    if arm == 'fusion_without_A':
                        scores[0] = 1
                judgments.append({'label': label, 'scores': scores, 'dimension_reasons': ['Synthetic'] * len(scores),
                                  'required': [{'index': 0, 'met': True, 'reason': 'Synthetic'}],
                                  'failures': [], 'evidence_quotes': ['Valid evidence quote'], 'uncertainties': []})
            save_json(self.root / 'review' / task / 'review.json', {
                'reviewer_type': 'independent_model_not_human', 'task_id': task, 'judgments': judgments})

    def test_equal_scores_are_not_a_fusion_gain(self):
        self.reviews()
        result = summarize(self.root, self.tasks)
        self.assertEqual(result['gain_tasks_vs_best_baseline'], [])
        self.assertFalse(result['model_review_gate_met'])
        self.assertFalse(result['human_reviewed'])
        self.assertFalse(result['value_verified'])
        self.assertEqual(result['summary_by_arm']['fusion']['passed'], 6)

    def test_even_apparent_gain_cannot_become_human_acceptance(self):
        self.reviews(improve=True)
        result = summarize(self.root, self.tasks)
        self.assertTrue(result['model_review_gate_met'])
        self.assertFalse(result['value_verified'])
        self.assertFalse(result['human_reviewed'])

    def test_fake_evidence_quotes_fail_closed(self):
        self.reviews()
        path = self.root / 'review' / 'A01' / 'review.json'
        review = json.loads(path.read_text(encoding='utf-8'))
        review['judgments'][0]['evidence_quotes'] = ['Not in the original output']
        save_json(path, review)
        with self.assertRaisesRegex(ValueError, 'quote'):
            summarize(self.root, self.tasks)


if __name__ == '__main__':
    unittest.main()
