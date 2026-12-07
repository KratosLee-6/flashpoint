# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec：把 app/fusion 本机服务打成独立 sidecar 可执行文件。

产物：flashpoint-fusion.exe（单文件，含 Python 运行时，纯标准库服务零三方依赖）。
由 Tauri 壳作为 sidecar 拉起（externalBin），安装即用，用户无感。

入口为 sidecar-entry.py（绝对导入 app.fusion.server——不能用 app/__main__.py，
其相对导入在 PyInstaller 冻结环境会崩：attempted relative import with no known parent package）。

    pyinstaller shell-fusion.spec
"""
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parents[2]          # packages/shell/src-tauri -> repo root
FUSION = ROOT / 'app' / 'fusion'
ENTRY = Path(SPECPATH) / 'sidecar-entry.py'

a = Analysis(
    [str(ENTRY)],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[],
    hiddenimports=[
        'app',
        'app.fusion',
        'app.fusion.server',
        'app.fusion.engine',
        'app.fusion.directions',
        'app.fusion.capability',
        'app.fusion.contract',
        'app.fusion.context',
        'app.fusion.packages',
        'app.fusion.deliverables',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'matplotlib', 'numpy', 'PIL', 'pytest', 'setuptools'],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='flashpoint-fusion',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,                # sidecar 需要管道输出健康状态
    disable_windowed_traceback=False,
    argv_emulation=False,
)
