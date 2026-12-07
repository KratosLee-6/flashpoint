#!/usr/bin/env python3
"""组装 Tauri 壳的前端：直接复用已验收的 Web 版完整文件（零重写，零视觉风险）。

    python packages/shell/assemble-web.py

把 app/ 的完整 Web 资产复制到 packages/shell/ui-dist/（tauri.conf 的 frontendDist），
融合 sidecar（flashpoint-fusion.exe）由 Tauri externalBin 随包分发并自动拉起。
"""
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parents[1] / 'app'
UI = HERE / 'ui-dist'

FILES = [
    'index.html', 'styles.css', 'core.js', 'storage.js', 'runtime.js',
    'skills.js', 'app.js', 'fusion-ui.js', 'spark-fx.js', 'seed.js', 'sw.js',
    'manifest.webmanifest', 'icon.svg', 'icon-192.png', 'icon-512.png', 'icon.ico',
]

def main() -> int:
    # Windows 控制台默认 GBK，打印 ✓ 会在复制到一半时抛 UnicodeEncodeError，
    # 留下残缺的 ui-dist（打包出缺文件的桌面包）。先固定 utf-8 再输出。
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    if UI.exists():
        shutil.rmtree(UI)
    UI.mkdir(parents=True)
    for name in FILES:
        src = APP / name
        if not src.exists():
            print(f'⚠ 缺少 {name}（跳过）')
            continue
        shutil.copy2(src, UI / name)
        print(f'  ✓ {name}')
    print(f'ui-dist 就绪：{len(FILES)} 个文件 -> {UI}')
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
