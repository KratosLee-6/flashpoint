"""compare-arms 的守卫自检：故意把 A 臂后缀写成**切片**，守卫必须硬失败。

    python tools/_probe-compare-guard.py

「守卫写了但从没响过」等于没有守卫。所以这里制造一次真实的
拿错文件（和 2026-10-05 那次同一个错），确认脚本会拒判而不是
拿着一堆切片输出一张看起来很正常的表。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / 'tools' / 'compare-arms.py'
FULL = "('A 裸 JSON', 'fulltext-n16', '.full.txt')"
EXCERPT = "('A 裸 JSON', 'fulltext-n16', '.txt')"


def main() -> int:
    original = TARGET.read_text(encoding='utf-8')
    if FULL not in original:
        print('没找到 A 臂的配置行，先确认脚本是不是被改过')
        return 1
    try:
        TARGET.write_text(original.replace(FULL, EXCERPT, 1), encoding='utf-8')
        r = subprocess.run([sys.executable, str(TARGET)],
                           cwd=ROOT, capture_output=True,
                           # ⚠️ 不给 encoding 时子进程输出按本机 GBK 解码，
                           #    而目标脚本 reconfigure 成 utf-8 输出中文 → 直接崩。
                           #    第一版就是这么炸的，崩在探针而不是守卫上。
                           encoding='utf-8', errors='replace')
        out = (r.stdout or '') + (r.stderr or '')
        fired = '守卫触发' in out
        print('拿错文件后 rc=%d，守卫%s触发' % (r.returncode,
                                          '**已**' if fired else '**没**'))
        if fired:
            print('  ' + [ln for ln in out.splitlines() if '守卫触发' in ln][0].strip())
        return 0 if fired else 1
    finally:
        TARGET.write_text(original, encoding='utf-8')


if __name__ == '__main__':
    raise SystemExit(main())
