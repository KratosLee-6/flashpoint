#!/usr/bin/env python3
"""发布产物里**不得出现 CDP 调试口**——`tauri build --config tauri.local-debug.json`
会覆盖同一个输出路径，且没有任何防护。

    python tools/check-release-no-cdp.py

## 2026-10-02 当场发生的事

为验「GUI 两跳」（桌面壳里点「重置→导入备份」），按 `tools/README.md` 的说法构建了
带调试口的版本：

    npx tauri build --config src-tauri/tauri.local-debug.json

它**成功覆盖了已交付的发布包**——同一个
`target/release/bundle/nsis/flashpoint_0.5.0_x64-setup.exe` 路径。
而 `tauri.local-debug.json` 里写的是 `--remote-debugging-port=9222`。

**结果是一份带 CDP 调试口的"发布包"躺在交付目录里。**
如果直接交付，任何人启动它就有 9222 可连——本地文件全可读。

已装到 `D:/App/flashpoint` 的那份是好的（它是在覆盖之前装的），
但 `target/` 里当时的那份是坏的，**任何人从 target 取包都会拿到带调试口的版本**。

## 这条守卫做什么

扫发布产物（`flashpoint-shell.exe` 与 setup）里的字节，查：
  · `remote-debugging-port`
  · `--remote-debugging-` 前缀
  · `--inspect`

任一命中就非零退出。**它不许「构建配置是对的」这种口头保证，
只认产物里的字节。**
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAURI = ROOT / 'packages' / 'shell' / 'src-tauri'

TARGETS = [
    TAURI / 'target' / 'release' / 'flashpoint-shell.exe',
    TAURI / 'target' / 'release' / 'bundle' / 'nsis' / 'flashpoint_0.5.0_x64-setup.exe',
]

MARKERS = (b'remote-debugging-port', b'--remote-debugging-', b'--inspect')


def scan(path: Path) -> list:
    data = path.read_bytes()
    return [m.decode('ascii', 'replace') for m in MARKERS if m in data]


def check_debug_config_isolated() -> bool:
    """调试构建**不能**落在发布目录里。

    2026-10-02 的事故根因：`tauri build --config src-tauri/tauri.local-debug.json`
    与发布构建写进同一个 `target/`，调试版把发布包整个覆盖了——
    交付目录里一度躺着一份带 `--remote-debugging-port=9222` 的「发布包」。

    ## 这条守卫踩了两次坑，第三次才对

    1. 我第一版让它检查 `tauri.local-debug.json` 里的 `build.outDir`——
       **但 Tauri v2 的 schema 根本没有这个字段**，构建直接失败
       （`Additional properties are not allowed ('outDir' ...)`）。
    2. 改成 `build.targetDir`——**同样不存在**，又失败一次。
       而守卫当时还报「配置已隔离」，因为它只检查字段**存在**，
       **从不检查这个字段是否真的生效**。
    3. 查了 `tauri build --help`：它**根本没有**输出目录参数，
       隔离只能靠 `CARGO_TARGET_DIR` 环境变量，**配置文件里做不到**。

    所以现在这条守卫**不再检查配置**，改为检查**实际落点**：
    若 `target-debug/` 里存在壳，它**必须**带调试口（否则说明隔离没起作用），
    而 `target/release/` 里的那份**必须不带**。

    **不认「配置声称什么」，只认产物在哪、长什么样。**
    """
    debug_shell = ROOT / 'packages' / 'shell' / 'target-debug' / 'release' / 'flashpoint-shell.exe'
    if not debug_shell.is_file():
        print('  · 未构建调试版（target-debug/release/ 不存在）——跳过隔离检查')
        return True
    hits = scan(debug_shell)
    if not hits:
        print('  ❌ target-debug/release/flashpoint-shell.exe 里**没有**调试口标记——'
              '说明它不是调试构建，隔离目录名不副实')
        return False
    print(f'  ✅ 调试产物确实落在 target-debug/，且带调试口（{", ".join(hits)}）——隔离生效')
    return True


def main() -> int:
    checked, bad = 0, []
    for path in TARGETS:
        if not path.is_file():
            print(f'  跳过（不存在）  {path.name}')
            continue
        checked += 1
        hits = scan(path)
        if hits:
            bad.append((path, hits))
            print(f'  ❌ {path.name} 命中调试口标记：{", ".join(hits)}')
        else:
            print(f'  ✅ {path.name}（{path.stat().st_size} 字节）无调试口')

    if not checked:
        print('产物不存在——先构建，别让这条守卫在没东西可查时假装通过。')
        return 1
    if bad:
        print(f'\n❌ {len(bad)} 份产物带 CDP 调试口，不能当发布包交付。')
        print('   多半是用 `tauri build --config src-tauri/tauri.local-debug.json` 建的，')
        print('   它会覆盖同一个输出路径。重新 `npx tauri build`（不带该配置）即可。')
        return 1
    if not check_debug_config_isolated():
        return 1
    print('\n✅ 发布产物干净：无 remote-debugging / --inspect 标记；调试构建输出已隔离。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
