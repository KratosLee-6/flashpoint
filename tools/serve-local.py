"""在本仓库根目录启动本机融合服务（供真实验收脚本使用）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.fusion.server import main  # noqa: E402

if __name__ == '__main__':
    main()
