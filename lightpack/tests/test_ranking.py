#!/usr/bin/env python3
"""排序测试 —— 测「让好东西自己浮上来」这套规则会不会被刷穿。

    python tests/test_ranking.py

**这个文件里最重要的一条是「刷赞压不过真装」。**
2026-09-17 算的时候才发现：只给社交信号"封顶 40% 权重"根本封不住 ——
权重封顶了，但计数是无界的，1000 个赞照样能压过 10 个真装。
修法是给社交信号加**边际递减**（对数）。两条一起才成立，所以必须测。
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import ranking                                          # noqa: E402
from signals import SignalBook, SOCIAL_KINDS             # noqa: E402

PASS, FAIL = [], []


def ck(cond: bool, label: str, detail: str = ""):
    (PASS if cond else FAIL).append(label)
    print(f"  {'✓' if cond else '✗'} {label}" + (f"\n      {detail}" if detail else ""))


def row(pid, **kw):
    base = {"pack_id": pid, "verified": 0, "like": 0, "save": 0,
            "comment": 0, "share": 0, "latest_ts": 0}
    base.update(kw)
    return base


def main() -> int:
    print("\n" + "═" * 70)
    print("① ⭐ 刷赞能不能压过真装（本轮发现的 bug，这条是护栏）")
    print("═" * 70)
    spam = row("刷赞的", like=1000)
    real = row("真有人装的", verified=10)
    out = ranking.rank([spam, real])
    for r in out:
        print(f"      #{r['rank']} {r['pack_id']:10s} 得分 {r['score']:8.3f}   {r['why']}")
    ck(out[0]["pack_id"] == "真有人装的",
       "**1000 个赞压不过 10 个真装**（修前：1000×0.1=100 > 10×1.0=10，赞赢）",
       f"刷赞 {out[1]['score']:.2f} vs 真装 {out[0]['score']:.2f}")

    # 更极端：刷到一万个
    spam2 = row("刷一万个赞的", like=10000)
    out2 = ranking.rank([spam2, real])
    ck(out2[0]["pack_id"] == "真有人装的", "刷到 10000 个赞也压不过 10 个真装")

    # 但真实的社交热度应该有用
    hot = row("又真装又热门", verified=10, save=20, comment=8)
    out3 = ranking.rank([hot, real])
    ck(out3[0]["pack_id"] == "又真装又热门",
       "同样的真装数下，**有真实社交热度的排前面**（社交信号不是没用，是不能压过真装）")

    print("\n" + "═" * 70)
    print("② 社交信号**绝不能**影响繁殖权和分账")
    print("═" * 70)
    tmp = Path(tempfile.mkdtemp(prefix="rank-"))
    book = SignalBook(tmp / "signals.json")
    book.record_social("packX", "like", "u1")
    book.record_social("packX", "save", "u2")
    st = book.pack_stats("packX")
    sc = book.social_stats("packX")
    ck(sc["by_kind"]["like"]["people"] == 1, "社交信号记下了")
    ck(st["reports"] == 0 and st["distinct_terminals"] == 0,
       "**但「安装并跑通」的计数完全没被它影响**（reports=0 / distinct=0）")
    ck(not st["can_bred"],
       "**而且换不到繁殖权**（can_bred=False）—— 刷赞骗不到钱和权",
       "设计准则：摩擦只加在「换钱换权」的那一个信号上，社交信号零摩擦但也零权力")
    ck(st["score"] == 0, "包的防刷得分是 0（社交信号不进防刷分）")

    print("\n" + "═" * 70)
    print("③ 统计口径：**去重人数**，不是次数")
    print("═" * 70)
    b2 = SignalBook(tmp / "s2.json")
    for _ in range(50):
        b2.record_social("packY", "like", "same_person")     # 同一个人连点 50 次
    s2 = b2.social_stats("packY")
    ck(s2["by_kind"]["like"]["people"] == 1,
       "**一个人连点 50 次只算 1 个人**（人数口径天然防连点）",
       f"times={s2['by_kind']['like']['times']} / people={s2['by_kind']['like']['people']}")
    r2 = b2.record_social("packY", "like", "another_person")
    ck(r2["duplicate"] is False, "换个人点赞算数")
    r3 = b2.record_social("packY", "like", "another_person")
    ck(r3.get("duplicate") is True, "同一个人再点一次 → 提示已经点过了")
    b2.record_social("packY", "comment", "u1", "这包真好用")
    b2.record_social("packY", "comment", "u1", "再补一句")
    ck(b2.social_stats("packY")["by_kind"]["comment"]["times"] == 2,
       "评论可以多次（不是点一下就算完的行为）")

    print("\n" + "═" * 70)
    print("④ 数据不够时**不许装作用回归算过**")
    print("═" * 70)
    few = [row("a", verified=1, like=5), row("b", verified=0, like=1)]
    w, src, meta = ranking.derive_weights(few)
    ck(src == "default", "样本只有 2 个包 → 用缺省权重（不硬凑）")
    ck("噪音" in meta.get("why", ""), f"而且说清为什么：{meta.get('why')}")
    ck(w == ranking.DEFAULT_WEIGHTS, "缺省权重就是那组保守值")

    none_installed = [row(f"p{i}", like=i * 3) for i in range(6)]
    w2, src2, meta2 = ranking.derive_weights(none_installed)
    ck(src2 == "default", "一个真装都没有 → 也没有地面真值可学")
    ck("地面真值" in meta2.get("why", ""), f"理由说得明白：{meta2.get('why')}")

    print("\n" + "═" * 70)
    print("⑤ 数据够了才「涌现」出权重，而且真的封顶")
    print("═" * 70)
    # 造一个"收藏能预测真装、点赞不能"的数据集
    rows = [row(f"p{i}", verified=i, save=i * 2, like=0) for i in range(6)]
    w3, src3, meta3 = ranking.derive_weights(rows)
    print(f"      学出来的权重：{ {k: round(v, 3) for k, v in w3.items()} }")
    print(f"      相关系数：{meta3['corr']}")
    ck(src3 == "derived", "**样本够了 → 权重从数据里算出来**（标 derived）")
    ck(w3["save"] > w3["like"],
       "**收藏的相关性高于点赞 → 收藏拿到更多权重**（这就是「涌现」）")
    social_sum = sum(w3[k] for k in ("like", "save", "comment", "share"))
    ck(social_sum < w3["verified"] * 2,
       f"社交信号的总权重仍被压住（社交合计 {social_sum:.2f} / 真装 {w3['verified']:.2f}）")
    ck(meta3["corr"]["save"] > 0.9, f"收藏与真装强相关（{meta3['corr']['save']}）")

    print("\n" + "═" * 70)
    print("⑥ 排序必须可解释（不许是暗箱）")
    print("═" * 70)
    r = ranking.rank([row("packZ", verified=3, save=5, like=2)], ranking.DEFAULT_WEIGHTS)[0]
    ex = ranking.explain(r, ranking.DEFAULT_WEIGHTS)
    print(f"      {ex}")
    ck("3 个真装" in ex, "解释里写清了真装几个人")
    ck("×" in ex and "=" in ex, "写清了每项权重和最终分（能自己验算）")
    ck(r["parts"]["verified"] == 3.0, "分项拆解正确（3 × 1.0）")

    print("\n" + "═" * 70)
    print("⑦ 排序是确定的（同样的输入给同样的结果）")
    print("═" * 70)
    a1 = [x["pack_id"] for x in ranking.rank([row("x", verified=1), row("y", verified=1)])]
    a2 = [x["pack_id"] for x in ranking.rank([row("y", verified=1), row("x", verified=1)])]
    ck(a1 == a2, f"输入顺序不影响结果（{a1} == {a2}）—— 平手时按 pack_id 定序")

    print("\n" + "═" * 70)
    print("⑧ 权重来源要能落盘并如实标注")
    print("═" * 70)
    ws = ranking.WeightStore(tmp / "weights.json")
    ws.put(w3, src3, meta3)
    w4, src4, meta4 = ranking.WeightStore(tmp / "weights.json").get()
    ck(src4 == "derived", "落盘后来源仍是 derived（不会退化成假装是缺省值）")
    ck(w4 == w3, "权重值一致")
    ck(bool(meta4), "meta 一起存了（界面上能说清「学到几个包」）")

    print("\n" + "═" * 70)
    print(f"结果：{len(PASS)} 通过 / {len(FAIL)} 失败")
    for f in FAIL:
        print(f"  ✗ {f}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
