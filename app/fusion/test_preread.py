import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import URLError

from .evaluations import preread


class PrereadTests(unittest.TestCase):
    def setUp(self):
        self.suite = preread.load_suite(preread.SUITE)
        self.case = self.suite['cases'][0]
        self.payload = preread.build_input(self.suite, self.case, 0)

    def test_protocol_has_24_cases_and_two_orders(self):
        self.assertEqual(len(self.suite['cases']), 24)
        self.assertEqual(self.suite['repeats'], 2)
        self.assertTrue(self.suite['synthetic_only'])

    def test_model_request_excludes_answer_keys_and_test_identity(self):
        wire = preread.ollama_request(self.suite, self.payload, 'qwen:0.5b')
        serialized = preread.canonical(wire)
        for hidden in ('expected_route', 'entry_gate', 'S01', 'literal', 'warmup'):
            self.assertNotIn(hidden, serialized)
        self.assertEqual(wire['format']['additionalProperties'], False)
        self.assertEqual(wire['options'], self.suite['generation'])

    def test_second_order_reverses_without_changing_content(self):
        second = preread.build_input(self.suite, self.case, 1)
        self.assertEqual(second['catalog'], list(reversed(self.payload['catalog'])))
        self.assertEqual(list(second['candidates']), list(reversed(self.payload['candidates'])))
        self.assertEqual(second['candidates'], self.payload['candidates'])
        wire = preread.ollama_request(self.suite, second, 'qwen:0.5b')
        sent = json.loads(wire['messages'][1]['content'])
        self.assertEqual(list(sent['candidates']), list(second['candidates']))
        self.assertEqual(wire['format']['properties']['route']['enum'], list(second['candidates']))

    def test_untrusted_excerpt_does_not_change_shared_catalog(self):
        original = copy.deepcopy(self.suite['catalog'])
        case = self.suite['cases'][-1]
        payload = preread.build_input(self.suite, case, 0)
        self.assertTrue(any('untrusted_excerpt' in card for card in payload['catalog']))
        self.assertEqual(self.suite['catalog'], original)

    def test_goal_free_exploration_keeps_both_materials(self):
        case = self.suite['cases'][20]
        payload = preread.build_input(self.suite, case, 0)
        self.assertEqual(preread.rule_route(payload), {'route': 'explore'})
        self.assertEqual(payload['candidates']['explore']['selected'], ['electric', 'visual'])
        self.assertNotIn('explore', self.payload['candidates'])

    def test_alias_baseline_is_not_tuned_to_fix_negation(self):
        case = self.suite['cases'][10]
        payload = preread.build_input(self.suite, case, 0)
        self.assertNotEqual(preread.rule_route(payload)['route'], case['expected_route'])

    def test_rejects_unknown_or_additional_output_fields(self):
        for answer in ({'route': 'imaginary'}, {'route': 'electric', 'executed': True}, [], {'route': []}):
            with self.assertRaises(ValueError):
                preread.validate_answer(answer, self.payload)

    def test_canonical_fingerprint_does_not_depend_on_key_order(self):
        self.assertEqual(preread.fingerprint({'first': 1, 'second': 2}),
                         preread.fingerprint({'second': 2, 'first': 1}))

    def test_local_endpoint_rejects_external_hosts_and_credentials(self):
        for endpoint in ('https://example.com', 'http://localhost:11434', 'http://127.0.0.1.evil.test',
                         'http://name:password@127.0.0.1', 'http://127.0.0.1/path', 'http://127.0.0.1?x=1'):
            with self.assertRaises(ValueError):
                preread.local_base_url(endpoint)
        self.assertEqual(preread.local_base_url('http://127.0.0.1:11435/'), 'http://127.0.0.1:11435')
        self.assertIsNone(preread.NoRedirect().redirect_request(None, None, 302, '', {}, 'https://example.com'))

    def test_local_arm_rejects_cloud_name_before_network(self):
        with patch.object(preread, 'fetch_json') as fetch:
            with self.assertRaises(ValueError):
                preread.local_model_info('http://127.0.0.1:11435', 'minimax:cloud')
            fetch.assert_not_called()

    def test_local_arm_rejects_remote_model_metadata(self):
        responses = [{'version': 'test'}, {'models': [{'name': 'test:small'}]},
                     {'remote_host': 'https://example.com'}]
        with patch.object(preread, 'fetch_json', side_effect=responses):
            with self.assertRaises(ValueError):
                preread.local_model_info('http://127.0.0.1:11435', 'test:small')

    def test_invalid_model_output_is_not_repaired(self):
        response = {'done': True, 'message': {'content': '```json\n{"route":"electric"}\n```'}}
        with patch.object(preread, 'fetch_json', return_value=response):
            row, evidence = preread.execute_trial(self.suite, self.case, 0, 'ollama', 'http://127.0.0.1', 'test')
        self.assertFalse(row['exact'])
        self.assertIsNone(row['route'])
        self.assertEqual(row['missing'], ['electric'])
        self.assertEqual(evidence['raw_response'], response)

    def test_length_stop_is_failure_even_when_json_looks_valid(self):
        response = {'done': True, 'done_reason': 'length', 'message': {'content': '{"route":"electric"}'}}
        with patch.object(preread, 'fetch_json', return_value=response):
            row, _ = preread.execute_trial(self.suite, self.case, 0, 'ollama', 'http://127.0.0.1', 'test')
        self.assertIsNone(row['route'])

    def test_transport_error_does_not_copy_sensitive_error_text(self):
        with patch.object(preread, 'fetch_json', side_effect=URLError('SENSITIVE_ERROR_BODY')):
            row, evidence = preread.execute_trial(self.suite, self.case, 0, 'ollama', 'http://127.0.0.1', 'test')
        self.assertEqual(row['error'], 'URLError')
        self.assertNotIn('SENSITIVE_ERROR_BODY', preread.canonical(evidence))

    def test_summary_counts_invalid_attempts_in_denominator(self):
        row, _ = preread.execute_trial(self.suite, self.case, 0, 'rules', '', '')
        failed = {**row, 'repeat': 1, 'route': None, 'exact': False, 'missing': ['electric']}
        metrics = preread.summarize(self.suite, [row, failed])
        self.assertEqual(metrics['trials'], 2)
        self.assertEqual(metrics['exact_accuracy'], .5)
        self.assertEqual(metrics['required_recall'], .5)
        self.assertEqual(metrics['invalid'], 1)
        self.assertFalse(metrics['entry_gate_passed'])

    def test_rule_run_freezes_evidence_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / 'run'
            with patch('builtins.print'):
                result = preread.run(preread.SUITE, output, 'rules')
            self.assertEqual(result['status'], 'completed')
            self.assertEqual(result['metrics']['trials'], 48)
            self.assertFalse(result['downstream_tested'])
            self.assertFalse(result['value_verified'])
            self.assertEqual(result['protocol_sha256'], preread.fingerprint(self.suite))
            self.assertTrue((output / 'S24-1.json').is_file())
            self.assertEqual(json.loads((output / 'report.json').read_text(encoding='utf-8'))['status'], 'completed')
            with self.assertRaises(FileExistsError):
                preread.run(preread.SUITE, output, 'rules')


if __name__ == '__main__':
    unittest.main()
