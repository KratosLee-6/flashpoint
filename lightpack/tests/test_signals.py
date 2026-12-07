#!/usr/bin/env python3
"""信号防刷场景测试 —— 把 §1 威胁模型里的攻击逐个演一遍，断言挡住。

    python tests/test_signals.py

**为什么用"场景"而不是单元测试**：单元测试证明函数返回值对，
场景测试证明**攻击真的失败了**。防刷这种东西只看后者。

用真实包（packs/huayu-eval）算真哈希，不造假数据。
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from signals import SignalBook, pack_hashes, check_proof   # noqa: E402

PACK_DIR = HERE / "packs" / "huayu-eval"
PACK_ID = "huayu-eval"

PASS, FAIL = [], []


def ck(cond: bool, label: str):
    (PASS if cond else FAIL).append(label)
    print(f"  {'✓' if cond else '✗'} {label}")


def good_proof(nonce="9f3a7c21e8b04d56", verify_ms=7042) -> dict:
    """一份完整、诚实的证据包（哈希取自真实包）。"""
    h = pack_hashes(PACK_DIR)
    return {
        "nonce": nonce,
        "pack_hashes": h,
        "downloaded_hashes": dict(h),
        "timeline": [
            {"step": "download", "ms": 412},
            {"step": "install",  "ms": 183},
            {"step": "verify",   "ms": verify_ms},
        ],
        "verify_stdout": "画语评测自检通过",
        "verify_exit": 0,
        "answer": f"画语评测-{nonce}",
    }


def main() -> int:
    published = pack_hashes(PACK_DIR)          # 平台发布的哈希
    tmp = Path(tempfile.mkdtemp(prefix="sigbook-"))
    book = SignalBook(tmp / "signals.json")

    AUTH = "u_kx"                              # 包作者
    owners = {
        "t_kx_1": AUTH,                        # 作者自己的机器
        "t_bob_1": "u_bob", "t_bob_2": "u_bob",  # bob 有两台
        "t_carol_1": "u_carol",
        "t_dave_1": "u_dave",
        "t_erin_1": "u_erin",
    }

    def grade(term, proof=None):
        owner = owners.get(term)
        same_owner_terms = [t for t, o in owners.items() if o == owner and t != term]
        return book.grade(pack_id=PACK_ID, terminal_id=term, terminal_owner=owner,
                          pack_author=AUTH, terminal_ids_of_owner=same_owner_terms,
                          proof=proof, published_hashes=published)

    print("\n" + "═" * 66)
    print("T1 · 作者自刷 —— 自己装自己的包（最高频的攻击）")
    print("═" * 66)
    s = grade("t_kx_1", good_proof())
    print(f"  → {s['level']}  权重 {s['weight']}（{s['note']}）")
    ck(s["level"] == "SELF_TEST", "作者自己装自己的包 → SELF_TEST")
    ck(s["weight"] == 0.0, "权重是 0 —— 刷了等于白刷")
    ck(not s["distinct"], "且不算 distinct —— 不能拿来充数")

    print("\n" + "═" * 66)
    print("T1 · 诚实用户装了，带上完整证据")
    print("═" * 66)
    s = grade("t_bob_1", good_proof())
    print(f"  → {s['level']}  权重 {s['weight']}（{s['note']}）")
    ck(s["level"] == "VERIFIED", "证据完整且哈希对得上 → VERIFIED")
    ck(s["weight"] == 0.6, "权重 0.6")
    ck(not s["can_bred"], "**但换不到繁殖权** —— 那要 AUDITED")

    print("\n" + "═" * 66)
    print("T2 · 一人多机 —— bob 换第二台机器再装一次")
    print("═" * 66)
    s = grade("t_bob_2", good_proof())
    print(f"  → {s['level']}  权重 {s['weight']}（{s['note']}）")
    ck(s["level"] == "SAME_OWNER", "同一用户名下第二台机器 → SAME_OWNER")
    ck(s["weight"] == 0.0, "权重 0")
    ck(not s["distinct"], "不算 distinct —— 换个终端充不了数")

    print("\n" + "═" * 66)
    print("T2 · 重复安装 —— bob 1 号机再装一遍")
    print("═" * 66)
    s = grade("t_bob_1", good_proof())
    print(f"  → {s['level']}  权重 {s['weight']}（{s['note']}）")
    ck(s["level"] == "REPEAT", "同一终端重复装 → REPEAT")
    ck(not s["distinct"], "只算一次")

    print("\n" + "═" * 66)
    print("T3 · 假上报之一 ——「verify 只跑了 10ms」（快到这个程度不可能真跑过）")
    print("═" * 66)
    s = grade("t_carol_1", good_proof(verify_ms=10))
    print(f"  → {s['level']}  权重 {s['weight']}")
    print(f"     理由：{s['note']}")
    ck(s["level"] == "UNVERIFIED", "10ms 的 verify → 降级为 UNVERIFIED")
    ck(s["weight"] == 0.3, "权重掉到 0.3")

    print("\n" + "═" * 66)
    print("⚠️ 误伤回归 ——「诚实但快的包」（verify 257ms）")
    print("═" * 66)
    print("  背景：一开始把下限设成 300ms，画语评测的 verify 只要 257ms，")
    print("        诚实用户被降级。这条测试**专门防止再犯**。")
    s = grade("t_erin_1", good_proof(verify_ms=257))
    print(f"  → {s['level']}  权重 {s['weight']}")
    print(f"     提醒：{(s.get('notes') or ['(无)'])[0]}")
    ck(s["level"] == "VERIFIED", "**快不等于假** —— 257ms 仍然是 VERIFIED")
    ck(s["weight"] == 0.6, "权重不打折 —— 不能因为包快就惩罚作者")
    ck(bool(s.get("notes")), "但留下提醒，供抽查时复核")

    print("\n" + "═" * 66)
    print("T3 · 假上报之二 ——「装完的哈希对不上」（装的是别的东西）")
    print("═" * 66)
    # ⚠️ 必须换一台**没上报过**的终端：规则③（重复安装）在证据检查**之前**，
    #    所以同一终端第二次上报一律 REPEAT，根本走不到证据这一步。
    #    这是**正确**行为（一台终端对一个包只能算一次），不是 bug。
    p = good_proof()
    p["pack_hashes"]["install.py"] = "sha256:" + "0" * 64
    s = grade("t_dave_1", p)
    print(f"  → {s['level']}（{s['note']}）")
    ck(s["level"] == "UNVERIFIED", "哈希不符 → UNVERIFIED")
    ck("哈希不符" in s["note"], "理由要说清是哈希不符")

    print("\n" + "═" * 66)
    print("T3 · 假上报之三 ——「下载后被篡改」（downloaded ≠ installed）")
    print("═" * 66)
    p = good_proof()
    p["downloaded_hashes"]["verify.py"] = "sha256:" + "1" * 64
    chk = check_proof(p, published)
    print(f"  → ok={chk['ok']}  理由={chk['reasons']}")
    ck(not chk["ok"], "下载后内容被改动 → 拦下")

    print("\n" + "═" * 66)
    print("⚠️ 重启回归 ——「服务重启后，零成本规则的记录还在吗」")
    print("═" * 66)
    print("  背景：早返回的三条规则曾漏掉落盘，只活在内存里。")
    print("        服务一重启，记录全丢 → 同一台终端重复装又能算分（安全漏洞）。")
    book2 = SignalBook(tmp / "signals.json")          # 模拟重启：重新从磁盘加载
    ck(book2.pack_stats(PACK_ID)["reports"] == book.pack_stats(PACK_ID)["reports"],
       "重启后上报条数不变（记录真的落盘了）")
    lv = {s["level"] for s in book2.data["signals"]}
    ck("SELF_TEST" in lv, "SELF_TEST（作者自装）重启后仍在")
    ck("REPEAT" in lv, "REPEAT（重复装）重启后仍在")
    ck("SAME_OWNER" in lv, "SAME_OWNER（同人多机）重启后仍在")
    # **最关键的一条**：重启后重复装必须仍然被挡住
    s = book2.grade(pack_id=PACK_ID, terminal_id="t_bob_1", terminal_owner="u_bob",
                    pack_author=AUTH, terminal_ids_of_owner=["t_bob_2"],
                    proof=good_proof(), published_hashes=published)
    print(f"  重启后再装一次 → {s['level']}（{s['note']}）")
    ck(s["level"] == "REPEAT", "**重启后重复装仍被挡住** —— 记录丢了这里就会变 VERIFIED")
    ck(not s["distinct"], "且依然不算独立终端")

    print("\n" + "═" * 66)
    print("最终账本 —— 只有真实、独立、带证据的终端算分")
    print("═" * 66)
    st = book.pack_stats(PACK_ID)
    print(f"  上报总数        {st['reports']}")
    print(f"  有效独立终端    {st['distinct_terminals']}")
    print(f"  得分            {st['score']}")
    print(f"  被排除的        {st['excluded']} 条（自测/同人/重复）")
    print(f"  分档            { {k: v for k, v in st['by_level'].items() if v} }")
    print(f"  能换繁殖权吗    {'能' if st['can_bred'] else '不能（需要抽查通过）'}")

    # 7 次上报里，4 个终端真算数
    ck(st["reports"] == 7, "7 条上报都记了账（可追溯）")
    ck(st["distinct_terminals"] == 4, "真实独立终端 4 个（bob/carol/dave/erin）")
    ck(abs(st["score"] - 1.8) < 1e-6,
       "得分 1.8 = 0.6 + 0.3 + 0.3 + 0.6 —— 刷出来的全是 0")
    ck(st["excluded"] == 3, "3 条被排除（作者自测 / 同人 / 重复）")
    ck(not st["can_bred"], "没有 AUDITED 信号 → 换不到繁殖权")

    print("\n" + "═" * 66)
    print(f"结果：{len(PASS)} 通过 / {len(FAIL)} 失败")
    for f in FAIL:
        print(f"  ✗ {f}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
