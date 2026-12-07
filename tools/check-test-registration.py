#!/usr/bin/env python3
"""磁盘上的 `test_*.py` 必须全部登记进 CI，否则它们**从来没在 CI 跑过**。

2026-10-01 查出：`test_contract_diag` 与 `test_evidence_reanchor` 两个模块从未被
`.github/workflows/app.yml` 的 unittest 那一行登记——其中后者是证据重锚定管道层的
6 条单测，也就是说**那道管道的单测一次都没在 CI 执行过**。这类漏登记不会报错，
只会让人误以为「有测试 = 跑过」，所以固化成常驻守卫。

    python tools/check-test-registration.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / '.github' / 'workflows' / 'app.yml'


def main() -> int:
    disk = sorted(p.stem for p in (ROOT / 'app' / 'fusion').glob('test_*.py'))
    if not disk:
        print('找不到任何 app/fusion/test_*.py')
        return 1
    text = WORKFLOW.read_text(encoding='utf-8')
    registered = set(re.findall(r'app\.fusion\.(test_\w+)', text))

    missing = [name for name in disk if name not in registered]
    ghost = [name for name in sorted(registered) if name not in disk]

    if missing:
        print('以下测试模块存在但**未登记进 CI**，它们从未在 CI 跑过：')
        for name in missing:
            print(f'  app/fusion/{name}.py')
        print('请把它们加进 .github/workflows/app.yml 的 `python -m unittest ...` 那一行。')
    if ghost:
        print('以下模块被 CI 引用但磁盘上不存在：')
        for name in ghost:
            print(f'  app/fusion/{name}.py')
    if missing or ghost:
        return 1
    print(f'{len(disk)} 个测试模块与 CI 登记一致。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
