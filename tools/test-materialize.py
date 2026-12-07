"""`app.fusion.materialize` 的强制测试——物化的确定性判据，零模型调用。

    python tools/test-materialize.py

## 守什么（机主 2026-10-07 裁定：融合产物的价值标准是「能跑得动」）

- `check_file`：路径必须与方案产物清单一致、.py 必须可编译、.json 必须可解析
  ——模型写出的「跑不动」的文件不能进包体；
- `run_selftest`：真实执行、退出码即判据，失败带出输出尾巴；
- `generate_files`：哨兵传输解析、截断路径钉死、坏文件触发**带指控的定点重试**；
- `materialize_candidate` 端到端（mock 模型）：包体落盘、selftest 运行、
  `runnable` 判定与「不冒充比父本好」的价值注记。

## 反向验证

删掉 `generate_files` 里的截断钉死分支、或把 `run_selftest` 的退出码判据
改成「有输出就算过」，下面的测试会分别变红。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.fusion.materialize import (check_file, file_prompt, generate_files, materialize_candidate,
                                    parse_selftest_checks, parse_sentinel, plan_context,
                                    repair_round, run_selftest)


class SentinelTests(unittest.TestCase):
    def test_parse_ok_and_missing_sentinel(self):
        got_path, content, issue = parse_sentinel('===PATH: a.py===\nx = 1\n===END===')
        self.assertIsNone(issue)
        self.assertEqual((got_path, content), ('a.py', 'x = 1'))
        self.assertTrue(parse_sentinel('no sentinel here')[2])

    def test_truncated_path_detected(self):
        got_path, _, issue = parse_sentinel('===PATH: evidence_schema.===\n{}\n===END===')
        self.assertIsNone(issue)
        self.assertEqual(got_path, 'evidence_schema.')


class CheckFileTests(unittest.TestCase):
    ALLOWED = {'verifier.py', 'schema.json', 'report.md'}

    def test_path_outside_plan_is_rejected(self):
        self.assertTrue(any('不在方案的产物清单' in i
                            for i in check_file('sneaky_extra.py', 'x = 1\n', self.ALLOWED)))

    def test_python_syntax_error_is_caught_with_line(self):
        issues = check_file('verifier.py', 'def broken(:\n', self.ALLOWED)
        self.assertTrue(any('语法错误' in i and 'def broken(' in i for i in issues),
                        '指控必须带出错行原文')
        self.assertEqual(check_file('verifier.py', 'x = 1\n', self.ALLOWED), [])

    def test_json_and_empty(self):
        self.assertTrue(check_file('schema.json', '{bad json', self.ALLOWED))
        self.assertEqual(check_file('schema.json', '{"a": 1}', self.ALLOWED), [])
        self.assertTrue(any('为空' in i for i in check_file('report.md', '  \n', self.ALLOWED)))


class RunSelftestTests(unittest.TestCase):
    def test_passing_selftest_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp)
            (pkg / 'selftest.py').write_text('print("all ok")\n', encoding='utf-8')
            run = run_selftest(pkg, timeout=30)
            self.assertEqual(run['exit_code'], 0)
            self.assertIn('all ok', run['stdout_tail'])

    def test_failing_selftest_reports_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp)
            (pkg / 'selftest.py').write_text(
                'import sys\nprint("verifier returned wrong answer")\nsys.exit(1)\n',
                encoding='utf-8')
            run = run_selftest(pkg, timeout=30)
            self.assertNotEqual(run['exit_code'], 0)
            self.assertIn('wrong answer', run['stdout_tail'])


@contextmanager
def server_for(respond):
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            seen.append(body)
            try:
                data = json.dumps(respond(len(seen) - 1, body)).encode('utf-8')
                self.send_response(200)
                self.end_headers()
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

    srv = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield 'http://127.0.0.1:%d/v1/chat/completions' % srv.server_port, seen
    finally:
        srv.shutdown()
        srv.server_close()
        t.join()


def sent(path, content):
    return '===PATH: %s===\n%s\n===END===' % (path, content)


class GenerateFilesTests(unittest.TestCase):
    PLAN = {'title': 't', 'artifacts': [{'path': 'verifier.py'}]}

    def test_json_mode_uses_json_request_and_parses_file(self):
        def respond(i, body):
            self.assertEqual(body.get('response_format'), {'type': 'json_object'})
            return {'choices': [{'finish_reason': 'stop',
                                 'message': {'content': json.dumps({'path': 'verifier.py',
                                                                    'content': 'def verify(x):\n    return x\n'})}}]}
        with server_for(respond) as (url, seen):
            files, diag = generate_files(self.PLAN, {'verifier.py'}, endpoint=url,
                                         model='m', api_key='k', retries=0, json_mode=True,
                                         include_selftest=False)
        self.assertEqual(set(files), {'verifier.py'})
        self.assertTrue(diag['json_mode'])
        self.assertEqual(seen[0]['response_format'], {'type': 'json_object'})

    def test_slice_manifest_is_minimal_and_verified(self):
        from app.fusion.slices import slice_manifest
        manifest = slice_manifest(
            {'id': 'gate', 'problem': 'p', 'success_criterion': 'c',
             'artifact_paths': ['verifier.py'],
             'interface_contract': {'entrypoint': 'evaluate(events)'}},
            selected_files=[{'path': 'SKILL.md', 'sha256': 'a', 'role': 'entry'}],
            parent_evidence=[{'parent': 'A', 'path': 'SKILL.md', 'start_line': 1,
                              'end_line': 2, 'sha256': 'a', 'quote': 'check'}],
            symbols=['evaluate'], fixture_names=['input.json'])
        captured = {}
        def respond(i, body):
            captured['text'] = body['messages'][-1]['content']
            return {'choices': [{'finish_reason': 'stop',
                                 'message': {'content': json.dumps({'path': 'verifier.py',
                                                                    'content': 'def evaluate(x): return x\n'})}}]}
        plan = {'title': 't', 'slice': manifest['slice'],
                'interface_contract': manifest['slice']['interface_contract']}
        with server_for(respond) as (url, _):
            generate_files(plan, {'verifier.py'}, endpoint=url, model='m', api_key='k',
                           retries=0, json_mode=True, include_selftest=False,
                           slice_manifest=manifest)
        self.assertIn('manifest_sha256', captured['text'])
        self.assertIn('symbol_whitelist', captured['text'])
        self.assertNotIn('unselected-parent-body', captured['text'])

    def test_json_mode_failure_records_safe_diagnostics(self):
        def respond(i, body):
            return {'choices': [{'finish_reason': 'length',
                                 'message': {'content': ''}}]}
        with server_for(respond) as (url, _):
            files, diag = generate_files(self.PLAN, {'verifier.py'}, endpoint=url,
                                         model='m', api_key='k', retries=0, json_mode=True,
                                         include_selftest=False)
        self.assertEqual(files, {})
        attempt = diag['blocks'][0]['history'][0]
        self.assertEqual(attempt['finish_reason'], 'length')
        self.assertTrue(attempt['truncated'])
        self.assertEqual(attempt['response_chars'], 0)
        self.assertNotIn('raw_head', attempt)

    def test_broken_file_retried_with_complaint_then_accepted(self):
        calls = {'n': 0}

        def respond(i, body):
            calls['n'] += 1
            if calls['n'] == 2:      # verifier.py 的重试
                content = body['messages'][-1]['content']
                self.assertIn('语法错误', content)
                self.assertIn('def broken(', content, '指控必须带出错行原文')
                return {'choices': [{'finish_reason': 'stop',
                                     'message': {'content': sent(
                                         'verifier.py',
                                         'def verify(x):\n    return x\n')}}]}
            if calls['n'] == 1:
                return {'choices': [{'finish_reason': 'stop',
                                     'message': {'content': sent(
                                         'verifier.py', 'def broken(:\n')}}]}
            return {'choices': [{'finish_reason': 'stop',
                                 'message': {'content': sent(
                                     'selftest.py',
                                     'import verifier\n'
                                     'assert verifier.verify(1) == 1\n'
                                     'print("ok")\n')}}]}

        with server_for(respond) as (url, seen):
            files, diag = generate_files(self.PLAN, {'verifier.py'}, endpoint=url,
                                         model='m', api_key='k', retries=1)
        self.assertEqual(set(files), {'verifier.py', 'selftest.py'})
        # 裸文本哨兵传输不得请求 json_object（DeepSeek 等 OpenAI 兼容端点上会锁死输出格式）
        assert all('response_format' not in body for body in seen),             'generate_files 请求不得携带 response_format'
        self.assertFalse(any(b['failed'] for b in diag['blocks']))
        self.assertEqual(diag['retries'], 1)
        self.assertEqual(len(seen), 3)

    def test_truncated_sentinel_path_is_pinned(self):
        responses = [
            sent('verifier.', 'x = 1\n'),                      # 截断路径
            sent('selftest.py', 'print("ok")\n'),
        ]
        calls = {'n': 0}

        def respond(i, body):
            calls['n'] += 1
            return {'choices': [{'finish_reason': 'stop',
                                 'message': {'content': responses[
                                     min(calls['n'], len(responses)) - 1]}}]}

        with server_for(respond) as (url, _):
            files, diag = generate_files(self.PLAN, {'verifier.py'}, endpoint=url,
                                         model='m', api_key='k', retries=1)
        self.assertIn('verifier.py', files)
        self.assertEqual(diag['path_pinned'], 1, '截断路径必须被钉死并留痕')

    def test_missing_sentinel_is_retried_not_accepted(self):
        responses = [
            '```python\nx = 1\n```',                           # 没有哨兵
            sent('verifier.py', 'x = 1\n'),
            sent('selftest.py', 'print("ok")\n'),
        ]
        calls = {'n': 0}

        def respond(i, body):
            calls['n'] += 1
            return {'choices': [{'finish_reason': 'stop',
                                 'message': {'content': responses[
                                     min(calls['n'], len(responses)) - 1]}}]}

        with server_for(respond) as (url, _):
            files, diag = generate_files(self.PLAN, {'verifier.py'}, endpoint=url,
                                         model='m', api_key='k', retries=1)
        self.assertIn('verifier.py', files)
        self.assertTrue(any('哨兵行' in i
                            for b in diag['blocks']
                            for a in b.get('history') or []
                            for i in a['issues']),
                        '缺哨兵的指控必须留痕')


class MaterializeCandidateTests(unittest.TestCase):
    def test_end_to_end_with_mock_model(self):
        result = {'goal': 'g', 'result': {
            'profiles': [{'parent': p, 'coverage': 'partial', 'capabilities': []} for p in 'AB'],
            'candidates': [{'orientation': 'C', 'title': '验证器',
                            'problem': 'p', 'new_mechanism': 'n',
                            'workflow': ['w'],
                            'artifacts': [{'path': 'verifier.py', 'purpose': '校验'}],
                            'evaluation': [{'task': 't', 'baselines': [], 'success_criterion': 's'}],
                            'gaps_to_fill': [], 'expected_outcome': {}}]}}
        calls = {'n': 0}

        def respond(i, body):
            calls['n'] += 1
            payload = sent('verifier.py', 'def verify(x):\n    return x\n') \
                if calls['n'] == 1 else \
                sent('selftest.py', 'import verifier\n'
                                    'assert verifier.verify(1) == 1\n'
                                    'print("ALL CHECKS PASSED")\n')
            return {'choices': [{'finish_reason': 'stop',
                                 'message': {'content': payload}}]}

        with tempfile.TemporaryDirectory() as tmp:
            with server_for(respond) as (url, _):
                report = materialize_candidate(result, 'C', Path(tmp), endpoint=url,
                                               model='m', api_key='k', retries=1,
                                               selftest_timeout=30)
            self.assertTrue(report['runnable'])
            self.assertEqual(report['selftest']['exit_code'], 0)
            self.assertIn('verifier.py', report['files'])
            self.assertIn('比父本好', report['value_note'],
                          '必须写明「可运行」不冒充对照结论')
            self.assertTrue((Path(report['package_dir']) / 'verifier.py').exists())


class PlanContextTests(unittest.TestCase):
    """independent C（2026-10-31）：plan_context 不得给独立 C 注入父包能力摘要。

    A/B 是候选来源不是 C 的血缘约束——独立 C 的物化请求只带 C 自身方案；
    父包摘要注入反而诱导模型去“引用”不属于它血缘的 API。derived/extension
    与旧结果（无 relationship 字段）必须保持原行为。"""

    @staticmethod
    def _result(relationship=None):
        cand = {'orientation': 'C', 'title': '验证器', 'problem': 'p',
                'new_mechanism': 'n', 'workflow': ['w'],
                'artifacts': [{'path': 'verifier.py', 'purpose': '校验'}],
                'evaluation': [{'task': 't', 'baselines': [], 'success_criterion': 's'}],
                'gaps_to_fill': [], 'expected_outcome': {}}
        if relationship:
            cand['relationship'] = relationship
        return {'goal': 'g', 'result': {
            'profiles': [{'parent': 'A', 'coverage': 'partial',
                          'capabilities': [{'claim': 'A-claim'}]},
                         {'parent': 'B', 'coverage': 'partial',
                          'capabilities': [{'claim': 'B-claim'}]}],
            'candidates': [cand]}}

    def test_independent_gets_no_parent_summaries(self):
        ctx = plan_context(self._result('independent_new_skill'), 'C')
        self.assertEqual(ctx['parent_summaries'], [], '独立 C 不得携带父包摘要')
        self.assertEqual(ctx['relationship'], 'independent_new_skill')
        self.assertEqual(ctx['plan']['title'], '验证器')

    def test_derived_and_legacy_keep_parent_summaries(self):
        for relationship in ('derived_from_parents', 'novel_extension', None):
            ctx = plan_context(self._result(relationship), 'C')
            claims = [c for p in ctx['parent_summaries'] for c in p['capabilities']]
            self.assertEqual(sorted(claims), ['A-claim', 'B-claim'],
                             '%s 必须保留父包摘要' % (relationship or 'legacy'))
            self.assertNotIn('relationship', ctx)


class ExtraGuidanceTests(unittest.TestCase):
    """round-2h：repair_round 的 checks 分支必须透传 extra_guidance（判分器接口契约）。

    round-2g 修补不推进的根因之一：失败项只说「No usable ledger API found」，
    判分器期望的模块/类/属性名没传达——模型只能瞎猜接口。删掉 repair_round
    里的 guidance 拼接，本组变红。"""

    def test_checks_branch_carries_extra_guidance(self):
        from unittest.mock import patch
        captured = {}

        def fake_chat(wire, **kw):
            captured['user'] = wire[-1]['content']
            return {'text': '===PATH: m.py===\nx = 1\n===END===',
                    'finish_reason': 'stop', 'truncated': False, 'tool_calls': None}

        run = {'exit_code': 1,
               'checks': [{'name': 'api_usable', 'passed': False, 'detail': 'not found'}],
               'extra_guidance': '【判分器接口契约】模块: qc_signal_ledger; 类: QualitySignalLedger'}
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp)
            (pkg / 'm.py').write_text('x = 1\n', encoding='utf-8')
            with patch('app.fusion.materialize.chat_complete', fake_chat):
                repair_round(pkg, {'m.py': 'x = 1\n'}, run,
                             endpoint='http://x', model='m', api_key='k',
                             timeout=5, max_tokens=64, thinking=None, retries=0)
        self.assertIn('QualitySignalLedger', captured['user'], '契约必须进回喂 prompt')
        self.assertIn('api_usable', captured['user'], 'FAIL 行照常保留')


if __name__ == '__main__':
    unittest.main()
