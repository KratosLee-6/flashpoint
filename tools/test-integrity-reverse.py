"""反向验证：逐个拆掉完整性闸的每个零件，确认对应测试会变红。

    python tools/test-integrity-reverse.py

**「测试全绿」不等于「测试在守东西」**——必须把被测逻辑拆掉看它红。
2026-10-21 补完整性闸时按这条做的。

拆法（每个都单独跑一次，跑完还原）：

1. 拆掉补齐回路（`fill_rounds` 恒 0）→ 第 2、6 条应变红
2. 从 `required` 里去掉 `selftest.py` → 第 4 条应变红
3. 让 `materialize_verdict` 永远 `completed` → 第 5 条应变红
4. 让 `runnable` 只看 selftest 退出码 → 第 3 条应变红
5. 让 `integrity_ok` 永远 True → 第 3 条应变红
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
TEST = ROOT / 'tools' / 'test-materialize-integrity.py'
MAT = ROOT / 'app' / 'fusion' / 'materialize.py'

MUTATIONS = [
    ('拆掉补齐回路（fill_rounds 恒 0）',
     MAT,
     "while missing and len(fill) < max(0, fill_rounds):",
     "while False and missing and len(fill) < max(0, fill_rounds):"),
    ('required 去掉 selftest.py',
     MAT,
     "required = set(allowed) | {'selftest.py'}",
     "required = set(allowed)"),
    ('materialize_verdict 永远 completed',
     MAT,
     "if report.get('integrity_ok') is False:",
     "if False:"),
    ('runnable 只看 selftest 退出码',
     MAT,
     "report['runnable'] = run['exit_code'] == 0 and report['integrity_ok']",
     "report['runnable'] = run['exit_code'] == 0"),
    ('integrity_ok 永远 True',
     MAT,
     "'integrity_ok': not missing,",
     "'integrity_ok': True,"),
]


def run_tests() -> tuple:
    proc = subprocess.run([sys.executable, str(TEST)], capture_output=True,
                          text=True, encoding='utf-8', errors='replace', timeout=300)
    out = proc.stdout + proc.stderr
    failed = re.findall(r'^(?:FAIL|ERROR): (\w+)', out, re.M)
    return proc.returncode, failed


def main():
    backup = MAT.read_text(encoding='utf-8')
    base_code, base_failed = run_tests()
    print('基线：exit=%s 失败=%s' % (base_code, base_failed or '无'))
    if base_code != 0:
        print('!! 基线就不绿，先修测试再谈反向验证')
        return 1

    problems = []
    for name, path, old, new in MUTATIONS:
        if old not in backup:
            problems.append('★ %s：找不到待替换片段（%r）——反向验证没生效，'
                            '说明测试没在守这条规则' % (name, old[:48]))
            continue
        path.write_text(backup.replace(old, new, 1), encoding='utf-8')
        try:
            code, failed = run_tests()
        finally:
            path.write_text(backup, encoding='utf-8')
        if code == 0:
            problems.append('★ %s：拆掉后测试**仍然全绿**——这条测试没在守它' % name)
        else:
            print('✓ %-36s 拆掉后变红：%s' % (name, ', '.join(failed[:6]) or '有失败'))

    # 还原确认
    code, _ = run_tests()
    if code != 0:
        problems.append('★ 还原后仍然不绿——文件没还原干净')

    print()
    if problems:
        for p in problems:
            print(p)
        return 1
    print('反向验证全部通过：5 个零件逐个拆掉，5 组测试都真的会红。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
