"""`materialize` 路由的集成测试——真实 server + 真实 Workspace + 哨兵 mock 模型。

    python -m pytest app/fusion/test_materialize_route.py -q

## 守什么

「物化并自测」是机主裁定（2026-10-07：「能跑得动就说明是正常的」）的产品入口。
路由层要守住：

1. **前置**：没有已通过验收的结果 → 拒绝；朝向不在结果里 → 拒绝；正在跑 → 拒绝；
2. **happy path**：run 之后发起物化 → job 完成 → `runnable=True`、包体落在
   deliverables 旁的 materialize 工作区、selftest 真实退出 0；
3. **不冒充**：报告必须带价值注记（「可运行」不等于「比父本好」）。

`last_result` 在 happy path 里直接注入（`proposed(packet)` 的契约合规结果）——
run→物化的全链已在 evaluations/materialize-* 用真实模型走过；这里只测路由语义。
"""
from __future__ import annotations

import json
import threading
import time
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .server import Workspace, make_server
from .test_fusion import proposed
from .test_server import LoopbackAppFixture
from .slices import slice_manifest

@contextmanager
def sentinel_server(plan_files):
    """按调用序回哨兵格式响应；plan_files: [(path, content)]。"""
    calls = []
    responses = ['===PATH: %s===\n%s\n===END===' % (p, c) for p, c in plan_files]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            length = int(self.headers.get('Content-Length', '0'))
            self.rfile.read(length)
            payload = responses[min(len(calls), len(responses)) - 1]
            calls.append(payload[:60])
            data = json.dumps({'choices': [{'finish_reason': 'stop',
                                            'message': {'content': payload}}]}).encode()
            try:
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield 'http://127.0.0.1:%d/v1/chat/completions' % server.server_port
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


class MaterializeRouteTests(LoopbackAppFixture):
    def prepare(self):
        status, _ = self.call('prepare', {'a': str(self.a), 'b': str(self.b), 'goal': '物化路由测试'})
        self.assertEqual(status, 200)
        return self.workspace.packet

    def test_rejects_before_any_result_exists(self):
        self.prepare()
        with sentinel_server([('verifier.py', 'x = 1\n')]) as endpoint:
            status, body = self.call('materialize', {
                'packet_sha256': self.workspace.packet['sha256'], 'orientation': 'C',
                'endpoint': endpoint, 'model': 'm', 'api_key': 'k'})
        self.assertEqual(status, 400)
        self.assertIn('物化', body['error'])

    def test_rejects_unknown_orientation(self):
        self.prepare()
        self.workspace.last_result = {'result': proposed(self.workspace.packet)}
        status, body = self.call('materialize', {
            'packet_sha256': self.workspace.packet['sha256'], 'orientation': 'D',
            'endpoint': 'http://127.0.0.1:9/v1/chat/completions', 'model': 'm', 'api_key': 'k'})
        self.assertEqual(status, 400)
        self.assertIn('A/B/C', body['error'])

    def test_happy_path_materializes_package_and_runs_selftest(self):
        self.prepare()
        packet = self.workspace.packet
        self.workspace.last_result = {'result': proposed(packet)}
        plan_files = [('scripts/feedback.py', 'def verify(x):\n    return x\n'),
                      ('selftest.py', 'import sys, os\n'
                                      'sys.path.insert(0, os.path.join(os.path.dirname(__file__), "scripts"))\n'
                                      'import feedback\n'
                                      'assert feedback.verify(1) == 1\n'
                                      'print("ALL CHECKS PASSED")\n')]
        with sentinel_server(plan_files) as endpoint:
            status, job = self.call('materialize', {
                'packet_sha256': packet['sha256'], 'orientation': 'C',
                'endpoint': endpoint, 'model': 'm', 'api_key': 'k'})
            self.assertEqual(status, 200)
            self.assertEqual(job['status'], 'running')
            for _ in range(120):
                status, done = self.call('job', {'id': job['id']})
                if done['status'] != 'running':
                    break
                time.sleep(0.1)
        self.assertEqual(done['status'], 'completed', done.get('error'))
        report = done['result']
        self.assertTrue(report['runnable'])
        self.assertEqual(report['selftest']['exit_code'], 0)
        self.assertIn('scripts/feedback.py', report['files'])
        self.assertTrue(Path(report['package_dir'], 'scripts', 'feedback.py').exists())
        self.assertIn('比父本好', report['value_note'],
                      '「可运行」不得被读成「比父本好」——价值注记必须随报告走')
        # 工作区必须落在 deliverables 旁的 materialize/ 下（.fusion-runs 已 gitignore）
        self.assertIn('materialize', Path(report['package_dir']).parts[-2:] or
                      [Path(report['package_dir']).parent.name])

    def test_rejects_unbound_slice_manifest(self):
        self.prepare()
        packet = self.workspace.packet
        self.workspace.last_result = {'result': proposed(packet)}
        spec = {'id': 'route-slice', 'kind': 'gate', 'problem': 'p',
                'success_criterion': 's', 'artifact_paths': ['scripts/feedback.py']}
        manifest = slice_manifest(spec, fixture_names=['input.json'])
        with sentinel_server([('scripts/feedback.py', 'def verify(x):\n    return x\n'),
                              ('selftest.py', 'print("ALL CHECKS PASSED")\n')]) as endpoint:
            status, body = self.call('materialize', {
                'packet_sha256': packet['sha256'], 'orientation': 'C',
                'slice_manifest': manifest, 'endpoint': endpoint, 'model': 'm', 'api_key': 'k'})
        self.assertEqual(status, 400)
        self.assertIn('切片契约', body['error'])

    def test_accepts_bound_slice_manifest_and_forwards_it(self):
        self.prepare()
        packet = self.workspace.packet
        self.workspace.last_result = {'result': proposed(packet)}
        candidate = next(c for c in proposed(packet)['candidates'] if c['orientation'] == 'C')
        spec = {'id': 'route-slice', 'kind': 'gate', 'problem': 'p',
                'success_criterion': 's', 'artifact_paths': ['scripts/feedback.py']}
        manifest = slice_manifest(spec, fixture_names=['input.json'],
                                   packet_sha256=packet['sha256'],
                                   candidate_orientation='C', candidate_title=candidate['title'])
        seen = []
        original = self.workspace._materialize
        def fake_materialize(*args, **kwargs):
            # _materialize 位置参数：(result, orientation, job, endpoint, model, key,
            # thinking, slice_manifest, grader_src)
            seen.append(kwargs.get('slice_manifest') or (args[7] if len(args) > 7 else None))
            return original(*args, **kwargs)
        self.workspace._materialize = fake_materialize
        plan_files = [('scripts/feedback.py', 'def verify(x):\n    return x\n'),
                      ('selftest.py', 'import sys\nprint("ALL CHECKS PASSED")\n')]
        with sentinel_server(plan_files) as endpoint:
            status, job = self.call('materialize', {
                'packet_sha256': packet['sha256'], 'orientation': 'C',
                'slice_manifest': manifest, 'endpoint': endpoint, 'model': 'm', 'api_key': 'k'})
            self.assertEqual(status, 200)
            for _ in range(120):
                _, done = self.call('job', {'id': job['id']})
                if done['status'] != 'running':
                    break
                time.sleep(0.05)
        self.assertEqual(done['status'], 'completed', done.get('error'))
        self.assertEqual(seen[0]['manifest_sha256'], manifest['manifest_sha256'])
        self.assertEqual(done['slice_manifest_sha256'], manifest['manifest_sha256'])

    def test_behavior_grader_runs_reported_and_package_stays_clean(self):
        self.prepare()
        packet = self.workspace.packet
        self.workspace.last_result = {'result': proposed(packet)}
        candidate = next(c for c in proposed(packet)['candidates'] if c['orientation'] == 'C')
        spec = {'id': 'route-slice', 'kind': 'gate', 'problem': 'p',
                'success_criterion': 's', 'artifact_paths': ['scripts/feedback.py']}
        manifest = slice_manifest(spec, fixture_names=['input.json'],
                                   packet_sha256=packet['sha256'],
                                   candidate_orientation='C', candidate_title=candidate['title'])
        grader_src = (
            'import importlib.util, pathlib, sys\n'
            'root = pathlib.Path(sys.argv[1])\n'
            'spec = importlib.util.spec_from_file_location("fb", root / "scripts" / "feedback.py")\n'
            'mod = importlib.util.module_from_spec(spec)\n'
            'sys.modules["fb"] = mod\n'
            'spec.loader.exec_module(mod)\n'
            'ok = mod.verify(1) == 1\n'
            'print("[CHECK] PASS verify_behavior" if ok else "[CHECK] FAIL verify_behavior")\n'
            'sys.exit(0 if ok else 1)\n')
        import hashlib
        plan_files = [('scripts/feedback.py', 'def verify(x):\n    return x\n'),
                      ('selftest.py', 'print("ALL CHECKS PASSED")\n')]
        with sentinel_server(plan_files) as endpoint:
            status, job = self.call('materialize', {
                'packet_sha256': packet['sha256'], 'orientation': 'C',
                'slice_manifest': manifest, 'grader_src': grader_src,
                'grader_sha256': hashlib.sha256(grader_src.encode()).hexdigest(),
                'endpoint': endpoint, 'model': 'm', 'api_key': 'k'})
            self.assertEqual(status, 200)
            for _ in range(120):
                _, done = self.call('job', {'id': job['id']})
                if done['status'] != 'running':
                    break
                time.sleep(0.05)
        self.assertEqual(done['status'], 'completed', done.get('error'))
        report = done['result']
        self.assertEqual(report['behavior']['status'], 'behavior_passed')
        self.assertEqual(report['behavior']['score'], 1.0)
        package_names = [p.name for p in Path(report['package_dir']).iterdir()]
        self.assertNotIn('.slice_grader.py', package_names,
                         '交付包里不得出现判分器残渣')
        self.assertEqual(done['grader_sha256'],
                         hashlib.sha256(grader_src.encode()).hexdigest())

    def test_behavior_failure_is_reported_honestly_not_completed_as_pass(self):
        self.prepare()
        packet = self.workspace.packet
        self.workspace.last_result = {'result': proposed(packet)}
        candidate = next(c for c in proposed(packet)['candidates'] if c['orientation'] == 'C')
        spec = {'id': 'route-slice', 'kind': 'gate', 'problem': 'p',
                'success_criterion': 's', 'artifact_paths': ['scripts/feedback.py']}
        manifest = slice_manifest(spec, fixture_names=['input.json'],
                                   packet_sha256=packet['sha256'],
                                   candidate_orientation='C', candidate_title=candidate['title'])
        grader_src = ('import sys\n'
                      'print("[CHECK] FAIL never_true - synthetic")\n'
                      'sys.exit(1)\n')
        plan_files = [('scripts/feedback.py', 'def verify(x):\n    return x\n'),
                      ('selftest.py', 'print("ALL CHECKS PASSED")\n')]
        with sentinel_server(plan_files) as endpoint:
            status, job = self.call('materialize', {
                'packet_sha256': packet['sha256'], 'orientation': 'C',
                'slice_manifest': manifest, 'grader_src': grader_src,
                'endpoint': endpoint, 'model': 'm', 'api_key': 'k'})
            self.assertEqual(status, 200)
            for _ in range(120):
                _, done = self.call('job', {'id': job['id']})
                if done['status'] != 'running':
                    break
                time.sleep(0.05)
        self.assertEqual(done['status'], 'completed', done.get('error'))
        self.assertEqual(done['result']['behavior']['status'], 'behavior_failed')
        self.assertEqual(done['result']['behavior']['score'], 0.0)
        # Phase 4：行为判分未通过的包拒绝登记——能跑但没做到验收的包不进交付物库。
        with self.assertRaises(Exception) as ctx:
            self.workspace.call('deliverables/stage', {'orientation': 'C'})
        self.assertIn('行为判分未通过', str(ctx.exception))

    def test_grader_sha_mismatch_and_syntax_error_are_rejected(self):
        self.prepare()
        packet = self.workspace.packet
        self.workspace.last_result = {'result': proposed(packet)}
        candidate = next(c for c in proposed(packet)['candidates'] if c['orientation'] == 'C')
        spec = {'id': 'route-slice', 'kind': 'gate', 'problem': 'p',
                'success_criterion': 's', 'artifact_paths': ['scripts/feedback.py']}
        manifest = slice_manifest(spec, fixture_names=['input.json'],
                                   packet_sha256=packet['sha256'],
                                   candidate_orientation='C', candidate_title=candidate['title'])
        with sentinel_server([('scripts/feedback.py', 'x=1\n')]) as endpoint:
            status, body = self.call('materialize', {
                'packet_sha256': packet['sha256'], 'orientation': 'C',
                'slice_manifest': manifest, 'grader_src': 'x = 1\n',
                'grader_sha256': '0' * 64,
                'endpoint': endpoint, 'model': 'm', 'api_key': 'k'})
            self.assertEqual(status, 400)
            self.assertIn('sha256', body['error'])
            status, body = self.call('materialize', {
                'packet_sha256': packet['sha256'], 'orientation': 'C',
                'slice_manifest': manifest, 'grader_src': 'def broken(:\n',
                'endpoint': endpoint, 'model': 'm', 'api_key': 'k'})
            self.assertEqual(status, 400)
            self.assertIn('无法编译', body['error'])


    def test_slice_manifest_bind_route_and_fixture_staging(self):
        self.prepare()
        packet = self.workspace.packet
        self.workspace.last_result = {'result': proposed(packet)}
        spec = {'id': 'route-slice', 'kind': 'gate', 'problem': 'p',
                'success_criterion': 's', 'artifact_paths': ['scripts/feedback.py'],
                'interface_contract': {'file': 'scripts/feedback.py'}}
        # 绑定路由：独立 C 可绑；绑定身份由服务端计算。
        status, bound = self.call('slice/manifest', {
            'packet_sha256': packet['sha256'], 'orientation': 'C', 'spec': spec,
            'fixture_names': ['route-input.json']})
        self.assertEqual(status, 200)
        manifest = bound['manifest']
        from .slices import verify_manifest
        verify_manifest(manifest, packet_sha256=packet['sha256'], candidate_orientation='C',
                        candidate_title=next(c['title'] for c in proposed(packet)['candidates']
                                             if c['orientation'] == 'C'),
                        require_binding=True)
        self.assertEqual(manifest['parent_evidence'], [])
        # 派生候选（A 向）拒绝——测试包无 .py 文本，服务端提不出符号白名单。
        status, body = self.call('slice/manifest', {
            'packet_sha256': packet['sha256'], 'orientation': 'A', 'spec': spec})
        self.assertEqual(status, 400)
        self.assertIn('符号白名单', body['error'])
        # packet 指纹过期拒绝。
        status, body = self.call('slice/manifest', {
            'packet_sha256': '0' * 64, 'orientation': 'C', 'spec': spec})
        self.assertEqual(status, 400)
        # 物化 + 夹具 + 判分器读夹具：行为通过，夹具落盘且不覆盖声明产物。
        grader_src = (
            'import json, pathlib, sys\n'
            'root = pathlib.Path(sys.argv[1])\n'
            'data = json.loads((root / "route-input.json").read_text(encoding="utf-8"))\n'
            'ok = data.get("ok") is True\n'
            'print("[CHECK] PASS fixture_read" if ok else "[CHECK] FAIL fixture_read")\n'
            'sys.exit(0 if ok else 1)\n')
        plan_files = [('scripts/feedback.py', 'def verify(x):\n    return x\n'),
                      ('selftest.py', 'print("ALL CHECKS PASSED")\n')]
        with sentinel_server(plan_files) as endpoint:
            status, job = self.call('materialize', {
                'packet_sha256': packet['sha256'], 'orientation': 'C',
                'slice_manifest': manifest, 'grader_src': grader_src,
                'slice_fixtures': [{'name': 'route-input.json', 'content': '{"ok": true}'}],
                'endpoint': endpoint, 'model': 'm', 'api_key': 'k'})
            self.assertEqual(status, 200)
            for _ in range(120):
                _, done = self.call('job', {'id': job['id']})
                if done['status'] != 'running':
                    break
                time.sleep(0.05)
        self.assertEqual(done['status'], 'completed', done.get('error'))
        report = done['result']
        self.assertEqual(report['behavior']['status'], 'behavior_passed')
        self.assertEqual(report['slice_fixtures'], {'route-input.json': 12})
        self.assertTrue((Path(report['package_dir']) / 'route-input.json').exists())
        # Phase 4：登记为本地交付物（三件套）；重复登记拒绝，suffix 换版本。
        import tempfile as _tempfile
        from .deliverables import Deliverables
        with _tempfile.TemporaryDirectory() as droot:
            self.workspace.deliverables = Deliverables(droot)
            staged = self.workspace.call('deliverables/stage', {'orientation': 'C'})
            self.assertEqual(staged['id'], 'route-slice')
            self.assertTrue(staged['integrity_checked'])
            self.assertIs(staged['value_verified'], False)
            listed = self.workspace.deliverables.list()
            self.assertEqual([d['id'] for d in listed['deliverables']], ['route-slice'])
            with self.assertRaises(Exception):
                self.workspace.call('deliverables/stage', {'orientation': 'C'})
            staged2 = self.workspace.call('deliverables/stage',
                                          {'orientation': 'C', 'suffix': 'r2'})
            self.assertEqual(staged2['id'], 'route-slice-r2')
        # 夹具与契约登记不一致 → 路由层直接拒绝；与声明产物同名的夹具在绑定层就拒绝。
        status, body = self.call('materialize', {
            'packet_sha256': packet['sha256'], 'orientation': 'C',
            'slice_manifest': manifest, 'grader_src': grader_src,
            'slice_fixtures': [{'name': 'selftest.py', 'content': 'x=1\n'}],
            'endpoint': endpoint, 'model': 'm', 'api_key': 'k'})
        self.assertEqual(status, 400)
        self.assertIn('fixture_names', body['error'])
        status, body = self.call('slice/manifest', {
            'packet_sha256': packet['sha256'], 'orientation': 'C', 'spec': spec,
            'fixture_names': ['scripts/feedback.py']})
        self.assertEqual(status, 400)
        self.assertIn('同名', body['error'])

    def test_full_materialization_can_stage_with_generated_id(self):
        self.prepare()
        self.workspace.last_result = {'result': proposed(self.workspace.packet)}
        plan_files = [('scripts/feedback.py', 'def verify(x):\n    return x\n'),
                      ('selftest.py', 'print("ALL CHECKS PASSED")\n')]
        with sentinel_server(plan_files) as endpoint:
            status, job = self.call('materialize', {
                'packet_sha256': self.workspace.packet['sha256'], 'orientation': 'C',
                'endpoint': endpoint, 'model': 'm', 'api_key': 'k'})
            self.assertEqual(status, 200)
            for _ in range(120):
                _, done = self.call('job', {'id': job['id']})
                if done['status'] != 'running':
                    break
                time.sleep(0.05)
        self.assertEqual(done['status'], 'completed', done.get('error'))
        import tempfile as _tempfile
        from .deliverables import Deliverables
        with _tempfile.TemporaryDirectory() as droot:
            self.workspace.deliverables = Deliverables(droot)
            staged = self.workspace.call('deliverables/stage', {'orientation': 'C'})
            self.assertRegex(staged['id'], r'^fusion-c-[0-9a-f]{8}$')
            self.assertTrue(staged['integrity_checked'])
            self.assertIs(staged['value_verified'], False)

    def test_route_is_rejected_while_another_model_request_runs(self):
        from .test_fusion import provider
        self.prepare()
        self.workspace.last_result = {'result': proposed(self.workspace.packet)}
        with provider(result=proposed(self.workspace.packet), delay=0.3) as (endpoint, _):
            started = self.call('run', {'packet_sha256': self.workspace.packet['sha256'],
                                        'endpoint': endpoint, 'model': 'm', 'api_key': 'k'})
            self.assertEqual(started[0], 200)
            with sentinel_server([('verifier.py', 'x = 1\n')]) as materialize_endpoint:
                status, body = self.call('materialize', {
                    'packet_sha256': self.workspace.packet['sha256'], 'orientation': 'C',
                    'endpoint': materialize_endpoint, 'model': 'm', 'api_key': 'k'})
            self.assertEqual(status, 400)
            self.assertIn('不能重复发送', body['error'])


if __name__ == '__main__':
    unittest.main()
