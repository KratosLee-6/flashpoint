#!/usr/bin/env python3
"""桌面壳本地验收：从当前源码重建到「窗口可被驱动」，一条命令跑完。

    python packages/shell/dev-verify.py            # 重建并启动（带 CDP 调试口）
    python packages/shell/dev-verify.py --no-run   # 只重建，不启动
    python packages/shell/dev-verify.py --keep     # 重建并启动，结束后不关闭

为什么需要这个脚本（本轮实测踩到的三个坑，每次都会静默地让你验到旧代码）：

1. `cargo build` **不会**重新嵌入改过的 `ui-dist/`。目录 mtime 不变时 tauri-build 认为
   前端没动，产物仍是旧的 JS。必须 `cargo clean -p flashpoint-shell` 之后重建。
2. PyInstaller 复用 `.pyinstaller-work` 的分析缓存，会打出**没包含新模块**的 sidecar。
   必须 `--clean`，并把 hiddenimports 写全。
3. 桌面壳注册了 service worker，会用旧缓存盖住新代码。**验任何东西之前必须先清
   SW 与 CacheStorage**（tools/cdp-eval.js 里那条 unregister 脚本）。

前端的单文件产物也一并重建，否则 `verify_build` 会因源文件与内联内容不一致而失败。
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SHELL = ROOT / 'packages' / 'shell'
TAURI = SHELL / 'src-tauri'
DEBUG_EXE = TAURI / 'target' / 'debug' / 'flashpoint-shell.exe'
CDP_PORT = 9222


def run(label, args, cwd=None, check=True):
    print(f'\n=== {label}', flush=True)
    result = subprocess.run(args, cwd=str(cwd or ROOT), shell=False)
    if check and result.returncode != 0:
        print(f'✗ {label} 失败（退出码 {result.returncode}）')
        raise SystemExit(result.returncode)
    return result.returncode


def copy_sidecar():
    """sidecar 装到三处：spec 产出、externalBin 用的目标三元组名、以及壳旁边的运行副本。"""
    built = TAURI / 'binaries' / 'flashpoint-fusion.exe'
    for target in (TAURI / 'binaries' / 'flashpoint-fusion-x86_64-pc-windows-msvc.exe', DEBUG_EXE):
        shutil.copy2(built, target)
    return built


def main() -> int:
    parser = argparse.ArgumentParser(description='重建桌面壳并启动，供真实验收')
    parser.add_argument('--no-run', action='store_true', help='只重建，不启动窗口')
    parser.add_argument('--keep', action='store_true', help='结束后保留窗口（默认保留，便于接 CDP）')
    args = parser.parse_args()

    for tool in ('node', 'python'):
        if not shutil.which(tool):
            print(f'✗ 缺少 {tool}')
            return 1
    if not shutil.which('cargo'):
        print('✗ 缺少 cargo（需要 Rust 工具链）')
        return 1

    # 1. 前端单文件产物：壳与离线版共用同一份源
    run('重建单文件离线版（公开通道）', [sys.executable, 'app/build.py', '--public-seed'])
    run('构建自检', [sys.executable, 'app/verify_build.py', '--public'])

    # 2. 壳的前端资源
    run('组装壳的前端资源', [sys.executable, 'packages/shell/assemble-web.py'])

    # 3. 壳本体：必须 clean，否则不重新嵌入上一步的 ui-dist
    run('清理并重建壳（cargo clean -p）', ['cargo', 'clean', '-p', 'flashpoint-shell'], cwd=TAURI)
    run('编译壳', ['cargo', 'build'], cwd=TAURI)

    # 4. sidecar：必须 --clean，否则打不出刚新增的模块
    run('重建融合 sidecar（PyInstaller --clean）',
        [sys.executable, '-m', 'PyInstaller', 'shell-fusion.spec',
         '--distpath', 'binaries', '--workpath', '.pyinstaller-work', '--noconfirm', '--clean'], cwd=TAURI)
    built = copy_sidecar()
    print(f'\nsidecar 已就位：{built}（{built.stat().st_size:,} 字节）')

    # 5. 产物冒烟：桌面壳来源放行（含预检）、陌生来源拒绝
    run('sidecar 冒烟', [sys.executable, 'packages/shell/sidecar-smoke.py', str(built)])

    if args.no_run:
        print('\n✓ 重建完成（未启动窗口）')
        return 0

    # 6. 启动并打开 CDP 口，供 tools/cdp-*.js 驱动真实窗口验收
    env = dict(os.environ, WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=f'--remote-debugging-port={CDP_PORT}')
    process = subprocess.Popen([str(DEBUG_EXE)], env=env)
    print(f'\n✓ 桌面壳已启动 pid={process.pid}，CDP 调试口 {CDP_PORT}')
    print('  验收前先清缓存（SW 会盖住新代码）：')
    print("  node tools/cdp-eval.js \"(async()=>{const r=await navigator.serviceWorker.getRegistrations();"
          "await Promise.all(r.map(x=>x.unregister()));const k=await caches.keys();"
          "await Promise.all(k.map(x=>caches.delete(k)));location.reload();return 'cleared'})()\"")
    print('  截图：node tools/cdp-shot.js "$env:TEMP/shot.png"')
    print('  若 9222 连不上：先结束残留的 msedgewebview2 —— 调试参数对已存在的浏览器进程不生效')
    if not args.keep:
        print('  （窗口保持运行；用 --keep 语义相同，这里不做自动关闭，避免截断正在进行的验收）')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
