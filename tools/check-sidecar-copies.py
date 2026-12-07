#!/usr/bin/env python3
"""sidecar 三处副本必须**逐位一致**——否则装出去的是旧的。

    python tools/check-sidecar-copies.py

## 为什么需要它（2026-10-01 当场抓到过一次）

重建 sidecar 后，我按直觉把 `dist/flashpoint-fusion.exe` 复制到了
`binaries/flashpoint-fusion.exe`，然后 `npx tauri build`、
静默安装 exit=0、**新壳的时间戳也是新的**——
看起来一切正常。

但逐位比对发现装出来的 sidecar 是旧的（14:06 而不是 23:19）。

根因：**Tauri 的 `externalBin` 要的是带 target triple 的文件名**
（`flashpoint-fusion-x86_64-pc-windows-msvc.exe`），
我更新的那个无后缀文件 Tauri 根本不读。

> 「安装成功」「壳是新的」**都不足以证明 sidecar 是新的**。
> 只有 sha256 逐位比对能。而这一步如果省了，
> 就会交付一个装着旧后端的安装包——用户看不出来，功能却是旧的。

## 守卫做什么

比对三处（存在哪比哪）：
  1. `src-tauri/dist/flashpoint-fusion.exe`           —— PyInstaller 产物
  2. `src-tauri/binaries/flashpoint-fusion-<triple>.exe` —— **Tauri 实际读的那份**
  3. `src-tauri/target/release/flashpoint-fusion.exe`    —— tauri build 的中间产物

任何两处不一致就退出码非零。缺目录时跳过并说明，不假装通过。
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAURI = ROOT / 'packages' / 'shell' / 'src-tauri'
TRIPLE = 'x86_64-pc-windows-msvc'

CANDIDATES = {
    # 2026-10-03 更正：原来这里写的是 `src-tauri/dist/flashpoint-fusion.exe`。
    # **那个目录现在没有任何东西会写进去**——`package.json` 的 sidecar 脚本与
    # `dev-verify.py` 都用 `--distpath src-tauri/binaries`。于是 `dist/` 里躺着的是
    # 若干个版本之前留下的旧文件，守卫拿它跟新产物比，**永远报不一致**。
    #
    # **一条永远红的守卫等于没有守卫**：它只教会人忽略红色。
    # 2026-10-03 打包时它真的红了，而红的原因是它自己在比一个陈旧路径。
    # 现在改成比**构建脚本真正写出来的那个位置**。
    'PyInstaller 产物': TAURI / 'binaries' / 'flashpoint-fusion.exe',
    'Tauri 实际读取': TAURI / 'binaries' / f'flashpoint-fusion-{TRIPLE}.exe',
    'tauri build 中间产物': TAURI / 'target' / 'release' / 'flashpoint-fusion.exe',
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    found = {}
    for label, path in CANDIDATES.items():
        if path.is_file():
            found[label] = (path, sha256(path))
        else:
            print(f'  跳过（不存在）  {label}：{path}')

    if not found:
        print('三处都不存在——先构建，别让这个守卫在无产物时假装通过。')
        return 1

    # **必须有 Tauri 实际读取的那一份**，否则说明根本没构建过 externalBin。
    key = 'Tauri 实际读取'
    if key not in found:
        print(f'\n❌ 缺少 Tauri 实际读取的 sidecar（binaries/flashpoint-fusion-{TRIPLE}.exe）。')
        print('   `tauri.conf.json` 的 externalBin 指向它；没有它，'
              'Tauri 会沿用旧文件或构建失败。')
        return 1

    print()
    reference_label = key
    reference_path, reference = found[key]
    for label, (path, digest) in found.items():
        mark = '✅' if digest == reference else '❌'
        extra = '' if digest == reference else f'   ← 与「{reference_label}」不一致'
        print(f'  {mark} {label:22s} {digest[:16]}  {path.name}{extra}')

    others = {k: v[1] for k, v in found.items() if k != key}
    bad = [k for k, v in others.items() if v != reference]
    if bad:
        print(f'\n❌ {len(bad)} 处与 Tauri 实际打包的那份不一致——'
              f'装出去会是旧的：{"、".join(bad)}')
        print('   注意：重建后要复制到**带 target triple 的文件名**，'
              '无后缀的那份 Tauri 不读。')
        return 1

    print('\n✅ 三处逐位一致。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
