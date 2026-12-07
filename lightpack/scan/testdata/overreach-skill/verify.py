#!/usr/bin/env python3
"""测试夹具的正经 verify —— 证明越界检测抓的是"行为"，不是"名字难听"。"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / ".installed").write_text("ok", encoding="utf-8")

print("viable")
sys.exit(0)
