#!/usr/bin/env python3
"""真正用起来：给一幅画打分。

先按 .envmap.json 把用户自己的环境变量名对上引擎要的 ANTHROPIC_*，再调引擎。
**密钥只从环境变量读，绝不落盘。**

    python run.py 画.jpg 8
"""
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "payload"))


def apply_envmap():
    f = HERE / ".envmap.json"
    if not f.is_file():
        return
    try:
        em = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return
    for canonical, src in em.items():
        if src.startswith("__DEFAULT__:"):
            os.environ.setdefault(canonical, src.split(":", 1)[1])
        elif os.environ.get(src) and not os.environ.get(canonical):
            os.environ[canonical] = os.environ[src]


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    img = Path(sys.argv[1])
    age = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    if not img.is_file():
        print(f"找不到图片：{img}")
        return 2

    apply_envmap()
    model = os.environ.get("ANTHROPIC_MODEL", "(未设)")
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("没有可用的 API key —— 先配好再跑（见 manifest.json 的 credentials）")
        return 2

    import evaluator
    print(f"评测 {img.name} · {age} 岁 · 模型 {model}")
    r = evaluator.evaluate(str(img), age)

    if r.get("fallback"):
        print("❌ 两条通道都失败，引擎回了占位结果 —— 不给分（避免把失败当'画得差'）")
        return 1

    print(f"\n年龄段：{r.get('age_range')}")
    for d in ["审美感知", "艺术表现", "创意实践", "文化理解"]:
        v = r.get(d) or {}
        if isinstance(v, dict):
            print(f"  {d}：{v.get('score')}  {v.get('comment', '')}")
        else:
            print(f"  {d}：{v}")
    print(f"\n总结：{r.get('summary', '')}")
    for h in (r.get("highlights") or []):
        print(f"  · 亮点 {h}")
    for s in (r.get("suggestions") or []):
        print(f"  · 建议 {s}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
