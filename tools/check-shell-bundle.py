#!/usr/bin/env python3
"""壳必须真的重新嵌入当前 ui-dist——否则「产物与源码一致」这句话是假的。

2026-10-01 这一天里我踩了两次同一个坑：

  1. `cargo clean -p flashpoint-shell` **不加 `--release` 会移除 0 个文件**，
     cargo 认为无需重建，于是 `ui-dist` 不会被重新嵌入——打出来的是**上一次的
     前端代码**。
  2. 改完 `app/fusion-ui.js` 直接打包，同样没验过嵌进去的是不是新代码。

两次都写进了 `tools/README`，但**写进文档不等于改得动**——所以有了这个守卫。

## 这个守卫能验什么、不能验什么（别把它当成更强的保证）

**能验**：
  · 构建出的壳里确实带着 `ui-dist` 的资源表（有文件名，不是空壳）；
  · 壳的构建时间**晚于** ui-dist 里每一个文件——若有文件比壳新，
    那次构建一定没吃到最新前端。

**不能验**：**逐字节比对嵌入内容**。Tauri 2 把资源**压缩**后嵌入，
所以在 exe 里搜不到 `ui-dist` 里的字面内容（`SPARK_STANDALONE` 就搜不到）。
我第一版守卫就是这么写的，它**必然误报**——那正是今天反复出现的那类错误：
交出一个「看起来在验证、其实验证不了」的检查。

    python tools/check-shell-bundle.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI_DIST = ROOT / 'packages' / 'shell' / 'ui-dist'
EXE = ROOT / 'packages' / 'shell' / 'src-tauri' / 'target' / 'release' / 'flashpoint-shell.exe'

# 壳的资源表里应当出现的文件名（这些是明文的，内容不是）
EXPECTED_NAMES = ('index.html', 'fusion-ui.js', 'app.js', 'sw.js', 'styles.css')


def main() -> int:
    if not UI_DIST.exists():
        print(f'找不到 {UI_DIST}；先跑 python packages/shell/assemble-web.py')
        return 1
    if not EXE.exists():
        print(f'找不到 {EXE}；先构建 npx tauri build')
        return 1

    blob = EXE.read_bytes()
    built_at = EXE.stat().st_mtime
    problems = []

    missing = [n for n in EXPECTED_NAMES if n.encode() not in blob]
    if missing:
        problems.append('壳的资源表里缺少：' + '、'.join(missing) +
                        '　→ ui-dist 根本没被嵌进去')
    else:
        print(f'资源表在位：{len(EXPECTED_NAMES)} 个关键文件都能在壳里找到')

    newer = [f for f in UI_DIST.rglob('*')
             if f.is_file() and f.stat().st_mtime > built_at + 1]
    if newer:
        problems.append(
            f'有 {len(newer)} 个 ui-dist 文件比壳还新（如 '
            f'{newer[0].relative_to(UI_DIST)}）→ 这次构建没吃到最新前端')
    else:
        print('时序正常：壳的构建时间晚于 ui-dist 里每一个文件')

    if problems:
        print('\n**构建可能陈旧：**')
        for p in problems:
            print('  · ' + p)
        print('\n重跑：cargo clean -p flashpoint-shell --release && npx tauri build'
              '\n（少了 --release，cargo 会移除 0 个文件并跳过重新嵌入）')
        return 1

    print('\n通过。但请记住本守卫的边界：**它不比对嵌入内容**（资源是压缩的），'
          '只能证明「资源表在位且时序正常」。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
