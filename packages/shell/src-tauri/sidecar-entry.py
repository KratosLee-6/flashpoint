"""Sidecar 入口：Tauri externalBin 用。启动 app.fusion.server 本机服务。

用法：flashpoint-fusion.exe server --port 4178
（服务本体与 python -m app.fusion.server 完全同源，仅换了启动入口。）
"""
import sys
from pathlib import Path

# PyInstaller 打包时 app 包不作为可 import 包暴露，需把仓库 app/ 目录加进 path；
# 打包后该目录不存在也没关系——模块已冻结进 exe。
_REPO_APP = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent)) / 'app'
if _REPO_APP.is_dir():
    sys.path.insert(0, str(_REPO_APP.parent))

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')


def main() -> int:
    # 资源目录由 Tauri 壳通过 FLASHPOINT_APP_ASSETS 注入（未设时回退源码路径，供开发）。
    from app.fusion.server import main as server_main
    return server_main()


if __name__ == '__main__':
    raise SystemExit(main())
