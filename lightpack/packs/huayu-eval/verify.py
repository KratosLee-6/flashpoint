#!/usr/bin/env python3
"""自检：这个包到底能不能用。

这是全流程里**唯一能决定成败**的一步。「下完了」「文件在」都不算。

设计原则（对应 19-分账合规与正反馈.md §5.1）：
  宁可明确说"不能用"，也不给一个"看起来装好了但其实跑不了"的结论。
  这条原则的由来：引擎默认模型 MiniMax-M2.7 没有视觉能力，
  却会照着评分标准**编出一套合理分数** —— 静默失效比直接报错危险得多。
"""
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "payload"))

fails, warns, oks = [], [], []

DIMS = ["审美感知", "艺术表现", "创意实践", "文化理解"]

# 实测确认无视觉能力的模型（照抄自 huayu-mcp 的实战结论）
BLIND_MODELS = {"MiniMax-M2.7", "MiniMax-M2", "MiniMax-Text-01", "abab6.5s-chat"}


def envmap() -> dict:
    """install 那步写下的「凭据 → 环境变量名」映射。只含变量名，不含密钥。"""
    f = HERE / ".envmap.json"
    if f.is_file():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def step_engine():
    """1. 引擎能导入，且暴露了预期的接口。

    注意：引擎**没有** DIMENSIONS 常量，四个维度写死在 PROMPT_TEMPLATES 里
    （2026-09-17 实测：模块级只有 PROMPT_TEMPLATES / evaluate / get_age_range /
    fallback_evaluation / call_minimax_vision / call_mmx_vision 等）。
    所以去提示词里找四个维度，而不是找一个不存在的常量 —— 否则会误报"缺维度"。
    """
    try:
        import evaluator  # noqa
    except Exception as e:
        fails.append(f"引擎导入失败：{e!r}")
        return None
    for fn in ("evaluate", "get_age_range"):
        if hasattr(evaluator, fn):
            oks.append(f"{fn}() 在位")
        else:
            fails.append(f"引擎没有 {fn}()，跑不起来")

    tpl = getattr(evaluator, "PROMPT_TEMPLATES", None)
    if not tpl:
        fails.append("引擎没有 PROMPT_TEMPLATES —— 提示词不在，引擎跑不起来")
        return evaluator
    missing = [d for d in DIMS if d not in str(tpl)]
    if missing:
        fails.append(f"提示词里找不到这些维度：{missing}")
    else:
        oks.append("提示词里四个维度齐：" + " / ".join(DIMS))
    return evaluator


def step_age_bands(engine):
    """2. 三个年龄段都能映射（3-6 / 7-9 / 10-12）。"""
    want = {4: "3-6", 8: "7-9", 11: "10-12"}
    for age, exp in want.items():
        try:
            got = str(engine.get_age_range(age))
        except Exception as e:
            fails.append(f"{age} 岁分龄映射报错：{e!r}")
            continue
        if exp in got:
            oks.append(f"{age} 岁 → {got}")
        else:
            fails.append(f"{age} 岁应映射到含 {exp} 的段，实际拿到 {got!r}")


def step_credential(em: dict):
    """3. 凭据：这个包用你自己的 key，没配就是装了也不能跑。"""
    src = em.get("ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY")
    if os.environ.get(src):
        oks.append(f"凭据就绪（读的是 {src}）" if src == "ANTHROPIC_API_KEY"
                   else f"凭据就绪：你的 {src} 已映射为 ANTHROPIC_API_KEY")
    else:
        fails.append(f"没有可用的 API key（找的是 {src}）—— 这个包用你自己的 key，"
                     f"没配它装了也跑不了")


def step_model(em: dict):
    """4. 模型有没有视觉能力 —— 最容易静默失效的地方。"""
    src = em.get("ANTHROPIC_MODEL")
    if src and src.startswith("__DEFAULT__:"):
        model = src.split(":", 1)[1]
        oks.append(f"未配模型，已用默认的视觉模型 {model}")
    else:
        model = os.environ.get(src or "ANTHROPIC_MODEL") or "(引擎默认)"
    if model in BLIND_MODELS:
        fails.append(f"当前模型 {model} **没有视觉能力**。它不会报错，"
                     f"而会照着评分标准编出一套看起来合理的分数。"
                     f"请改用有视觉能力的模型。")
    elif model == "(引擎默认)":
        fails.append("拿不到 ANTHROPIC_MODEL，而引擎默认值是无视觉的 M2.7 "
                     "—— 风险太大，判不能用")
    else:
        oks.append(f"模型 {model} 不在已知盲模型名单里")


def step_dep():
    try:
        import PIL  # noqa
        oks.append("pillow 在位（大图可自动缩放）")
    except Exception:
        warns.append("没装 pillow：原图超过约 400KB 时会被接口拒收（不阻塞）")


def main():
    print("═══ 画语评测 · 自检 ═══")
    if not (HERE / ".installed").is_file():
        fails.append("没有 .installed 标记 —— install 那一步没跑过")
    else:
        oks.append("install 标记在位")

    em = envmap()
    if not em:
        warns.append("没有 .envmap.json（install 没建映射），退回按标准变量名检查")

    engine = step_engine()
    if engine:
        step_age_bands(engine)
    step_credential(em)
    step_model(em)
    step_dep()

    print()
    for x in oks:
        print("  ✓", x)
    for x in warns:
        print("  ⚠", x)
    for x in fails:
        print("  ✗", x)

    print()
    if fails:
        print(f"结论：❌ 不能用（{len(fails)} 个硬问题）")
        print("      装了但跑不起来 = 没装好。这不计入「安装并跑通」。")
        return 1
    print(f"结论：✅ 装好且可用（{len(warns)} 个提醒）")
    print("      → 这一条才换得到繁殖权。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
