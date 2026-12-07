"""变异验证：故意破坏 `completeness.classify`，确认测试**会变红**。

    python tools/mutate-completeness.py

「全过」不是证据，「在坏代码上变红」才是。
本脚本改坏实现 → 跑 `test_completeness.py` → 要求指定测试变红 →
还原并复跑 → 要求全绿。变异没生效必须硬失败，不许静默记成 MISSED。

## 第一版踩过的坑（同类，记在这里）

「去掉 from_end 判据」那条最初写成只改
`verdict = 'incomplete_mid_document'` → `verdict = 'incomplete_at_tail'`。
脚本报 MISSED，看着像门禁瞎了。**真相是那条变异不制造缺陷**——
它只是改了标签，而门禁里有两条用例各自钉住了这两个标签，
其中一条正好在断言 `incomplete_mid_document`，所以它**立刻红了**，
脚本报的是「红错地方」而不是 MISSED。结论仍然正确（门禁是好的），
但如果照字面读成 MISSED 就会误判。

**判据**：MISSED / 红错地方 这两种结论含义完全不同，
每一条都要先问「是我的变异没制造缺陷，还是门禁真的瞎了」。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / 'app' / 'fusion' / 'completeness.py'
TESTS = 'app/fusion/test_completeness.py'

MUTATIONS = [
    ('from_end 判据反转（>阈值 判成尾部）',
     "        if from_end > MID_DOC_TAIL:",
     "        if from_end < MID_DOC_TAIL:",
     'test_mid_document_desync_is_its_own_verdict'),

    ('从阈值改成 0（两类永远合并）',
     "MID_DOC_TAIL = 2000",
     "MID_DOC_TAIL = 0",
     # 抓它的是**小但非零**那一侧，不是中段那一侧：
     # 夹具的 from_end 是 0 和 6008 时，任何阈值分类都一样，验不到阈值本身。
     # 真实数据里 from_end 有 2 和 3（r03/r05），所以必须钉住「小尾巴」这一档。
     'test_small_positive_tail_still_counts_as_tail'),

    ('Extra data 混进 incomplete（丢掉独立判据）',
     "        if TRAILING_JUNK_MSG in exc.msg:\n"
     "            # 合法 JSON 后面跟了一截废话——**不是不完整**，别混进 incomplete\n"
     "            return Verdict('trailing_junk', False, exc.msg, from_end, (), ())",
     "        if False:\n            pass",
     'test_trailing_junk_is_not_incompleteness'),

    ('缺项不报（数量不够也说 complete）',
     "    elif short:\n        verdict = 'incomplete_too_few_items'",
     "    elif short:\n        verdict = 'complete'",
     'test_valid_json_but_too_few_items'),

    ('顶层数组类型不对也当有（不做 missing 判定）',
     "        if not isinstance(got, list):\n            missing.append(name)",
     "        if False:\n            missing.append(name)",
     'test_valid_json_but_missing_section'),

    ('围栏不剥（unfence 被绕过）',
     "    from .engine import unfence\n    text = unfence(raw)",
     "    from .engine import unfence\n    text = raw",
     'test_fence_is_stripped_before_measuring'),
]


def run_tests():
    r = subprocess.run([sys.executable, '-m', 'pytest', TESTS, '-q',
                        '--no-header', '--tb=no'],
                       cwd=ROOT, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def node_failed(out, node):
    return any(node in ln and 'FAILED' in ln for ln in out.splitlines())


def main() -> int:
    original = TARGET.read_text(encoding='utf-8')
    rc, out = run_tests()
    print('基线（未变异）：rc=%d  %s' % (rc, out.strip().splitlines()[-1]))
    if rc != 0:
        print('**基线就不是绿的，变异验证无从谈起。**')
        return 1

    ok, missed, elsewhere = [], [], []
    for name, before, after, node in MUTATIONS:
        if before not in original:
            print('  !! 变异未生效：找不到原串（%s）' % name)
            missed.append(name + '（变异未生效）')
            continue
        TARGET.write_text(original.replace(before, after, 1), encoding='utf-8')
        try:
            vrc, vout = run_tests()
        finally:
            TARGET.write_text(original, encoding='utf-8')
        if node_failed(vout, node):
            ok.append(name)
            print('  CAUGHT  %-40s %s 变红' % (name, node))
        elif vrc == 0:
            missed.append(name)
            print('  MISSED  %-40s **全绿——门禁瞎了，或变异没制造缺陷**' % name)
        else:
            elsewhere.append(name)
            print('  红错地方 %-38s %s 没红，但别的红了' % (name, node))

    rc, out = run_tests()
    print('\n还原后复跑：rc=%d  %s' % (rc, out.strip().splitlines()[-1]))
    if rc != 0:
        print('**还原后不绿——脚本破坏了源码，必须查。**')
        return 1
    print('抓回 %d / %d' % (len(ok), len(MUTATIONS)))
    if missed:
        print('MISSED：%s' % '、'.join(missed))
    if elsewhere:
        print('红错地方：%s' % '、'.join(elsewhere))
    return 1 if (missed or elsewhere) else 0


if __name__ == '__main__':
    raise SystemExit(main())
