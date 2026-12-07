"""`tools/five-arm.py` 的强制测试——零真实模型调用、零真实网络。

    python tools/test-five-arm.py

## 守什么（46 号文写死的纪律）

- **泄漏守卫**：非 fusion 臂的 plan 不允许出现机制字段——否则「五臂唯一变量是
  材料形态」就不成立，实验白跑；
- **可证伪性硬门槛**：判分器对空骨架包必须 FAIL；file-existence 型判分器被拒；
- **判分口径**：得分 = 通过项/总项；判分器崩溃/超时记 0 分，不编造；
- **留档纪律**：已存在即拒绝覆盖；鉴权失败不写留档。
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
from unittest.mock import patch

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))

import five_arm
from five_arm import (ARMS, MECHANISM_KEYS, arm_plan, falsifiable, make_stub,
                      run_grader, task_statement, write_guard)


def sent(path: str, content: str) -> str:
    return '===PATH: %s===\n%s\n===END===' % (path, content)


CAND = {'orientation': 'C', 'title': '信号计分包', 'disposition': 'hypothesis',
        'problem': '把六类信号分级映射到文本质量门禁',
        'new_mechanism': '双阶段评分：先信号计数再映射门禁等级',
        'workflow': ['读入信号', '计数', '映射'],
        'artifacts': [{'path': 'tool.py', 'purpose': '评分入口'}],
        'evaluation': [{'task': '对合成信号评分',
                        'success_criterion': 'cap(150)==100 且 cap(50)==50'}]}
RESULT = {'goal': '测试目标', 'result': {'candidates': [CAND], 'profiles': []}}
TASK = task_statement(CAND)

#: 测试判分器：真实调用包内 tool.cap——空骨架（空文件）必然 ImportError → FAIL。
GOOD_GRADER = (
    'import sys, pathlib\n'
    'sys.path.insert(0, sys.argv[1])\n'
    'import tool\n'
    'checks = [("评分上限", tool.cap(150) == 100)]\n'
    'for name, ok in checks:\n'
    '    print(("[CHECK] PASS " if ok else "[CHECK] FAIL ") + name)\n'
    'sys.exit(0 if all(ok for _, ok in checks) else 1)\n')
BAD_GRADER = 'import sys, pathlib\nsys.exit(0)\n'      # 对 stub 也过 → 不可证伪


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


class TaskStatementTests(unittest.TestCase):
    def test_task_has_no_mechanism(self):
        flat = json.dumps(TASK, ensure_ascii=False)
        for key in MECHANISM_KEYS:
            self.assertNotIn(key, flat, '任务语句不允许携带机制字段')
        self.assertEqual(TASK['artifact_paths'], ['tool.py'])

    def test_frozen_slice_replaces_full_criterion_in_every_arm(self):
        spec = {'id': 'slice-test', 'problem': '仅执行事件门禁',
                'success_criterion': '通过哈希正确事件，阻断哈希错误事件',
                'artifact_paths': ['signal_audit.py'],
                'interface_contract': {'entrypoint': 'evaluate_events(events)',
                                       'output': 'rankable_count, blocked_count'}}
        task = five_arm.task_statement(CAND, slice_spec=spec)
        self.assertEqual(task['success_criterion'], spec['success_criterion'])
        for arm in ARMS:
            plan = arm_plan(arm, task, RESULT, 'C', 'A 材料', 'B 材料')
            self.assertEqual(plan['success_criterion'], spec['success_criterion'])
            self.assertEqual(plan['slice']['id'], spec['id'])
            self.assertEqual(plan['slice']['problem'], spec['problem'])
            self.assertEqual(plan['slice']['success_criterion'], spec['success_criterion'])
            self.assertEqual(plan['slice']['artifact_paths'], spec['artifact_paths'])
            self.assertEqual(plan['interface_contract'], spec['interface_contract'])
            self.assertEqual(plan['artifact_paths'], ['signal_audit.py'])
            if arm == 'fusion':
                self.assertNotIn('gaps_to_fill', plan)
        prompt = five_arm.grader_user_prompt(task)
        self.assertIn('只验收 slice.success_criterion', prompt)

    def test_slice_hash_changes_when_contract_changes(self):
        import hashlib
        a = {'id': 'gate', 'problem': 'A', 'success_criterion': 'B'}
        b = dict(a, success_criterion='C')
        digest = lambda x: hashlib.sha256(json.dumps(x, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        self.assertNotEqual(digest(a), digest(b))

    def test_slice_prompt_excludes_unrelated_full_criterion(self):
        spec = {'id': 'slice-test', 'problem': '仅一项',
                'success_criterion': '只检查哈希事件门禁'}
        task = five_arm.task_statement(CAND, slice_spec=spec)
        prompt = five_arm.grader_user_prompt(task)
        self.assertIn('只检查哈希事件门禁', prompt)
        self.assertNotIn('cap(150)', prompt)

    def test_slice_input_json_runs_as_package_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root / 'input.json'
            p.write_text('{"events":[]}', encoding='utf-8')
            spec_path = root / 'slice.json'
            spec_path.write_text(json.dumps({'id': 'gate', 'problem': 'x',
                                             'success_criterion': 'y'}), encoding='utf-8')
            self.assertEqual(five_arm.load_slice_spec(spec_path)['id'], 'gate')
            src = ('import json, pathlib, sys\n'
                   'data=json.loads((pathlib.Path(sys.argv[1]) / "input.json").read_text())\n'
                   'ok=data.get("events")==[]\n'
                   'print("[CHECK] %s empty_events" % ("PASS" if ok else "FAIL"))\n'
                   'sys.exit(0 if ok else 1)')
            verdict = five_arm.run_grader(root, src, root)
            self.assertEqual(verdict['score'], 1.0)

    def test_fusion_arm_keeps_mechanism_others_do_not(self):
        plan = arm_plan('fusion', TASK, RESULT, 'C', 'A 材料', 'B 材料')
        self.assertIn('new_mechanism', plan, 'fusion 臂本来就带机制（它就是融合提案）')
        for arm, a, b in (('A_only', 'A 材料', ''), ('B_only', '', 'B 材料'),
                          ('concatenation', 'A 材料', 'B 材料'), ('model_only', '', '')):
            plan = arm_plan(arm, TASK, RESULT, 'C', a, b)
            for key in MECHANISM_KEYS:
                self.assertNotIn(key, plan, '%s 臂泄漏了 %s' % (arm, key))
        self.assertIn('A 材料', arm_plan('concatenation', TASK, RESULT, 'C', 'A 材料', 'B 材料')['materials'])
        self.assertNotIn('materials', arm_plan('model_only', TASK, RESULT, 'C', 'A', 'B'))


class GraderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_falsifiability_accepts_behavioral_grader(self):
        verdict = falsifiable(GOOD_GRADER, {'tool.py'}, self.root)
        self.assertTrue(verdict['ok'], verdict)

    def test_falsifiability_rejects_always_pass_grader(self):
        verdict = falsifiable(BAD_GRADER, {'tool.py'}, self.root)
        self.assertFalse(verdict['ok'], 'file-existence/无条件通过的判分器必须被拒')

    def test_run_grader_scores_behavior(self):
        pkg = self.root / 'pkg'
        pkg.mkdir()
        (pkg / 'tool.py').write_text('def cap(v):\n    return min(v, 100)\n', encoding='utf-8')
        verdict = run_grader(pkg, GOOD_GRADER, self.root)
        self.assertEqual(verdict['exit_code'], 0)
        self.assertEqual(verdict['score'], 1.0)
        (pkg / 'tool.py').write_text('def cap(v):\n    return v\n', encoding='utf-8')
        verdict = run_grader(pkg, GOOD_GRADER, self.root)
        self.assertEqual(verdict['score'], 0.0)
        self.assertTrue(verdict['checks'], 'FAIL 也要有逐项读数')

    def test_crashing_grader_scores_zero_without_fabrication(self):
        pkg = self.root / 'pkg'
        pkg.mkdir()
        verdict = run_grader(pkg, 'import sys\nsys.exit(3)\n', self.root)
        self.assertEqual(verdict['score'], 0.0)
        self.assertEqual(verdict['exit_code'], 3)


class FiveArmEndToEndTests(unittest.TestCase):
    """stage 0 全链（mock 模型）：判分器生成 → 可证伪门槛 → 冻结留档。"""

    def test_stage0_end_to_end(self):
        calls = {'n': 0}

        def respond(i, body):
            calls['n'] += 1
            prompt = body['messages'][-1]['content']
            if '判分器生成' in prompt:
                return {'choices': [{'finish_reason': 'stop',
                                     'message': {'content': sent('grader.py', GOOD_GRADER)}}]}
            raise AssertionError('stage 0 不应该有物化请求：%s' % prompt[:80])

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            result_path = tmp / 'result.json'
            result_path.write_text(json.dumps(RESULT, ensure_ascii=False), encoding='utf-8')
            packs = tmp / 'packs'
            for name in ('libai', 'anti-cheat-scoring'):
                (packs / name).mkdir(parents=True)
                (packs / name / 'SKILL.md').write_text('---\nname: %s\n---\n内容\n' % name,
                                                       encoding='utf-8')
            sys_argv = ['five-arm.py', '--result', str(result_path), '--orientation', 'C',
                        '--pair', 'libai,anti-cheat-scoring', '--stage', '0',
                        '--tag', 't1']
            # 可执行门槛（2026-10-20 新增）：判分器必须在一个**真实可运行**的包上
            # 真的执行过 check——「会拒」不等于「会测」。没有参照包就拒绝冻结。
            real_pkg = tmp / 'realpkg'
            real_pkg.mkdir()
            (real_pkg / 'tool.py').write_text('def cap(n):\n    return min(n, 100)\n',
                                              encoding='utf-8')
            sys_argv += ['--real-pkg', str(real_pkg)]
            with server_for(respond) as (url, seen), \
                 patch.object(five_arm, 'ENDPOINT', url), \
                 patch.object(five_arm, 'MODEL', 'mock'), \
                 patch.object(five_arm, 'EVAL', tmp / 'eval'), \
                 patch.object(five_arm, 'locate', side_effect=lambda n: packs / n), \
                 patch.object(five_arm, 'load_key', return_value='k'), \
                 patch.object(sys, 'argv', sys_argv):
                rc = five_arm.main()
            self.assertEqual(rc, 0)
            # 裸文本哨兵传输不得请求 json_object 模式（2026-10-13 DeepSeek 实测：
            # response_format 会把输出锁成 JSON，哨兵行必丢——物化/判分器全挂）。
            assert not any('response_format' in (b.get('messages') and json.dumps(b)) or
                           (b.get('response_format')) for b in seen),                 'RAW 传输请求体不得携带 response_format'
            work = tmp / 'eval' / 'libai--anti-cheat-scoring-t1'
            grader = work / 'grader.py'
            self.assertTrue(grader.is_file())
            self.assertNotEqual((work / 'grader.sha256').read_text(encoding='ascii').strip(),
                                '0' * 64)
            task = json.loads((work / 'task.json').read_text(encoding='utf-8'))
            self.assertEqual(task['falsifiable_stub_exit'], 1, 'stub 必须 FAIL（exit 1）')
            self.assertEqual(len(seen), 1, 'stage 0 只允许判分器一次调用')

    def test_rerun_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eval_root = tmp / 'eval'
            (eval_root / 'libai--anti-cheat-scoring-t1').mkdir(parents=True)
            with patch.object(five_arm, 'EVAL', eval_root), \
                 patch.object(sys, 'argv', ['five-arm.py', '--result', 'x', '--pair',
                                            'libai,anti-cheat-scoring', '--stage', '0',
                                            '--tag', 't1']):
                with self.assertRaises(SystemExit):
                    five_arm.main()


class GuardTests(unittest.TestCase):
    def test_write_guard_auth_failure(self):
        records = [{'outcome': 'error', 'detail': '401 unauthorized invalid api key'}]
        self.assertIn('鉴权', write_guard(records))
        self.assertEqual(write_guard([{'outcome': 'graded', 'score': 0.5}]), '')

    def test_quota_death_does_not_archive(self):
        # 2026-10-14 实测：DeepSeek 402 中途烧穿，死调用落了污染档。
        # 配额类失败必须挡在留档之外（同鉴权纪律）。
        records = [{'outcome': 'graded', 'score': 0.0, 'detail': None},
                   {'outcome': 'error', 'detail': 'FusionError: Model HTTP 402; no automatic retry'}]
        self.assertIn('配额', five_arm.write_guard(records))
        clean = [{'outcome': 'graded', 'score': 0.5, 'detail': None}]
        self.assertEqual(five_arm.write_guard(clean), '')

    def test_make_stub_refuses_existing_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'stub'
            root.mkdir()
            with self.assertRaises(SystemExit):
                make_stub({'tool.py'}, root)


class FeedbackShapeTests(unittest.TestCase):
    """round-2h：第二档回喂必须带 FAIL 行与判分器接口契约。

    round-2g 的修补不推进双根因：① verdict 没有 stdout_tail——repair_round 回喂
    「(无输出)」；② 契约未传达。删掉 verdict_as_run 的构造或 grader_contract_hints
    的调用，本组变红。"""

    def test_contract_hints_extract_expected_api(self):
        src = ("spec = ...\n"
               "def discover(ledger):\n"
               "    api = {}\n"
               "    for name in dir(ledger): pass\n"
               "    for clsname in ['QualitySignalLedger', 'SignalLedger']: pass\n"
               "    for attr in ['conclusion', 'verdict']: pass\n"
               "grader_file = 'qc_signal_ledger.py'\n")
        hints = five_arm.grader_contract_hints(src)
        self.assertIn('qc_signal_ledger', hints)
        self.assertIn('QualitySignalLedger', hints)
        self.assertIn('conclusion', hints)
        self.assertIn('顶层', hints)

    def test_grader_feedback_carries_fail_lines_and_hints(self):
        import inspect
        src = inspect.getsource(five_arm.run_once)
        self.assertIn('stdout_tail', src, 'verdict 必须转成 repair_round 认的形状（带 stdout_tail）')
        self.assertIn('grader_contract_hints(grader)', src, '回喂必须附判分器接口契约')


class IndependentCTests(unittest.TestCase):
    """independent C（2026-10-31）：第二档回喂的父包白名单按 relationship 门控。

    独立 C 不借用 A/B——父包符号白名单只会诱导它去引用不属于自己血缘的 API；
    derived/extension 与旧调用（未传 relationship）保持注入。删掉 run_once 里的
    relationship 判断，本组变红。"""

    def _run_once(self, relationship):
        captured = {}

        def fake_generate(plan, allowed, **kw):
            return {'tool.py': 'x=1'}, {'calls': 1, 'retries': 0, 'blocks': [], 'path_pinned': 0}

        def fake_selftest(pkg, timeout=120):
            return {'exit_code': 0}

        def fake_repair(pkg, fs, run, **kw):
            captured['guidance'] = run.get('extra_guidance')
            return {'calls': 0, 'patches': []}

        def fake_grader(pkg, src, workroot):
            return {'exit_code': 0,
                    'checks': [{'name': 'api', 'passed': False, 'detail': 'no such symbol'}],
                    'score': 0.0, 'detail': ''}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a_root, b_root = root / 'a_pkg', root / 'b_pkg'
            a_root.mkdir()
            b_root.mkdir()
            (a_root / 'a_tool.py').write_text('def alpha_edge():\n    pass\n', encoding='utf-8')
            (b_root / 'b_tool.py').write_text('def beta_gate():\n    pass\n', encoding='utf-8')
            (root / 'grader.py').write_text('# frozen', encoding='utf-8')
            with patch.object(five_arm, 'generate_files', fake_generate), \
                 patch.object(five_arm, 'run_selftest', fake_selftest), \
                 patch.object(five_arm, 'repair_round', fake_repair), \
                 patch.object(five_arm, 'run_grader', fake_grader):
                rec = five_arm.run_once('fusion', {'title': 't'}, {'tool.py'}, root,
                                        key='k', grader_rounds=1,
                                        a_root=a_root, b_root=b_root,
                                        relationship=relationship)
        return rec, captured.get('guidance')

    def test_independent_skips_parent_whitelist(self):
        rec, guidance = self._run_once('independent_new_skill')
        self.assertIsNone(guidance, '独立 C 的回喂不得携带父包符号白名单')
        self.assertEqual(rec['relationship'], 'independent_new_skill')

    def test_derived_keeps_parent_whitelist(self):
        rec, guidance = self._run_once('derived_from_parents')
        self.assertIn('alpha_edge', guidance)
        self.assertIn('beta_gate', guidance)
        self.assertEqual(rec['relationship'], 'derived_from_parents')

    def test_legacy_call_without_relationship_keeps_whitelist(self):
        rec, guidance = self._run_once('')
        self.assertIn('alpha_edge', guidance, '旧调用（未传 relationship）行为不变')
        self.assertEqual(rec['relationship'], 'legacy_unclassified')


class RepairLoopTests(unittest.TestCase):
    """round-2（选项 B）：fix_rounds>0 时，selftest 失败必须走与产品物化同款的
    修复回路（repair_round + 重跑），且修复调用次数如实入档；=0 时 round-1 口径不变。"""

    def test_run_once_repairs_until_selftest_passes(self):
        import five_arm
        calls = {'gen': 0, 'repair': 0, 'selftest': 0, 'grader': 0}
        files = {'tool.py': 'x=1', 'selftest.py': 'import tool'}

        def fake_generate(plan, allowed, **kw):
            calls['gen'] += 1
            return dict(files), {'calls': 2, 'retries': 0, 'blocks': [], 'path_pinned': 0}

        st_results = iter([{'exit_code': 1}, {'exit_code': 1}, {'exit_code': 0}])

        def fake_selftest(pkg, timeout=120):
            calls['selftest'] += 1
            return next(st_results)

        def fake_repair(pkg, fs, run, **kw):
            calls['repair'] += 1
            return {'calls': 1, 'patches': [{'attempt': 1, 'applied': True, 'path': 'tool.py'}]}

        def fake_grader(pkg, src, workroot):
            calls['grader'] += 1
            return {'exit_code': 0,
                    'checks': [{'name': 'n', 'passed': True, 'detail': ''}],
                    'score': 1.0, 'detail': ''}

        with tempfile.TemporaryDirectory() as tmp:
            wr = Path(tmp)
            (wr / 'grader.py').write_text('# frozen', encoding='utf-8')
            with patch.object(five_arm, 'generate_files', fake_generate), \
                 patch.object(five_arm, 'run_selftest', fake_selftest), \
                 patch.object(five_arm, 'repair_round', fake_repair), \
                 patch.object(five_arm, 'run_grader', fake_grader):
                rec = five_arm.run_once('fusion', {'title': 't'}, {'tool.py'}, wr,
                                        key='k', fix_rounds=2)
        self.assertEqual(rec['selftest_exit'], 0)
        self.assertEqual(calls['repair'], 2, '两次失败各修一轮')
        self.assertEqual(calls['selftest'], 3, '初跑 + 两轮修复各重跑一次')
        self.assertEqual(rec['fix_rounds_used'], 2)
        self.assertEqual(rec['calls'], 4, '生成 2 次 + 修复 2 次如实累计')
        self.assertTrue(rec['fix_patches'][0]['applied'])

    def test_run_once_without_fix_rounds_keeps_round1_behavior(self):
        import five_arm
        seen = {'repair': False}

        def fake_generate(plan, allowed, **kw):
            return {'selftest.py': 'x=1'}, {'calls': 1, 'retries': 0, 'blocks': [], 'path_pinned': 0}

        def fake_selftest(pkg, timeout=120):
            return {'exit_code': 1}

        def fake_repair(*a, **kw):
            seen['repair'] = True
            return {'calls': 0, 'patches': []}

        def fake_grader(pkg, src, workroot):
            return {'exit_code': 1, 'checks': [], 'score': 0.0, 'detail': ''}

        with tempfile.TemporaryDirectory() as tmp:
            wr = Path(tmp)
            (wr / 'grader.py').write_text('# frozen', encoding='utf-8')
            with patch.object(five_arm, 'generate_files', fake_generate), \
                 patch.object(five_arm, 'run_selftest', fake_selftest), \
                 patch.object(five_arm, 'repair_round', fake_repair), \
                 patch.object(five_arm, 'run_grader', fake_grader):
                rec = five_arm.run_once('model_only', {'title': 't'}, {'selftest.py'}, wr,
                                        key='k', fix_rounds=0)
        self.assertFalse(seen['repair'], 'fix_rounds=0 时不得调用修复回路（round-1 口径不变）')
        self.assertEqual(rec['selftest_exit'], 1)




class IncompleteOutcomeTests(unittest.TestCase):
    """审计 P0-A（2026-11-14）：声明产物缺失必须判 incomplete，不得静默 graded。

    真实事故：V2-② fusion 臂主文件未产出（flash 大材料产物不完整），旧实现只拦
    「零文件」，缺主文件的包跑到判分器记 graded 0——与产品 integrity 闸语义不一致。
    删掉 run_once 里的 missing 检查，本组变红。"""

    def _run(self, files):
        def fake_generate(plan, allowed, **kw):
            return files, {'calls': 1, 'retries': 0, 'blocks': [], 'path_pinned': 0}

        def fake_selftest(pkg, timeout=120):
            return {'exit_code': 0}

        def fake_grader(pkg, src, workroot):
            raise AssertionError('incomplete 不应进入判分')

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(five_arm, 'generate_files', fake_generate),                  patch.object(five_arm, 'run_selftest', fake_selftest),                  patch.object(five_arm, 'run_grader', fake_grader):
                return five_arm.run_once('fusion', {'title': 't'}, {'main.py'}, root, key='k')

    def test_missing_declared_artifact_is_incomplete_not_graded(self):
        rec = self._run({'selftest.py': 'print(1)'})
        self.assertEqual(rec['outcome'], 'incomplete')
        self.assertEqual(rec['score'], 0.0)
        self.assertEqual(rec['missing'], ['main.py'])

    def test_complete_artifacts_still_graded(self):
        def fake_grader(pkg, src, workroot):
            return {'exit_code': 0, 'checks': [{'name': 'a', 'passed': True}],
                    'score': 1.0, 'detail': ''}
        def fake_generate(plan, allowed, **kw):
            return {'main.py': 'x=1', 'selftest.py': 'print(1)'}, {'calls': 1, 'retries': 0, 'blocks': []}
        def fake_selftest(pkg, timeout=120):
            return {'exit_code': 0}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'grader.py').write_text('# frozen', encoding='utf-8')
            with patch.object(five_arm, 'generate_files', fake_generate),                  patch.object(five_arm, 'run_selftest', fake_selftest),                  patch.object(five_arm, 'run_grader', fake_grader):
                rec = five_arm.run_once('fusion', {'title': 't'}, {'main.py'}, root, key='k')
        self.assertEqual(rec['outcome'], 'graded')
        self.assertEqual(rec['score'], 1.0)


if __name__ == '__main__':
    unittest.main()
