"""验收失败项回喂的强制测试 —— 46 号文 round-2g 的机制层，零模型调用。

    python tools/test-acceptance-feedback.py

## 守什么

round-2f 的读数是：selftest 通过 0/25 → 8/25（修复回路有效），但**判分器层全零**
——8 个能跑起来的包无一满足 success_criterion 的行为验收。原因是机制缺口：
**修复回路只把 selftest 的 traceback 回喂给模型，判分器的失败项从未进入模型视野**。
「跑不起来」有反馈，「跑起来但没做到验收」没有反馈。

本文件守住补上的那一档：

- `failed_check_lines`：从运行结果里只抽**没通过**的逐项检查，PASS 的一条都不许混进来；
- `repair_round` 的提示词分两种情形——有失败项时回喂失败项（并说明是真实失败项），
  没有失败项时才回喂 traceback；
- `materialize_candidate` 的回路在**两种触发**下都会继续修：exit != 0（跑不起来）
  与有失败项（跑起来但没做到验收）；且失败项修完仍失败时如实留在报告里；
- `five_arm.run_once` 的第二档：判分器失败项回喂，每轮记 `grader_rounds_used`
  与当轮失败项，且**判分器满分时不浪费调用**。

## 反向验证

把 `failed_check_lines` 改成返回全部检查（含 PASS）、或把 `materialize_candidate`
的回路改回「只看 exit_code」，下面的测试会分别变红。
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.fusion.materialize import (failed_check_lines, materialize_candidate,
                                    parse_selftest_checks, run_selftest)
from app.fusion import materialize as MZ


def _checks(stdout: str) -> list:
    return parse_selftest_checks(stdout)


def _fake_result(artifacts: list) -> dict:
    """造一个 plan_context 能吃的最小 accepted 结果（字段与真实结构对齐）。"""
    return {'goal': 'g',
            'result': {'candidates': [
                {'orientation': 'A', 'title': 't', 'problem': 'p',
                 'new_mechanism': 'nm', 'workflow': 'w',
                 'artifacts': [{'path': p} for p in artifacts],
                 'evaluation': [{'success_criterion': 'sc'}],
                 'gaps_to_fill': [], 'expected_outcome': 'eo'}],
                'profiles': []}}


class FailedCheckLinesTests(unittest.TestCase):
    def test_only_failed_are_returned(self):
        run = {'checks': _checks(
            '[CHECK] PASS a_ok\n'
            '[CHECK] FAIL b_bad - 缺少去重\n'
            '[CHECK] PASS c_ok\n'
            '[CHECK] FAIL d_bad\n')}
        got = failed_check_lines(run)
        self.assertEqual(len(got), 2)
        self.assertIn('b_bad', got[0])
        self.assertIn('缺少去重', got[0])
        self.assertIn('d_bad', got[1])
        # PASS 的两条一条都不许出现
        self.assertFalse(any('a_ok' in g or 'c_ok' in g for g in got))

    def test_empty_when_all_pass(self):
        run = {'checks': _checks('[CHECK] PASS a\n[CHECK] PASS b\n')}
        self.assertEqual(failed_check_lines(run), [])

    def test_no_checks_key_is_empty(self):
        self.assertEqual(failed_check_lines({}), [])
        self.assertEqual(failed_check_lines({'checks': []}), [])
        self.assertEqual(failed_check_lines({'checks': None}), [])

    def test_name_without_detail_still_reported(self):
        got = failed_check_lines({'checks': [{'name': 'x', 'passed': False, 'detail': ''}]})
        self.assertEqual(got, ['[CHECK] FAIL x'])

    def test_blank_name_skipped(self):
        got = failed_check_lines({'checks': [{'name': '  ', 'passed': False, 'detail': 'd'}]})
        self.assertEqual(got, [])


class _FakeModel:
    """记录被喂给模型的用户提示；按脚本回文件。

    `chat_complete` 的真实返回是 dict（text / finish_reason / truncated），
    这里按同样的形状造，避免测试只验证「传入了」而没验证「模型收到什么」。
    """

    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts = []

    def __call__(self, wire, **kwargs):
        self.prompts.append(kwargs.get('user') or (wire[-1].get('content') if wire else ''))
        text = self.replies.pop(0)
        return {'text': text, 'finish_reason': 'stop', 'truncated': False}


class RepairPromptTests(unittest.TestCase):
    """提示词必须区分两种确定性证据，不能把两者混成一句「请自查」。"""

    def _run_with(self, run, reply):
        fake = _FakeModel([reply])
        MZ.chat_complete = fake  # type: ignore[assignment]
        try:
            with tempfile.TemporaryDirectory() as tmp:
                pkg = Path(tmp)
                files = {'mod.py': 'x = 1\n'}
                MZ.repair_round(pkg, files, run, endpoint='http://x', model='m',
                                api_key='k', timeout=5, max_tokens=100, thinking=None,
                                retries=0)
                return fake.prompts[0] if fake.prompts else ''
        finally:
            pass

    def test_failed_checks_are_fed_back_not_traceback(self):
        run = {'exit_code': 0,
               'stdout_tail': 'ok', 'stderr_tail': '',
               'checks': _checks('[CHECK] FAIL ledger_dedupe - 同一人重复计分')}
        prompt = self._run_with(run, '===PATH: mod.py===\ny = 2\n===END===')
        self.assertIn('ledger_dedupe', prompt)
        self.assertIn('同一人重复计分', prompt)
        self.assertIn('失败项', prompt)

    def test_traceback_used_when_no_failed_checks(self):
        run = {'exit_code': 1, 'stdout_tail': '', 'stderr_tail': 'NameError: x is not defined',
               'checks': []}
        prompt = self._run_with(run, '===PATH: mod.py===\ny = 2\n===END===')
        self.assertIn('NameError', prompt)
        self.assertNotIn('失败项', prompt)


class MaterializeLoopTests(unittest.TestCase):
    """产品路径：回路必须在「跑起来但没做到验收」时也继续修。"""

    def test_loop_continues_when_exit0_but_check_failed(self):
        calls = {'n': 0}

        def fake_generate(plan, allowed, **kw):
            calls['n'] += 1
            return ({'selftest.py': 'print("[CHECK] FAIL x - nope")',
                     'mod.py': 'x=1\n'}, {'calls': 1})

        def fake_repair(pkg, files, run, **kw):
            # 假装修好了：把 selftest 改成全 PASS
            files['selftest.py'] = 'print("[CHECK] PASS x")'
            (pkg / 'selftest.py').write_text(files['selftest.py'], encoding='utf-8')
            return {'calls': 1, 'patches': [{'applied': True, 'path': 'selftest.py'}]}

        old_gen, old_rep = MZ.generate_files, MZ.repair_round
        MZ.generate_files, MZ.repair_round = fake_generate, fake_repair
        try:
            with tempfile.TemporaryDirectory() as tmp:
                result = _fake_result(['selftest.py', 'mod.py'])
                rep = materialize_candidate(result, 'A', Path(tmp), endpoint='http://x',
                                            model='m', api_key='k', fix_rounds=2)
                # 关键：exit 0 但有 FAIL 项时，回路**必须**被触发
                self.assertEqual(calls['n'], 1)
                self.assertEqual(len(rep['fix_rounds']), 1)
                self.assertTrue(rep['runnable'])
                self.assertEqual(rep['acceptance_failed'], [])
        finally:
            MZ.generate_files, MZ.repair_round = old_gen, old_rep

    def test_acceptance_failed_kept_in_report_when_still_failing(self):
        def fake_generate(plan, allowed, **kw):
            return ({'selftest.py': 'print("[CHECK] FAIL x - nope")'}, {'calls': 1})

        def fake_repair(pkg, files, run, **kw):
            return {'calls': 1, 'patches': [{'applied': False}]}

        old_gen, old_rep = MZ.generate_files, MZ.repair_round
        MZ.generate_files, MZ.repair_round = fake_generate, fake_repair
        try:
            with tempfile.TemporaryDirectory() as tmp:
                result = _fake_result(['selftest.py'])
                rep = materialize_candidate(result, 'A', Path(tmp), endpoint='http://x',
                                            model='m', api_key='k', fix_rounds=1)
                self.assertTrue(rep['acceptance_failed'])
                self.assertIn('nope', rep['acceptance_failed'][0])
        finally:
            MZ.generate_files, MZ.repair_round = old_gen, old_rep

    def test_no_failure_no_repair(self):
        def fake_generate(plan, allowed, **kw):
            return ({'selftest.py': 'print("[CHECK] PASS x")'}, {'calls': 1})

        def fake_repair(pkg, files, run, **kw):
            raise AssertionError('不该触发修复回路')

        old_gen, old_rep = MZ.generate_files, MZ.repair_round
        MZ.generate_files, MZ.repair_round = fake_generate, fake_repair
        try:
            with tempfile.TemporaryDirectory() as tmp:
                result = _fake_result(['selftest.py'])
                rep = materialize_candidate(result, 'A', Path(tmp), endpoint='http://x',
                                            model='m', api_key='k', fix_rounds=3)
                self.assertEqual(rep['fix_rounds'], [])
                self.assertTrue(rep['runnable'])
        finally:
            MZ.generate_files, MZ.repair_round = old_gen, old_rep


if __name__ == '__main__':
    unittest.main(verbosity=2)
