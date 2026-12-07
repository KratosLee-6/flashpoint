"""交付完整性闸的强制测试——零模型调用。

    python tools/test-materialize-integrity.py

## 守什么

2026-10-21 实测挖出来的缺口：物化链路**没有「交付完整性」这道闸**。
MiniMax-M3.1-Flash 那轮声明 8 个产物、只落盘 6 个，缺的 3 个里有一个是
`selftest.py` → 逐项 CHECK 0/0 → **修复回路根本没启动**（没有 CHECK 失败项可回喂）
→ 而链路**照报 completed**。

「交付不全」比「跑不起来」更隐蔽——它长得像成功。

本文件守六条：

1. **完整性判定**：声明产物 + `selftest.py`，缺一个 → `integrity_ok=False`
   且 `artifacts_missing` 如实列出（不是空列表蒙混）。
2. **补齐回路**：缺的文件会被**重新生成**（只补缺的，不重跑已成的）。
3. **补不齐就如实说**：不许报成可运行。
4. **缺 selftest.py 同样算不完整**（它是自检入口，缺了就没有逐项 CHECK）。
5. **判定口径唯一**：`materialize_verdict` 是服务端与测试共用的那一份实现——
   交付不全 → `failed` + 真因文案；完整 → `completed`。
6. **补齐后包真的跑得起来**（selftest 真执行、退出码 0）。

## 反向验证

- 去掉 `materialize_candidate` 里的补齐回路 → 第 2、6 条变红
- 把 `required` 里的 `selftest.py` 去掉 → 第 4 条变红
- 把 `materialize_verdict` 改成永远 `completed` → 第 5 条变红
"""
from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.fusion import materialize as M
from app.fusion.materialize import materialize_candidate, materialize_verdict

# ── 一个最小可用的候选方案 ─────────────────────────────────────────────
PLAN_ARTIFACTS = ['pkg/SKILL.md', 'pkg/schemas/ledger.json', 'pkg/scripts/check.py']

GOOD = {
    'pkg/SKILL.md': '# 技能\n\n说明。\n',
    'pkg/schemas/ledger.json': '{"a": 1}\n',
    'pkg/scripts/check.py': 'print("ok")\n',
    'selftest.py': 'print("[CHECK] PASS demo - ok")\n',
}

PATH_RE = re.compile(r'===PATH:\s*(.+?)\s*===')


def make_result(artifacts=None):
    """造一个 plan_context 能吃的候选结果。"""
    arts = artifacts if artifacts is not None else PLAN_ARTIFACTS
    return {
        'goal': '测试目标',
        'result': {
            'profiles': [{'parent': 'A', 'coverage': 'x',
                          'capabilities': [{'claim': 'c1'}]}],
            'candidates': [{
                'orientation': 'A',
                'title': '测试候选',
                'problem': 'p',
                'new_mechanism': 'x',
                'workflow': 'w',
                'expected_outcome': 'e',
                'gaps_to_fill': [],
                'evaluation': [{'success_criterion': 'y'}],
                'artifacts': [{'path': p} for p in arts],
            }],
        },
    }


class FakeModel:
    """假模型：从 wire 里认出要哪个路径，按剧本决定这次成不成功。

    `fail_paths` 里的路径，`fail_times` 次之前一直失败（之后成功，测补齐回路）；
    `fail_forever` 里的路径永远失败（测补不齐）。
    """

    def __init__(self, fail_paths=(), fail_times=99, fail_forever=()):
        self.fail_paths = set(fail_paths)
        self.fail_forever = set(fail_forever)
        self.fail_times = fail_times
        self.calls = []

    def reply(self, wire):
        # 只在 **user 消息** 里找路径：system 提示词里也有
        # 「===PATH: <requested path>===」这个模板（materialize.py SYSTEM），
        # 全局搜会匹配到模板而不是本次真正要的路径。
        text = '\n'.join(m.get('content', '') for m in wire if m.get('role') == 'user')
        hit = PATH_RE.search(text)
        path = hit.group(1) if hit else 'pkg/SKILL.md'
        self.calls.append(path)
        if path in self.fail_forever:
            return {'finish_reason': 'stop', 'truncated': False,
                    'text': '===PATH: %s===\n{ 坏内容\n===END===' % path}
        if path in self.fail_paths and self.fail_times > 0:
            self.fail_times -= 1
            # 故意给错路径 → 触发「路径错钉」判定 → 该文件本轮失败
            return {'finish_reason': 'stop', 'truncated': False,
                    'text': '===PATH: 别的文件===\n坏内容\n===END==='}
        body = GOOD.get(path, '# %s\n' % path)
        return {'finish_reason': 'stop', 'truncated': False,
                'text': '===PATH: %s===\n%s===END===' % (path, body)}


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.orig = M.chat_complete
        self.model = None

    def tearDown(self):
        M.chat_complete = self.orig
        self.tmp.cleanup()

    def _run(self, model, **kw):
        self.model = model

        def fake_chat(wire, **_kwargs):
            return model.reply(wire)
        M.chat_complete = fake_chat
        try:
            return materialize_candidate(
                make_result(), 'A', self.dir,
                endpoint='http://127.0.0.1:1/v1/chat/completions',
                model='fake', api_key='k', timeout=5, **kw)
        finally:
            M.chat_complete = self.orig

    # ① 全齐 → 完整性通过，且期望清单含 selftest.py
    def test_complete_package_passes_integrity(self):
        rep = self._run(FakeModel())
        self.assertTrue(rep['integrity_ok'], rep.get('artifacts_missing'))
        self.assertEqual(rep['artifacts_missing'], [])
        self.assertEqual(sorted(rep['artifacts_expected']),
                         sorted(PLAN_ARTIFACTS + ['selftest.py']))

    # ② 缺一个声明产物 → 补齐回路把它补上 → 最终完整、文件真的落盘
    def test_missing_artifact_is_refilled(self):
        # fail_times=3：首次生成阶段会试 3 次（retries=2），3 次都失败才算「缺」，
        # 补齐回路才有活干。少于 3 次会在首次生成阶段就自愈，测不到补齐回路。
        model = FakeModel(fail_paths=['pkg/schemas/ledger.json'], fail_times=3)
        rep = self._run(model)
        self.assertTrue(rep['integrity_ok'],
                        '补齐回路应把缺失产物补上：%s' % rep.get('artifacts_missing'))
        self.assertEqual(rep['artifacts_missing'], [])
        self.assertTrue((self.dir / 'pkg/schemas/ledger.json').is_file())
        self.assertTrue(rep['fill_rounds'], '补齐回路应留下记录')
        self.assertIn('pkg/schemas/ledger.json', rep['fill_rounds'][0]['want'])

    # ③ 补不齐 → 如实报缺，且不许说「可运行」
    def test_unrefillable_reports_missing_truthfully(self):
        model = FakeModel(fail_forever=['pkg/schemas/ledger.json'])
        rep = self._run(model, fill_rounds=1)
        self.assertFalse(rep['integrity_ok'])
        self.assertIn('pkg/schemas/ledger.json', rep['artifacts_missing'])
        self.assertFalse(rep.get('runnable'), '缺产物却报可运行 = 假成功')

    # ④ 缺 selftest.py 也算不完整（它是自检入口，缺了就没有逐项 CHECK）
    def test_missing_selftest_is_not_complete(self):
        model = FakeModel(fail_forever=['selftest.py'])
        rep = self._run(model, fill_rounds=1)
        self.assertFalse(rep['integrity_ok'])
        self.assertIn('selftest.py', rep['artifacts_missing'])
        self.assertIsNone(rep['selftest']['exit_code'])

    # ⑤ 判定口径唯一：交付不全 → failed；完整 → completed
    def test_verdict_is_shared_by_server_and_tests(self):
        status, error = materialize_verdict({
            'integrity_ok': False,
            'artifacts_missing': ['pkg/schemas/ledger.json', 'selftest.py'],
        })
        self.assertEqual(status, 'failed')
        self.assertIn('交付不全', error)
        self.assertIn('pkg/schemas/ledger.json', error)
        self.assertIn('selftest.py', error)
        status, error = materialize_verdict({'integrity_ok': True,
                                              'artifacts_missing': []})
        self.assertEqual(status, 'completed')
        self.assertIsNone(error)

    # ⑥ 端到端：补齐后包真的跑得起来（selftest 真执行、退出码 0）
    def test_refilled_package_actually_runs(self):
        model = FakeModel(fail_paths=['selftest.py'], fail_times=1)
        rep = self._run(model)
        self.assertTrue(rep['integrity_ok'], rep.get('artifacts_missing'))
        self.assertEqual(rep['selftest']['exit_code'], 0)
        self.assertTrue(rep['runnable'])
        self.assertEqual(rep['selftest']['checks'][0]['name'], 'demo')


if __name__ == '__main__':
    unittest.main(verbosity=2)
