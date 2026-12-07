#!/usr/bin/env python3
"""装这一步：检查运行环境 + 建立「凭据映射」。

判定原则：**必需的缺了就直接失败**，别让用户以为装上就能用。

凭据映射是这一步的重点（2026-09-17 实测踩出来的）：
  包里引擎读的是 ANTHROPIC_API_KEY，但用户的 .env 里可能叫 MINIMAX_CN_API_KEY。
  不做映射 → 用户配了 key 也会被判"装不上"。这是"别人装不上"最隐蔽的一种。
  做法：**只记录"该读哪个环境变量名"，绝不把密钥写盘。**
"""
import importlib.util
import json
import os
import platform
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MIN_PY = (3, 10)

# key → 可接受的别名（与 manifest.json 的 credentials 保持一致）
CRED_ALIASES = {
    "ANTHROPIC_API_KEY": ["ANTHROPIC_API_KEY", "MINIMAX_CN_API_KEY",
                          "MINIMAX_API_KEY", "ANTHROPIC_AUTH_TOKEN"],
    "ANTHROPIC_BASE_URL": ["ANTHROPIC_BASE_URL", "MINIMAX_CN_BASE_URL",
                           "MINIMAX_BASE_URL"],
    "ANTHROPIC_MODEL": ["ANTHROPIC_MODEL", "MINIMAX_MODEL"],
}
REQUIRED_FROM_ENV = {"ANTHROPIC_API_KEY"}   # 必须用户自己提供
DEFAULT_MODEL = "__DEFAULT__:MiniMax-M3"    # 有默认值，不算"缺失"

problems, warnings, ok = [], [], []


def check_python():
    v = sys.version_info
    if v[:2] >= MIN_PY:
        ok.append(f"Python {v.major}.{v.minor}.{v.micro} 满足 >= {MIN_PY[0]}.{MIN_PY[1]}")
    else:
        problems.append(f"Python {v.major}.{v.minor} 太旧，需要 >= {MIN_PY[0]}.{MIN_PY[1]}")


def check_module(name, required: bool, why: str):
    if importlib.util.find_spec(name) is not None:
        ok.append(f"依赖 {name} 已就绪")
    elif required:
        problems.append(f"缺依赖 {name}（{why}）→ pip install {name}")
    else:
        warnings.append(f"缺可选依赖 {name}（{why}）→ pip install {name}")


def check_payload():
    eng = HERE / "payload" / "evaluator.py"
    if eng.is_file():
        ok.append(f"评测引擎在位（{eng.stat().st_size} 字节）")
    else:
        problems.append("payload/evaluator.py 不在 —— 包不完整")


def build_envmap() -> dict:
    """找出用户环境里每个凭据实际叫什么名字。不落盘任何密钥值。

    注意顺序：**先把带默认值的项补齐，再做必需项检查**。
    （2026-09-17 踩过：模型有 manifest 默认值，却因为"环境里没设"被误判为缺失，
      结果 install 退出 1 —— 假报警会把用户吓走。）
    """
    found: dict[str, str] = {}
    for canonical, aliases in CRED_ALIASES.items():
        for a in aliases:
            if os.environ.get(a):
                found[canonical] = a
                break
    if "ANTHROPIC_MODEL" not in found:
        found["ANTHROPIC_MODEL"] = DEFAULT_MODEL
    return found


def main():
    check_python()
    check_module("PIL", required=False, why="缩放图片；缺了的话大图会被接口拒收")
    check_payload()

    envmap = build_envmap()
    for canonical in CRED_ALIASES:
        src = envmap.get(canonical)
        if not src:
            if canonical in REQUIRED_FROM_ENV:
                problems.append(
                    f"缺凭据 {canonical}"
                    f"（也可以叫 {' / '.join(CRED_ALIASES[canonical][1:])}）"
                    f" —— 这个包用你自己的 key，没配它装了也跑不了")
            else:
                warnings.append(f"没配 {canonical}，将用引擎默认值")
        elif src == canonical:
            ok.append(f"凭据 {canonical} 已配置")
        elif src.startswith("__DEFAULT__:"):
            warnings.append(f"没配 {canonical}，已默认用 "
                            f"{src.split(':', 1)[1]}（有视觉能力）")
        else:
            ok.append(f"凭据 {canonical} ← 从你的 {src} 映射过来")

    (HERE / ".envmap.json").write_text(
        json.dumps(envmap, ensure_ascii=False, indent=2), encoding="utf-8")
    (HERE / ".installed").write_text(
        json.dumps({"installed_at": time.time(),
                    "python": platform.python_version(),
                    "problems": problems, "warnings": warnings},
                   ensure_ascii=False, indent=2), encoding="utf-8")

    print("── install ──")
    for x in ok:
        print("  ✓", x)
    for x in warnings:
        print("  ⚠", x)
    for x in problems:
        print("  ✗", x)
    print(f"\n凭据映射已写入 .envmap.json（只记变量名，不落密钥）：{envmap}")

    if problems:
        print(f"\ninstall 失败：{len(problems)} 个必需项没满足")
        return 1
    print(f"\ninstall 完成（{len(warnings)} 个提醒，不影响核心功能）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
