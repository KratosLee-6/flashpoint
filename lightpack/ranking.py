#!/usr/bin/env python3
"""排序 —— 让好东西自己浮上来。

这是产品的**定义本身**（总纲 §0：「一套让好东西自己浮上来的信号系统」）。
前面做的全是"安全地装别人的东西"，这个模块才回答"**什么值得被看见**"。

核心设计：**权重不写死，从数据涌现**（总纲 §3「自我实现」那一层）

    我们不定义"什么是好闪光"，只定义"**什么行为算数**"：
        地面真值 = 「安装并跑通」（有人真的把它装到自己机器上跑起来了）
        社交信号（点赞/收藏/评论/转发）= 候选的**预测因子**
    然后问数据：**哪种社交行为最能在事后预测"真的有人装"？**
    谁能预测，谁就获得权重。

    一句话：**我们设计的是规则，不是结果。**

两条硬约束（防止"涌现"变成"失控"）

  ① **社交信号的总权重有上限（默认 40%）**。
     它们最容易刷，而地面真值最难刷 —— 所以真装的人至少占一半话语权。
     没有这条的话，刷点赞就能把榜单淹掉。
  ② **数据不够时不许装作用回归算过**。
     样本太少时相关性纯粹是噪音。样本不够就用缺省权重，并**如实标注 "default"**，
     界面上直接告诉用户"这个权重是缺省值，还没从数据里学出来"。
"""
from __future__ import annotations

import json
import time
from pathlib import Path

# 冷启动缺省：人工拍的一组保守值。**标注为 default，不假装是学出来的。**
# ⚠️ 2026-09-24 审查修：社交合计必须 ≤ SOCIAL_SHARE_CAP（0.40）——
#    之前缺省集社交合计 1.00（占总权重 50%），是全库唯一绕过 40% 硬约束的路径。
#    相对次序不变（收藏 > 评论 > 转发 > 点赞），比例按 0.40 预算重分。
DEFAULT_WEIGHTS = {
    "verified": 1.0,      # 安装并跑通（地面真值）—— 60% 话语权
    "save": 0.15,         # 收藏 —— 意图最强（"我以后要用"）
    "comment": 0.12,      # 评论 —— 要花力气
    "share": 0.08,        # 转发
    "like": 0.05,         # 点赞 —— 最廉价
}

# 学权重至少要这么多包 —— 少了相关性纯属噪音
MIN_PACKS = 5
# 社交信号加起来最多占多少（防"刷点赞压过真装了"）
SOCIAL_SHARE_CAP = 0.40
# 新鲜度加成的有效期（天）
FRESH_DAYS = 30


def _pearson(xs: list[float], ys: list[float]) -> float:
    """皮尔逊相关系数。样本太少或没方差就返回 0（**不硬凑**）。"""
    n = len(xs)
    if n < 3 or n != len(ys):
        return 0.0
    mx, my = sum(xs) / n, sum(ys) / n
    vx = sum((x - mx) ** 2 for x in xs)
    vy = sum((y - my) ** 2 for y in ys)
    if vx <= 0 or vy <= 0:
        return 0.0
    cov = sum((xs[i] - mx) * (ys[i] - my) for i in range(n))
    return cov / (vx ** 0.5 * vy ** 0.5)


def derive_weights(rows: list[dict]) -> tuple[dict, str, dict]:
    """从数据里算权重。

    入参 `rows`：每个包一行 `{"pack_id", "verified": 去重人数,
                              "like": n, "save": n, "comment": n, "share": n}`
    返回 `(weights, source, meta)`，source ∈ {"default", "derived"}。

    **算不出来就老实说算不出来** —— 这条比算不算得出来更重要：
    拿噪音当规律去排序，比用保守的缺省值糟得多。
    """
    meta = {"packs": len(rows), "min_packs": MIN_PACKS,
            "corr": {}, "cap": SOCIAL_SHARE_CAP}
    if len(rows) < MIN_PACKS:
        meta["why"] = (f"只有 {len(rows)} 个包，少于 {MIN_PACKS} 个 —— "
                       f"样本这么少，相关性纯粹是噪音")
        return dict(DEFAULT_WEIGHTS), "default", meta

    y = [float(r.get("verified", 0)) for r in rows]
    if sum(y) == 0:
        meta["why"] = "还没有任何一个包被真的「安装并跑通」—— 没有地面真值可学"
        return dict(DEFAULT_WEIGHTS), "default", meta

    raw = {}
    for k in ("like", "save", "comment", "share"):
        xs = [float(r.get(k, 0)) for r in rows]
        c = _pearson(xs, y)
        meta["corr"][k] = round(c, 3)
        raw[k] = max(0.0, c)          # 负相关不给权重（不是"反向激励"）

    # 定一个"能不能用"的线：全都没相关性就别硬凑
    if sum(raw.values()) <= 0.05:
        meta["why"] = ("所有社交信号和「真的有人装」都没有可辨相关性"
                       f"（最高 {max(meta['corr'].values(), default=0)}）—— 不硬凑")
        return dict(DEFAULT_WEIGHTS), "default", meta

    # 归一化到「社交信号总共占 SOCIAL_SHARE_CAP」
    total = sum(raw.values())
    social_budget = SOCIAL_SHARE_CAP
    w = {"verified": 1.0 - social_budget}
    for k, v in raw.items():
        w[k] = round(social_budget * (v / total), 4)
    w["verified"] = round(1.0 - sum(w[k] for k in
                                    ("like", "save", "comment", "share")), 4)

    # 把所有信号的相对量纲统一到 verified=1.0 的口径（方便和缺省值对照）
    scale = 1.0 / w["verified"] if w["verified"] > 0 else 1.0
    w = {k: round(v * scale, 4) for k, v in w.items()}
    meta["normalized_by_verified"] = round(scale, 3)
    return w, "derived", meta


def _freshness(ts: float, now: float | None = None) -> float:
    """新鲜度：30 天内线性衰减到 0。**给新东西一点机会，不然榜单会冻住。**"""
    now = time.time() if now is None else now
    age_days = (now - (ts or 0)) / 86400.0
    if age_days <= 0:
        return 1.0
    return max(0.0, 1.0 - age_days / FRESH_DAYS)


def _sat(n: float) -> float:
    """社交信号的**边际递减**：用对数，不是线性。

    ⚠️ 这个函数是必须的（2026-09-17 算出来才发现）：
       只给社交信号"封顶 40% 权重"**根本封不住** ——
       权重是封顶了，但**计数是无界的**：
           1000 个赞 × 0.1 = 100  >  10 个真装 × 1.0 = 10
       也就是说刷 1000 个赞能压过 10 个真装，那个"上限"是纸糊的。
       加了 log 之后：
           log1p(1000) ≈ 6.9 × 0.67 = 4.6  <  10 个真装 = 10  ✅
       **权重上限 + 边际递减，两个一起才成立。**
    """
    import math
    return math.log1p(max(0.0, n))


def score_of(pack_row: dict, w: dict, now: float | None = None) -> dict:
    """算一个包的分，**并把每一项拆开**（界面要能解释"它为什么排这里"）。

    为什么要拆开：排序是最容易被怀疑"是不是暗箱"的地方。
    拆开之后每个包都能点开看"11 个真装 × 1.0 + 3 个收藏 × 0.35 …"。

    口径：**真装用线性**（100 个装就该是 10 个装的 10 倍），
         **社交信号用对数**（第 100 个赞远不值第 1 个 —— 见 `_sat`）。
    """
    parts = {
        # 地面真值：线性。它最难刷，就该按真实数量说话。
        "verified": float(pack_row.get("verified", 0)) * float(w.get("verified", 1.0)),
    }
    for k in ("like", "save", "comment", "share"):
        parts[k] = round(_sat(float(pack_row.get(k, 0))) * float(w.get(k, 0)), 4)
    fresh = _freshness(pack_row.get("latest_ts", 0), now)
    parts["freshness"] = round(0.3 * fresh, 4)
    return {"score": round(sum(parts.values()), 4), "parts": parts,
            "freshness": round(fresh, 3)}


def rank(rows: list[dict], weights: dict | None = None,
         now: float | None = None) -> list[dict]:
    """排序。返回带 score / parts / why / rank 的列表（已按分降序）。

    `why` **跟着排序一起给**，不是让调用方自己拼 ——
    排序必须可解释，那就别让解释变成"可选的一步"（可选的那步最后都会没人做）。
    """
    w = weights or DEFAULT_WEIGHTS
    out = []
    for i, r in enumerate(rows):
        s = score_of(r, w, now)
        out.append({**r, **s, "_i": i})
    out.sort(key=lambda x: (-x["score"], x.get("pack_id", "")))
    for n, x in enumerate(out, 1):
        x["rank"] = n
        x["why"] = explain(x, w)
        x.pop("_i", None)
    return out


def explain(row: dict, w: dict) -> str:
    """一句话说清它为什么排这里。**排序必须可解释，否则就是暗箱。**

    ⚠️ 每一项都必须**能自己验算**（spec 24 §5）—— 2026-09-24 审查修：
    社交信号实际按 `log1p` 边际递减计分（score_of/_sat），之前这里印的是
    线性算式（`1000 个like × 0.10`），用户照它验算必然对不上。现在直接
    印分项实际值（parts），等号两边严格成立。
    """
    p = row.get("parts") or {}
    bits = [f"{int(row.get('verified', 0))} 个真装 × {w.get('verified', 1):.2f}"]
    for k in ("save", "comment", "share", "like"):
        n = int(row.get(k, 0))
        if n:
            bits.append(f"{n} 个{k} × {w.get(k, 0):.2f}（边际递减后 +{p.get(k, 0):.2f}）")
    if p.get("freshness"):
        bits.append(f"新鲜度 +{p['freshness']:.2f}")
    return " + ".join(bits) + f" = {row.get('score', 0):.2f}"


# ── 权重落盘（可选）────────────────────────────────────────────────────
class WeightStore:
    """把学出来的权重存下来，并**记录它的来源**（default / derived）。

    为什么要存来源：界面上必须能说清"这是算出来的"还是"这是拍脑袋的缺省值"。
    混在一起展示 = 让人以为缺省值也是数据得出的。
    """

    def __init__(self, path: Path):
        self.path = Path(path)
        self.data: dict = {}
        if self.path.is_file():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                pass

    def get(self) -> tuple[dict, str, dict]:
        w = self.data.get("weights") or DEFAULT_WEIGHTS
        return w, self.data.get("source", "default"), self.data.get("meta", {})

    def put(self, weights: dict, source: str, meta: dict) -> None:
        self.data = {"weights": weights, "source": source, "meta": meta,
                     "at": time.time(),
                     "at_h": time.strftime("%Y-%m-%d %H:%M:%S")}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2),
                             encoding="utf-8")
