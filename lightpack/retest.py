#!/usr/bin/env python3
"""换代重测 —— 把「自我进化」从口号变成**可观测的事实**。

总纲 §3.2 定的机制：

    新模型上线 → 自动重跑台上所有 verify → 分类出「变强 / 没变 / 挂了 / 新解锁」

为什么这件事重要

    AI 每周都在变。这个产品的地基是「模型是配置不是代码」——
    意思是换模型不用改代码。但**好处要成立，得有人发现"配置变了"**。
    没有这个机制，模型升级了产品不知道，用户装的东西悄悄坏掉也没人知道。
    有了它，"进化"不再是信仰，是一条能看见的记录。

⚠️ 一条必须说清的诚实边界

    **我们能测出"输出变了"，但测不出"变好了"。**

    变好需要一套评分标准，而那个标准只有包自己知道（或者根本没有）。
    所以：
      · 包**可以**选择在 verify 里输出一行 `SCORE: 4.2`
        → 那重测就能说 IMPROVED / REGRESSED（有数可依）
      · 包不输出 → 只能说 CHANGED（**变了，好坏未知**）

    **我们不会拿"新模型一定更好"这个假设去替包下结论。**
    那个假设通常对，但它是个假设 —— 平台把假设当事实写进报告，就是在编数据。
"""
from __future__ import annotations

import hashlib
import re
import time

# ── 六种状态（其中前四种是"不用包配合就能测出来"的）─────────────────

STATES = {
    "UNLOCKED":  {"label": "🆕 新解锁",   "sev": 0,
                  "desc": "之前跑不通，现在通了 —— 新能力把它解锁了"},
    "IMPROVED":  {"label": "📈 变强",     "sev": 1,
                  "desc": "包自报了分数，这次比上次高"},
    "UNCHANGED": {"label": "➖ 没变",     "sev": 2,
                  "desc": "通过，而且输出指纹一模一样 —— 换个模型对它没影响"},
    "STILL_FAILING": {"label": "⛔ 一直没跑通", "sev": 2,
                      "desc": "两次都没跑通 —— 不是「环境变化没影响它」，"
                              "它本来就没通过（2026-09-24 审查：之前混在 UNCHANGED 里，"
                              "报告会说「N 件全部没变」，其中可能全是坏件）"},
    "CHANGED":   {"label": "🔄 变了",     "sev": 3,
                  "desc": "通过，但输出指纹不同 —— **变了不等于变好，好坏要人判断**"},
    "REGRESSED": {"label": "📉 变弱",     "sev": 4,
                  "desc": "包自报了分数，这次比上次低"},
    "BROKEN":    {"label": "💥 挂了",     "sev": 5,
                  "desc": "之前通过，现在失败了 —— 最需要人管的一种"},
    "NEW":       {"label": "🆕 首次测",   "sev": -1,
                  "desc": "没有上一次的记录，这次是第一次"},
}

# 包在 verify 里输出 `SCORE: 4.2` 就能让重测分辨变强/变弱（约定，不是必须）
SCORE_RE = re.compile(r"^\s*SCORE\s*[:=]\s*(-?\d+(?:\.\d+)?)\s*$",
                      re.I | re.M)

# 报告排序：**最需要人管的排最前**（挂了 → 变弱 → 变了 → 变强 → 没变 → 新解锁）
REPORT_ORDER = ["BROKEN", "REGRESSED", "STILL_FAILING", "CHANGED", "IMPROVED",
                "UNCHANGED", "UNLOCKED", "NEW"]


def parse_score(stdout: str) -> float | None:
    """从 verify 输出里抽 `SCORE: x`。没有就返回 None（**不猜**）。"""
    m = SCORE_RE.search(stdout or "")
    return float(m.group(1)) if m else None


def output_fp(stdout: str) -> str:
    """输出指纹 —— 用来判断"换个模型，它的输出变没变"。

    只取前 4000 字符并规整空白：尾部可能有耗时/时间戳等无关抖动，
    拿它们当"变化"会造成满屏假警报。
    """
    body = re.sub(r"\s+", " ", (stdout or "").strip())[:4000]
    return "sha256:" + hashlib.sha256(body.encode()).hexdigest()[:16]


def snapshot(result: dict) -> dict:
    """把一次 job 的执行结果压成"可比的一小份"。

    `result` 就是终端上报的 job 结果（agent.py 产出的那份）。
    """
    out = (result or {}).get("verify_output") or ""
    exit_code = (result or {}).get("verify_exit")
    ok = bool((result or {}).get("verify_ok"))
    if ok and exit_code is None:
        ok = True
    return {
        "ok": ok,
        "exit": exit_code,
        "output_fp": output_fp(out),
        "score": parse_score(out),
        "env_fp": (result or {}).get("env_fp"),
        "sandbox_level": (result or {}).get("sandbox_level"),
        "at": time.time(),
    }


def classify(before: dict | None, after: dict) -> tuple[str, str]:
    """判定这次重测算什么。返回 `(状态码, 人话理由)`。

    **每个分支的理由都要写清依据** —— 报告是给人看的，
    "为什么算变了"必须能对上数据，不然它跟算命没区别。
    """
    if not before:
        return "NEW", "没有上一次的记录，这是第一次测"

    b_ok, a_ok = bool(before.get("ok")), bool(after.get("ok"))

    # ① 之前不通 → 现在通了：**这就是"自我进化"最漂亮的一种**
    if not b_ok and a_ok:
        return "UNLOCKED", ("上次没跑通，这次通了"
                            f"（上次 exit={before.get('exit')}）")

    # ② 之前通、现在挂：最需要人管
    if b_ok and not a_ok:
        return "BROKEN", (f"上次通过，这次失败（exit={after.get('exit')}）"
                          " —— 换个模型把它弄坏了")

    # ③ 两次都不通：单列一种状态 —— 它不是「环境变化没影响」，
    #    是这件东西**一直就是坏的**。混进 UNCHANGED 会让报告把坏件说成没变。
    if not b_ok and not a_ok:
        same = before.get("output_fp") == after.get("output_fp")
        return "STILL_FAILING", ("两次都没跑通" +
                                 ("，报错也一样" if same else "，且报错内容变了 —— 坏的姿势都不一样了"))

    # ④ 两次都通 —— 这里要分清"变强"和"只是变了"
    bs, as_ = before.get("score"), after.get("score")
    if bs is not None and as_ is not None:
        if as_ > bs:
            return "IMPROVED", f"包自报的分数从 {bs} 升到 {as_}"
        if as_ < bs:
            return "REGRESSED", f"包自报的分数从 {bs} 降到 {as_}"
        return "UNCHANGED", f"包自报的分数没变（{as_}）"

    if before.get("output_fp") == after.get("output_fp"):
        return "UNCHANGED", "两次输出指纹完全一致 —— 换模型对它没影响"

    # ↓ 这一条是整套里最需要守住诚实的地方
    note = ("输出指纹不同 —— 换个模型它给的东西变了。"
            "**变了不等于变好**：要判好坏需要评分标准，"
            "包没在 verify 里输出 `SCORE: x` 的话，我们不下这个判断")
    return "CHANGED", note


def plan(changed_packs: list[str], env_diff: dict) -> dict:
    """环境变了 → 决定要重测什么，并**说清为什么**。

    `changed_packs`：这个终端上装过的、台上有的包
    """
    if not env_diff.get("changed"):
        return {"needed": False, "packs": [],
                "why": "环境没变 —— 不用重测（省算力，也省用户的时间）"}

    bits = []
    if env_diff.get("upgraded"):
        for k, v in env_diff["upgraded"].items():
            bits.append(f"{k} 从 {v['from']} 换成 {v['to']}")
    if env_diff.get("added"):
        bits.append("新增 " + "、".join(f"{k}={v}"
                                    for k, v in env_diff["added"].items()))
    if env_diff.get("removed"):
        bits.append("移除 " + "、".join(env_diff["removed"]))
    why = ("；".join(bits) if bits else
           ("第一次见到这台机器的环境" if env_diff.get("first_time")
            else "环境指纹变了"))

    return {"needed": bool(changed_packs), "packs": changed_packs, "why": why,
            "env_diff": env_diff}


def report(rows: list[dict]) -> dict:
    """把一批重测结果汇总成报告。

    `rows` 每项：{"pack_id", "state", "reason", "tenant"?, "at"}。
    """
    by_state: dict[str, list[dict]] = {}
    for r in rows:
        by_state.setdefault(r["state"], []).append(r)

    ordered = []
    for st in REPORT_ORDER:
        ordered.extend(sorted(by_state.get(st, []),
                              key=lambda x: x.get("pack_id", "")))

    needs_attention = [r for r in rows if r["state"] in ("BROKEN", "REGRESSED")]
    return {
        "n": len(rows),
        "rows": ordered,
        "by_state": {k: len(v) for k, v in by_state.items()},
        "attention": len(needs_attention),
        "headline": _headline(by_state, len(rows)),
    }


def _headline(by_state: dict, total: int) -> str:
    """一句话摘要。**没变化就直说没变化**，不许编出动静。"""
    if not total:
        return "还没有重测记录"
    broke = len(by_state.get("BROKEN", []))
    reg = len(by_state.get("REGRESSED", []))
    still = len(by_state.get("STILL_FAILING", []))
    unl = len(by_state.get("UNLOCKED", []))
    chg = len(by_state.get("CHANGED", []))
    imp = len(by_state.get("IMPROVED", []))
    if broke:
        return f"⚠️ 有 {broke} 件挂了 —— 换环境把它们弄坏了，先处理这个"
    if reg:
        return f"⚠️ 有 {reg} 件变弱了"
    if still:
        return (f"⛔ 有 {still} 件**一直没跑通**（这次环境变化之前就是坏的）—— "
                f"与「没变」不是一回事，别被总数骗了")
    if unl:
        return f"🆕 有 {unl} 件被新能力解锁了（之前跑不通，现在能跑了）"
    if imp:
        return f"📈 有 {imp} 件变强了"
    if chg:
        return (f"🔄 有 {chg} 件输出变了 —— 好坏未知，需要人看一眼"
                "（或者在 verify 里输出 `SCORE: x` 让平台能判）")
    return f"➖ {total} 件全部没变 —— 这次环境变化对它们没影响"
