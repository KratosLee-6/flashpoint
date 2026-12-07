#!/usr/bin/env python3
"""换代重测测试 —— 测「自我进化」能不能被观测，以及**它会不会吹牛**。

    python tests/test_retest.py

这一套里两类断言，价值不一样：

  ① **指纹绝不能带密钥**（安全，判错就是泄漏，不可挽回）
  ② **"变了"不许说成"变好了"**（诚实，判错就是编数据）

第 ② 类的背景：总纲 §3.2 原本写的是分类「变强 / 没变 / 挂了 / 新解锁」。
但"变强"需要评分标准 —— 平台手上没有。所以实现里把它拆成
`CHANGED`（变了，好坏未知）和 `IMPROVED`（包自报了 SCORE，有数可依）。
**这一套测试就是防止以后有人把 CHANGED 又改回"变强"。**
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import env_probe                                        # noqa: E402
import retest                                           # noqa: E402

PASS, FAIL = [], []


def ck(cond: bool, label: str, detail: str = ""):
    (PASS if cond else FAIL).append(label)
    print(f"  {'✓' if cond else '✗'} {label}" + (f"\n      {detail}" if detail else ""))


# 拿真形状的假密钥来验 —— 用 "abc123" 这种假值测不出问题
FAKE_KEYS = {
    "ANTHROPIC_API_KEY": "sk-ant-api03-Xy9Qm2Lp8Vn4Kd7Tz1Rw5Jh3Gf6Bc0Nq",
    "MINIMAX_API_KEY":   "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9payloadsignature",
    # 公开仓：此值不带 AKLT 前缀——GitHub 推送保护按形状拦截「AKLT+32 位」，与真伪无关。
    # 长度（43）与形状分组（命中「40 位以上长串」）与原值一致，测试含义不变。
    "VOLC_SECRETKEY":    "VOLCFAKE0123456789abcdefghijklmnopqrstuvwxy",
    "WEIXIN_TOKEN":      "66_abcdefghijklmnopqrstuvwxyz0123456789",
    "GITHUB_TOKEN":      "ghp_16C7e42F292c6912E7710c838347Ae178B4a",
    "ARK_API_KEY":       "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0",
    "SOME_PASSWORD":     "hunter2hunter2hunter2",
}
FAKE_MODELS = {
    "ANTHROPIC_MODEL": "claude-sonnet-4-5-20250929",
    "MINIMAX_MODEL": "MiniMax-M3",
    "OPENAI_MODEL": "gpt-5.2-turbo",
    "MODEL_API_KEY": "sk-should-never-appear-000000000000",   # 名字含 MODEL 但是密钥
    "ARK_MODEL_KEY": "ark-secret-000000000000000000",          # 同上
}


def main() -> int:
    print("\n" + "═" * 72)
    print("① ⭐ 指纹里**绝不能**出现密钥（判错=泄漏，不可挽回）")
    print("═" * 72)
    fp = env_probe.probe(env={**FAKE_KEYS, **FAKE_MODELS, "PATH": "/usr/bin"})
    blob = json.dumps(fp, ensure_ascii=False)

    leaked = [k for k, v in FAKE_KEYS.items() if v in blob]
    ck(not leaked, f"**{len(FAKE_KEYS)} 个真形状的密钥，一个都没进指纹**",
       f"实测：泄漏 {len(leaked)} 个" + (f" → {leaked}" if leaked else ""))

    # 名字里带 MODEL 但是密钥 —— 这是白名单单独挡不住的那一类
    leaked2 = [k for k, v in FAKE_MODELS.items()
               if k.endswith(("KEY",)) and v in blob]
    ck(not leaked2,
       "**`MODEL_API_KEY` / `ARK_MODEL_KEY` 这类「名字含 MODEL 但是密钥」也挡住了**",
       "（只靠名字白名单会漏 —— 所以叠了值形状判断 + assert_no_secret 兜底）")

    print(f"      采到的模型：{json.dumps(fp['models'], ensure_ascii=False)}")
    ck(set(fp["models"]) == {"ANTHROPIC_MODEL", "MINIMAX_MODEL", "OPENAI_MODEL"},
       "3 个真模型名都采到了（该收的没漏）")

    print("\n" + "═" * 72)
    print("② 兜底闸门的能力边界（**测它真能做到的，不测它做不到的**）")
    print("═" * 72)
    print("     形状兜底只能拦「长得像密钥」的串。分两组测：")
    shaped = {k: v for k, v in FAKE_KEYS.items()
              if any(p.search(v) for p in env_probe.TEXT_SECRET_PATTERNS)}
    unshaped = {k: v for k, v in FAKE_KEYS.items() if k not in shaped}
    for k, v in shaped.items():
        print(f"       · 有形状   {k}")
    for k, v in unshaped.items():
        print(f"       · 无形状   {k}  ← **{len(v)} 位普通字符串，形状检查拦不住**")

    caught, missed = [], []
    for k, v in shaped.items():
        try:
            env_probe.assert_no_secret({"models": {"X": v}})
            missed.append(k)
        except ValueError:
            caught.append(k)
    ck(not missed,
       f"**有形状的密钥逐个都被兜底拦下**（{len(caught)}/{len(shaped)}）",
       f"漏网：{missed}" if missed else
       "（这条曾经挂过：闸门用的图案带 `^` 锚点，扫 JSON 文本时永远匹配不到 → 一次都没拦）")

    # ⚠️ 这一条是**承认能力边界**，不是掩盖它
    ck(len(unshaped) > 0,
       f"**并如实记下：有 {len(unshaped)} 个无形状的密钥形状检查拦不住**",
       f"它们是 {list(unshaped)} —— 长得跟普通字符串一样，"
       f"**任何基于形状的检查都不可能拦住**")
    ok_by_name = all(
        not any(h in k.upper() for h in env_probe.NAME_HINTS) for k in unshaped)
    ck(ok_by_name,
       "但它们在**第一层（变量名过滤）**就被挡住了 —— 名字里没有 MODEL",
       "（测试① 已实测：整条 probe 管道 0 泄漏。"
       "所以兜底这道不是主防线，是「白名单写错时」的最后一道）")

    # 反向：正常模型名不能被误杀
    false_alarm = []
    for name in ("claude-sonnet-4-5-20250929", "MiniMax-M3", "gpt-5.2-turbo",
                 "deepseek-v4-flash-vision-exp", "kimi-k3-256"):
        try:
            env_probe.assert_no_secret({"models": {"M": name}})
        except ValueError:
            false_alarm.append(name)
    ck(not false_alarm, "5 个真实模型名全部通过（没误杀）",
       f"误杀：{false_alarm}" if false_alarm else "")

    try:
        env_probe.assert_no_secret(fp)
        ck(True, "整份真实指纹通过兜底检查（模型名不会把它自己卡住）")
    except ValueError as e:
        ck(False, f"整份指纹被自己的兜底检查卡住了：{e}")

    print("\n" + "═" * 72)
    print("③ 认得出来「换代」—— 同名变量换了模型 id")
    print("═" * 72)
    old = env_probe.probe(env={"MINIMAX_MODEL": "MiniMax-M2.7"})
    new = env_probe.probe(env={"MINIMAX_MODEL": "MiniMax-M3"})
    d = env_probe.diff(old, new)
    print(f"      upgraded={d['upgraded']}")
    ck(d["changed"], "换模型 → 判定为「环境变了」")
    ck(d["upgraded"].get("MINIMAX_MODEL"),
       "**认得出是同一个变量换了模型 id**（不是当成「删了旧的加了新的」）",
       f"{d['upgraded']}")
    d2 = env_probe.diff(new, env_probe.probe(env={"MINIMAX_MODEL": "MiniMax-M3"}))
    ck(not d2["changed"], "同一个模型 → 不触发重测（**省算力，也不打扰用户**）")
    ck(env_probe.diff(None, new)["first_time"], "第一次见到这台机器 → 标记 first_time")

    print("\n" + "═" * 72)
    print("④ 六种状态判定")
    print("═" * 72)
    ok_out = "评测完成\n四维：审美 4.0 表现 3.5\n"
    fail_out = "Traceback ...\nKeyError: 'image'"

    def snap(ok, out, score_in=None):
        o = out if score_in is None else out + f"\nSCORE: {score_in}\n"
        return retest.snapshot({"verify_ok": ok, "verify_exit": 0 if ok else 1,
                                "verify_output": o})

    cases = [
        (None,                      snap(True, ok_out),   "NEW",       False),
        (snap(False, fail_out),     snap(True, ok_out),   "UNLOCKED",  True),
        (snap(True, ok_out),        snap(False, fail_out), "BROKEN",   True),
        (snap(True, ok_out),        snap(True, ok_out),   "UNCHANGED", True),
        (snap(True, ok_out),        snap(True, "别的输出"), "CHANGED",  False),
        (snap(True, ok_out, 3.5),   snap(True, ok_out, 4.6), "IMPROVED", False),
        (snap(True, ok_out, 4.6),   snap(True, ok_out, 3.5), "REGRESSED", True),
        (snap(True, ok_out, 4.0),   snap(True, ok_out, 4.0), "UNCHANGED", False),
    ]
    for before, after, want, _ in cases:
        st, why = retest.classify(before, after)
        mark = "✓" if st == want else "✗"
        if st != want:
            FAIL.append(f"classify 期望 {want} 实得 {st}")
        else:
            PASS.append(f"classify → {want}")
        print(f"    {mark} {want:<10} {why}")

    print("\n" + "═" * 72)
    print("⑤ ⭐ 「变了」不许说成「变好了」（这一条是防吹牛）")
    print("═" * 72)
    st, why = retest.classify(snap(True, ok_out), snap(True, "完全不同的输出"))
    ck(st == "CHANGED", "输出不同但两次都通过 → 状态是 CHANGED")
    ck("不等于变好" in why or "不等于变好" in why.replace("*", ""),
       "**理由里明写「变了不等于变好」**", f"（{why[:70]}…）")
    ck("SCORE" in why,
       "而且告诉作者怎么让它能判 —— 在 verify 里输出 `SCORE: x`")
    ck(retest.STATES["CHANGED"]["label"].find("变强") < 0,
       "CHANGED 的标签里没有「变强」两个字（文案上不能暗示）")
    ck("好坏要人判断" in retest.STATES["CHANGED"]["desc"],
       "CHANGED 的说明里写清「好坏要人判断」")

    print("\n" + "═" * 72)
    print("⑥ 包的 SCORE 是可选的，没有就**不猜**")
    print("═" * 72)
    ck(retest.parse_score("随便什么输出") is None, "没有 SCORE 行 → 返回 None（不编一个数）")
    ck(retest.parse_score("SCORE: 4.2") == 4.2, "有 SCORE → 解析出来")
    ck(retest.parse_score("分数 4.2") is None, "中文写法不认（约定就是英文 SCORE，不乱认）")
    ck(retest.parse_score("SCORE: -1.5") == -1.5, "负数也认（包可能用 -1 表示某状态）")
    ck(retest.snapshot({"verify_ok": True, "verify_output": ok_out})["score"] is None,
       "没自报分数 → snapshot 里 score 是 None，不是 0")

    print("\n" + "═" * 72)
    print("⑦ 报告：**最需要人管的排最前**")
    print("═" * 72)
    rows = [
        {"pack_id": "没变的",   "state": "UNCHANGED"},
        {"pack_id": "挂了的",   "state": "BROKEN"},
        {"pack_id": "变强的",   "state": "IMPROVED"},
        {"pack_id": "变了的",   "state": "CHANGED"},
        {"pack_id": "新解锁的", "state": "UNLOCKED"},
    ]
    rep = retest.report(rows)
    order = [r["pack_id"] for r in rep["rows"]]
    print(f"      报告顺序：{order}")
    ck(order[0] == "挂了的", "**挂了的排第一**（最需要人管）")
    ck(order.index("变了的") < order.index("没变的"),
       "「变了」排在「没变」前面（要人看的排在不用管的之前）")
    ck(rep["attention"] == 1, "需要人管的计数 = 1（只有挂了的）")
    print(f"      摘要：{rep['headline']}")
    ck("挂了" in rep["headline"], "摘要直接点出挂了")

    print("\n" + "═" * 72)
    print("⑧ 没变化就直说没变化（不许编出动静）")
    print("═" * 72)
    rep2 = retest.report([{"pack_id": "a", "state": "UNCHANGED"},
                          {"pack_id": "b", "state": "UNCHANGED"}])
    print(f"      摘要：{rep2['headline']}")
    ck("全部没变" in rep2["headline"], "**两件都没变 → 直说「全部没变」**",
       "（一个总想显得有发现的系统，会开始编）")
    ck(retest.report([])["headline"] == "还没有重测记录", "空报告 → 说没有记录")

    print("\n" + "═" * 72)
    print("⑨ 该不该重测：环境没变就不重测")
    print("═" * 72)
    no_change = retest.plan(["p1", "p2"], {"changed": False})
    ck(not no_change["needed"], "环境没变 → **不重测**（省算力也省用户时间）")
    ck("省" in no_change["why"], f"理由：{no_change['why']}")
    yes = retest.plan(["huayu-eval"], d)
    ck(yes["needed"], "环境变了且有包 → 要重测")
    print(f"      理由：{yes['why']}")
    ck("MiniMax-M2.7" in yes["why"] and "MiniMax-M3" in yes["why"],
       "**理由里写清是哪个模型换了**（不是含糊的「环境变了」）")

    print("\n" + "═" * 72)
    print(f"结果：{len(PASS)} 通过 / {len(FAIL)} 失败")
    for f in FAIL:
        print(f"  ✗ {f}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
