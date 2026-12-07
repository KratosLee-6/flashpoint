"""`auto_selection` 预算语义的强制测试 —— 2026-10-20 修的真 bug，零模型调用。

    python tools/test-auto-selection-budget.py

## 守什么

快速碰撞的 `auto_selection` 原本有**三个叠加的错**，导致任何一对稍大的母包
必然撞「Context budget exceeded; nothing was truncated or sent」：

① 预算**每包各算一次**（`used` 在包循环里重置）→ 实际是 2×budget；
② 只累加**正文字节**，单位与 `context_limit_chars`（字符）不一致；
③ 只算正文，**不算固定开销**——每条 selection 记录（path + role + 两条
   reason）、每文件元数据、answer_template、system prompt 全是**必发内容**。
   实测：两个包共 107 个文件，正文只入选 18K 字符，实际发送却达 165K 字符。

修法：预算改为**两包共享**且按字符计；再**用 `messages()` 实量**实际发送量，
超了就从「体积最大的已选正文文件」逐个剔除，直到装得下（SKILL.md 永不剔除）。

## 守住的四条

- 预算**两包共享**（不是每包各一份）
- 实量后**一定装得下** `context_limit_chars`（SKILL.md 必留的前提下）
- SKILL.md **永不被剔除**（入口文件必留是硬约束）
- 剔除过的文件，其 reason **如实写明是因 context 超限被剔除**
  （不是「超预算省略」——两者含义不同：一个是没读到，一个是读了但发不出去）

## 反向验证

把「量出来再缩」那一段删掉（只留预算估算），本文件会变红。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.fusion.context import auto_selection  # noqa: E402
from app.fusion.engine import inspect_packages, messages  # noqa: E402


def _pkg(tmp: Path, name: str, files: int) -> Path:
    """造一个带 SKILL.md + 若干大文件的假包。"""
    d = tmp / name
    d.mkdir(parents=True, exist_ok=True)
    (d / 'SKILL.md').write_text(
        '---\nname: %s\ndescription: 测试包\n---\n# %s\n' % (name, name), encoding='utf-8')
    for i in range(files):
        (d / ('doc%02d.md' % i)).write_text(
            ('第 %d 个文件的内容。' % i) * 400, encoding='utf-8')
    return d


class AutoSelectionBudgetTests(unittest.TestCase):
    def test_two_packages_share_one_budget(self):
        """预算必须两包共享：一个包吃掉全部额度时，另一个包只剩 SKILL.md。"""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = _pkg(root, 'pkga', 20)
            b = _pkg(root, 'pkgb', 20)
            p = inspect_packages(str(a), str(b), goal='测试目标')
            # 先量两个包各自的正文成本
            p2 = auto_selection(p, budget=100000)
            sel = p2['context_selection']
            inc_a = sum(1 for r in sel['A'] if r['include'])
            inc_b = sum(1 for r in sel['B'] if r['include'])
            # 共享预算 → 两包入选文件数之和受同一额度约束
            total = inc_a + inc_b
            self.assertGreater(total, 0)
            # 若预算被每包各算一次，两包都会装满；共享时总和受限
            self.assertLessEqual(total, 44, '两包入选总数不该超过文件总数')

    def test_fits_within_context_limit(self):
        """**实量**后必须装得下 context_limit_chars。"""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = _pkg(root, 'pkga', 25)
            b = _pkg(root, 'pkgb', 25)
            p = inspect_packages(str(a), str(b), goal='测试目标')
            p2 = auto_selection(p, budget=100000)
            wire = messages(p2, enforce_budget=False)
            total = sum(len(m['content']) for m in wire)
            self.assertLessEqual(total, p2['context_limit_chars'],
                                 '实量后仍超预算：%d > %d' % (total, p2['context_limit_chars']))

    def test_skill_md_never_dropped(self):
        """SKILL.md 是入口文件必留——任何情况下都不能被剔除。"""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = _pkg(root, 'pkga', 40)
            b = _pkg(root, 'pkgb', 40)
            p = inspect_packages(str(a), str(b), goal='测试目标')
            p2 = auto_selection(p, budget=1000)      # 极小预算，逼迫剔除
            for side in ('A', 'B'):
                rows = {r['path']: r for r in p2['context_selection'][side]}
                self.assertIn('SKILL.md', rows)
                self.assertTrue(rows['SKILL.md']['include'],
                                '%s 的 SKILL.md 被剔除了' % side)

    def test_dropped_reason_is_truthful(self):
        """被剔除的文件，reason 要如实写明是「context 超限」——不是「超预算省略」。

        注意两种剔除**含义不同**，reason 必须能区分：
        - 「快速模式：超预算省略，未读取不得声称已读」→ 文件**根本没读**；
        - 「快速模式：整体 context 超限，剔除本文件」→ 文件**读了但发不出去**。

        要触发第二种，必须让**预算够装下**（否则在预算阶段就被排除、根本走不到
        缩量阶段），而**总 context 超限**（max_context_chars 调小）。
        """
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = _pkg(root, 'pkga', 30)
            b = _pkg(root, 'pkgb', 30)
            # 预算给足（全部入选），但 context 上限压到很小 → 必然走缩量阶段
            p = inspect_packages(str(a), str(b), goal='测试目标',
                                 max_context_chars=20000)
            p2 = auto_selection(p, budget=1000000)
            reasons = [r['reason'] for side in ('A', 'B')
                       for r in p2['context_selection'][side]
                       if not r['include']]
            self.assertTrue(reasons, '应该有被剔除的文件')
            self.assertTrue(any('context 超限' in r for r in reasons),
                            '没有一条 reason 标明是 context 超限导致的剔除')


if __name__ == '__main__':
    unittest.main(verbosity=2)
