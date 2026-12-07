import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from . import jev_agent as agent
from .__main__ import main as fusion_main
from .evaluations import preread


class JevAgentTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.secret = 'synthetic_secret_never_use_as_a_real_key'
        self.key = self.root / 'key.txt'
        self.key.write_text(self.secret, encoding='utf-8')
        self.task = {'user_request': '汇总 CSV', 'catalog': [
            {'id': 'table', 'description': '计算 CSV 汇总'},
            {'id': 'visual', 'description': '生成示意图'}]}
        self.payload = agent.prepare_payload(self.task)
        self.body = agent.make_request(self.payload)

    def response(self):
        probabilities = {name: (1.0 if name == 'table' else 0.0) for name in self.payload['candidates']}
        return {'model': agent.MODEL, 'answers': {'route': {'type': 'choice', 'choice': 'table',
                'confidence': 1.0, 'probabilities': probabilities}}, 'usage': {'input_tokens': 80, 'output_tokens': 8}}

    def preview(self):
        return {'schema_version': 1, 'agent': 'jev-preread', 'endpoint': agent.ORIGIN + '/v1/systemone',
                'body': self.body, 'request_sha256': agent.digest(self.body)}

    def test_native_request_matches_frozen_protocol_without_labels(self):
        suite = preread.load_suite(preread.SUITE)
        self.assertEqual(suite['instructions'], agent.INSTRUCTIONS)
        for repeat in (0, 1):
            for case in suite['cases']:
                payload = preread.build_input(suite, case, repeat)
                body = agent.make_request(payload)
                self.assertEqual(body['model'], suite['models']['jev'])
                self.assertEqual(list(body['questions']['route']['criteria']), list(payload['candidates']))
                self.assertNotIn('expected_route', agent.encoded(body).decode())
                self.assertNotIn('entry_gate', agent.encoded(body).decode())

    def test_key_bom_quotes_and_whitespace_are_handled_without_copying(self):
        self.key.write_text('\ufeff  "' + self.secret + '"\n', encoding='utf-8')
        self.assertEqual(agent.read_key(self.key), self.secret)
        config = self.root / 'local.json'
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(agent.main(['configure', '--key-file', str(self.key), '--config', str(config)]), 0)
        self.assertNotIn(self.secret, output.getvalue())
        self.assertNotIn(self.secret, config.read_text(encoding='utf-8'))
        self.assertEqual(agent.key_from_config(config), str(self.key.resolve()))

    def test_bad_credentials_do_not_echo_content(self):
        self.key.write_text('secret\r\nInjected: header', encoding='utf-8')
        with self.assertRaises(agent.JevError) as failure:
            agent.read_key(self.key)
        self.assertNotIn('Injected', str(failure.exception))
        with self.assertRaises(agent.JevError):
            agent.read_key(self.root / 'missing')

    def test_endpoint_and_cloud_host_are_not_caller_controlled(self):
        with patch.object(agent, 'read_key') as read:
            for endpoint in ('https://evil.test', '/v1/chat/completions', '/v1/systemone'):
                with self.assertRaises(agent.JevError):
                    agent.api_call(self.key, endpoint)
            read.assert_not_called()
        self.assertIsNone(agent.NoRedirect().redirect_request(None, None, 302, '', {}, 'https://evil.test'))

    def test_http_401_is_sanitized_and_never_retried(self):
        with patch.object(agent.request, 'build_opener') as build:
            build.return_value.open.side_effect = HTTPError(agent.ORIGIN, 401, self.secret, {}, None)
            with self.assertRaises(agent.JevError) as failure:
                agent.api_call(self.key, '/v1/models')
        self.assertEqual(build.return_value.open.call_count, 1)
        self.assertEqual(failure.exception.code, 'authentication_rejected')
        self.assertEqual(failure.exception.http_status, 401)
        self.assertNotIn(self.secret, str(failure.exception))

    def test_authorization_stays_in_header_not_request_body(self):
        with patch.object(agent.request, 'build_opener') as build:
            build.return_value.open.return_value.__enter__.return_value.read.return_value = agent.encoded(self.response())
            agent.api_call(self.key, '/v1/systemone', self.body)
        call = build.return_value.open.call_args.args[0]
        self.assertEqual(call.full_url, agent.ORIGIN + '/v1/systemone')
        self.assertEqual(call.headers['Authorization'], 'Bearer ' + self.secret)
        self.assertNotIn(self.secret.encode(), call.data)

    def test_credential_in_material_is_blocked_before_network(self):
        with patch.object(agent.request, 'build_opener') as build:
            with self.assertRaises(agent.JevError) as failure:
                agent.api_call(self.key, '/v1/systemone', {'state': self.secret})
            build.assert_not_called()
        self.assertEqual(failure.exception.code, 'credential_detected_in_material')

    def test_echoed_credential_response_is_not_returned_or_saved(self):
        with patch.object(agent.request, 'build_opener') as build:
            build.return_value.open.return_value.__enter__.return_value.read.return_value = agent.encoded({'debug': self.secret})
            with self.assertRaises(agent.JevError) as failure:
                agent.api_call(self.key, '/v1/models')
        self.assertEqual(failure.exception.code, 'credential_detected_in_response')

    def test_goalless_pair_keeps_exploration_candidate(self):
        task = {**self.task, 'user_request': ''}
        payload = agent.prepare_payload(task)
        self.assertEqual(payload['candidates']['explore'], {'status': 'explore', 'selected': ['table', 'visual']})

    def test_task_and_budget_bounds_reject_without_truncation(self):
        for task in ({**self.task, 'expected_route': 'table'}, {**self.task, 'user_request': 'x' * 6001},
                     {**self.task, 'catalog': self.task['catalog'] * 2}):
            with self.assertRaises(agent.JevError):
                agent.prepare_payload(task)
        task = {'user_request': '', 'catalog': [{'id': 'card' + str(index), 'description': '中' * 3000} for index in range(8)]}
        with self.assertRaises(agent.JevError) as failure:
            agent.make_request(agent.prepare_payload(task))
        self.assertEqual(failure.exception.code, 'request_budget_exceeded')

    def test_contract_changes_cannot_add_a_tool_or_new_model(self):
        body = {**self.body, 'model': 'jev-latest'}
        with patch.object(agent, 'api_call') as call:
            with self.assertRaises(agent.JevError):
                agent.evaluate(self.key, body)
            call.assert_not_called()

    def test_preview_confirmation_binds_exact_order_and_endpoint(self):
        preview = self.preview()
        self.assertEqual(agent.verify_preview(preview, preview['request_sha256']), self.body)
        with self.assertRaises(agent.JevError):
            agent.verify_preview(preview, '0' * 64)
        changed = copy.deepcopy(preview)
        changed['body']['state']['catalog'].reverse()
        with self.assertRaises(agent.JevError):
            agent.verify_preview(changed, preview['request_sha256'])
        with self.assertRaises(agent.JevError):
            agent.verify_preview({**preview, 'endpoint': 'https://evil.test'}, preview['request_sha256'])

    def test_response_unknown_candidate_or_bad_probability_is_rejected(self):
        for field, value in (('choice', 'unknown'), ('confidence', float('nan')), ('probabilities', {'table': 1.0})):
            response = self.response()
            response['answers']['route'][field] = value
            with self.assertRaises(agent.JevError):
                agent.validate_response(response, self.body)

    def test_response_model_drift_and_invalid_usage_are_rejected(self):
        for response in ({**self.response(), 'model': 'jev-9.0'}, {**self.response(), 'usage': {'input_tokens': True, 'output_tokens': 1}}):
            with self.assertRaises(agent.JevError):
                agent.validate_response(response, self.body)

    def test_perfect_confidence_never_promotes_to_automatic_execution(self):
        with patch.object(agent, 'api_call', return_value=self.response()):
            result = agent.evaluate(self.key, self.body)
        self.assertEqual(result['route'], 'table')
        self.assertEqual(result['status'], 'suggestion_needs_review')
        self.assertTrue(result['preserve_all_materials'])
        self.assertTrue(result['requires_main_agent_review'])
        self.assertFalse(result['automatic_filtering'])
        self.assertFalse(result['executed'])
        self.assertFalse(result['value_verified'])

    def test_unknown_response_fields_are_not_exposed(self):
        raw = self.response()
        raw['debug'] = 'PRIVATE_DEBUG'
        self.assertNotIn('PRIVATE_DEBUG', agent.encoded(agent.validate_response(raw, self.body)).decode())

    def test_preview_is_local_and_does_not_read_key(self):
        task_path, output = self.root / 'task.json', self.root / 'preview.json'
        agent.write_new(task_path, self.task)
        with patch.object(agent, 'api_call') as call, patch.object(agent, 'read_key') as read, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(fusion_main(['preread-agent', 'preview', '--task', str(task_path), '--out', str(output)]), 0)
            call.assert_not_called()
            read.assert_not_called()

    def test_probe_failure_receipt_contains_no_key_and_no_fake_result(self):
        config, output = self.root / 'local.json', self.root / 'probe.json'
        agent.write_new(config, {'schema_version': 1, 'agent': 'jev-preread', 'model': agent.MODEL, 'key_file': str(self.key)})
        with patch.object(agent, 'probe', side_effect=agent.JevError('authentication_rejected', 401)), contextlib.redirect_stderr(io.StringIO()) as messages:
            status = agent.main(['probe', '--config', str(config), '--out', str(output)])
        self.assertEqual(status, 2)
        result = json.loads(output.read_text(encoding='utf-8'))
        self.assertEqual(result['status'], 'blocked')
        self.assertEqual(result['http_status'], 401)
        self.assertNotIn(self.secret, messages.getvalue() + output.read_text(encoding='utf-8'))

    def test_existing_result_blocks_before_paid_call(self):
        output = self.root / 'existing.json'
        output.write_text('PRESERVE', encoding='utf-8')
        with patch.object(agent, 'evaluate') as evaluate, contextlib.redirect_stderr(io.StringIO()):
            status = agent.main(['run', '--preview', str(self.root / 'missing'), '--confirm-sha256', 'x', '--out', str(output)])
            evaluate.assert_not_called()
        self.assertEqual(status, 2)
        self.assertEqual(output.read_text(encoding='utf-8'), 'PRESERVE')


if __name__ == '__main__':
    unittest.main()
