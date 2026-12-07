import json
from pathlib import Path
import tempfile
import unittest

from .engine import inspect_documents
from .test_collision import selected_documents
from .evaluations.session_experiment import collect, prepare, save_json


class SessionExperimentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        packet = inspect_documents(selected_documents(), 'Synthetic test')
        self.packet = self.root / 'packet.json'
        save_json(self.packet, packet)
        self.tasks = self.root / 'tasks.json'
        save_json(self.tasks, {'tasks': [{'id': f'A{index:02d}', 'input': 'Synthetic learner question',
                                       'failure_conditions': ['HIDDEN_RUBRIC']} for index in range(1, 7)]})
        self.skill = self.root / 'skill'
        self.variants = self.root / 'variants'
        for folder in (self.skill, self.variants / 'without-a', self.variants / 'without-b'):
            folder.mkdir(parents=True)
            (folder / 'SKILL.md').write_text('# Synthetic module', encoding='utf-8')
        self.output = self.root / 'experiment'

    def freeze(self):
        return prepare(self.packet, self.tasks, self.skill, self.variants, self.output)

    def test_freezes_independent_inputs_without_rubric_or_prior_goal(self):
        result = self.freeze()
        self.assertEqual(len(result['trials']), 42)
        self.assertEqual(len({(trial['task'], trial['arm']) for trial in result['trials']}), 42)
        for trial in result['trials']:
            text = (self.output / 'trials' / trial['id'] / 'input.md').read_text(encoding='utf-8')
            self.assertNotIn('HIDDEN_RUBRIC', text)
            self.assertNotIn('Synthetic test', text)
            if trial['arm'] == 'model_only':
                self.assertEqual(trial['materials'], [])
            if trial['arm'] == 'A_only':
                self.assertTrue(all(item['path'].startswith('materials/A/') for item in trial['materials']))
        with self.assertRaisesRegex(ValueError, 'overwrite'):
            self.freeze()

    def test_collect_preserves_raw_output_and_reports_tampered_input(self):
        result = self.freeze()
        folder = self.output / 'trials' / result['trials'][0]['id']
        raw = 'Synthetic refusal, not a successful learning outcome.\n'
        (folder / 'response.md').write_bytes(raw.encode('utf-8'))
        save_json(folder / 'run.json', {'status': 'completed', 'read_files': []})
        gathered = collect(self.output)
        self.assertEqual(gathered['run_count'], 1)
        self.assertEqual(gathered['runs'][0]['response'], raw)
        self.assertTrue(gathered['runs'][0]['input_integrity'])
        self.assertFalse(gathered['value_verified'])
        (folder / 'input.md').write_text('Changed input', encoding='utf-8')
        self.assertFalse(collect(self.output)['runs'][0]['input_integrity'])


if __name__ == '__main__':
    unittest.main()
