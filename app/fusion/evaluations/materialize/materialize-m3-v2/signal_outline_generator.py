#!/usr/bin/env python3
"""信号增强的事实核查提纲生成器

融合两个父技能的核心能力：
- A（防刷信号验证）：六类信号分级（SELF_TEST / SAME_OWNER / REPEAT /
  UNVERIFIED / VERIFIED / AUDITED）、权重涌现、零成本防刷规则
- B（事实核查提纲）：evidence. 格式校验、主题分组、来源标注、提纲逐项回溯

运行：
    python3 signal_outline_generator.py evidence_schema.json
    python3 signal_outline_generator.py --demo
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# 常量：六类信号等级（来自父技能 A）
# ---------------------------------------------------------------------------
SIGNAL_RANKS = {
    "SELF_TEST": 0,       # 自己声明的数据，权重最低
    "SAME_OWNER": 1,      # 同主体相关方提供的数据
    "REPEAT": 2,          # 重复出现的未独立校验的数据
    "UNVERIFIED": 3,      # 未核实的独立来源
    "VERIFIED": 4,        # 已由独立第三方核实
    "AUDITED": 5,         # 经审计或权威发布
}

SIGNAL_LABELS_ZH = {
    "SELF_TEST": "自报",
    "SAME_OWNER": "同主体",
    "REPEAT": "复述",
    "UNVERIFIED": "待核实",
    "VERIFIED": "已核实",
    "AUDITED": "已审计",
}

# 零成本防刷规则（父技能 A 的三条纪律）
ANTI_GAMING_RULES = [
    "禁止把同一来源的多次复述当作多次独立验证",
    "禁止把自报数据升级为已核实（除非有第三方证据）",
    "禁止在同一会话内将待核实标记绕过核查直接采用",
]

# 信任阈值：低于此分数的证据只能进入“待核实”区
TRUST_THRESHOLD = 2.5


# ---------------------------------------------------------------------------
# 数据结构与加载
# ---------------------------------------------------------------------------
def load_evidence(path: str) -> Dict[str, Any]:
    """加载 evidence_schema.json。

    期望结构：
    {
      "topic": "...",
      "items": [
        {
          "id": "ev-001",
          "claim": "...",
          "source": "...",
          "signal": "VERIFIED" | "UNVERIFIED" | ...,
          "owner": "self" | "third_party" | ...,
          "repeat_count": 0,
          "audit": null | {...},
          "tags": ["...", "..."]
        }
      ]
    }
    """
    if not os.path.exists(path):
        raise FileNotFoundError(f"找不到证据文件: {path}")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if "items" not in data or not isinstance(data["items"], list):
        raise ValueError("evidence_schema.json 缺少 items 列表")
    return data


# ---------------------------------------------------------------------------
# 阶段 1：信号打分（来自父技能 A）
# ---------------------------------------------------------------------------
def _owner_penalty(item: Dict[str, Any]) -> float:
    """同主体惩罚：当来源与声明主体一致时降低可信度。"""
    owner = (item.get("owner") or "").lower()
    source = (item.get("source") or "").lower()
    # 检查显式标记的 SAME_OWNER 信号
    signals = item.get("signals") or {}
    if isinstance(signals, dict) and signals.get("SAME_OWNER"):
        return 1.5
    if owner in ("self", "同主体") or "self_test" in source:
        return 1.5
    if owner in ("same_owner", "related_party"):
        return 0.8
    return 0.0


def _repeat_discount(item: Dict[str, Any]) -> float:
    """复述折扣：同一来源的重复声明不增加可信度。

    返回一个 0~1 的折扣因子；重复越多折扣越大（封顶 0.7）。
    """
    rc = int(item.get("repeat_count") or 0)
    if rc <= 1:
        return 0.0
    return min(0.7, 0.2 * (rc - 1))


def _audit_bonus(item: Dict[str, Any]) -> float:
    """审计加成：存在审计记录时额外加权。"""
    audit = item.get("audit")
    if not audit:
        return 0.0
    confidence = float(audit.get("confidence", 0.5))
    return 1.0 + confidence  # 最多 +2.0


def score_signal(item: Dict[str, Any]) -> Dict[str, Any]:
    """对单条证据计算信号分数。

    分数 = rank 基础分 - 同主体惩罚 - 复述折扣 + 审计加成
    """
    signal = (item.get("signal") or "UNVERIFIED").upper()
    base = SIGNAL_RANKS.get(signal, SIGNAL_RANKS["UNVERIFIED"])

    penalty = _owner_penalty(item)
    discount = _repeat_discount(item)
    bonus = _audit_bonus(item)

    raw = base - penalty - discount + bonus
    score = max(0.0, min(5.0, raw))  # 截断到 0~5 区间

    # 应用零成本规则：自报永远不能越过 VERIFIED
    if signal == "SELF_TEST" and score > SIGNAL_RANKS["UNVERIFIED"]:
        score = float(SIGNAL_RANKS["UNVERIFIED"])

    return {
        "base": base,
        "penalty": penalty,
        "discount": discount,
        "bonus": bonus,
        "score": round(score, 3),
        "declared_signal": signal,
    }


# ---------------------------------------------------------------------------
# 阶段 2：验证状态判定
# ---------------------------------------------------------------------------
def classify_status(score_info: Dict[str, Any], item: Dict[str, Any]) -> str:
    """根据分数与原始信号，将证据分为 confirmed / needs_review / rejected。"""
    signal = score_info["declared_signal"]
    score = score_info["score"]

    # 规则：被显式标记为 SELF_TEST 且分数仍未越过阈值 → rejected
    if signal == "SELF_TEST" and score < TRUST_THRESHOLD:
        return "rejected"

    if signal == "AUDITED" and score >= 4.5:
        return "confirmed"
    if signal == "VERIFIED" and score >= 3.5:
        return "confirmed"
    if signal == "UNVERIFIED" and score >= TRUST_THRESHOLD:
        return "needs_review"

    # 同主体或复述类需要补充独立来源
    if signal in ("SAME_OWNER", "REPEAT"):
        return "needs_review"

    return "needs_review"


# ---------------------------------------------------------------------------
# 阶段 3：主题分组（来自父技能 B）
# ---------------------------------------------------------------------------
def _topic_key(item: Dict[str, Any]) -> str:
    # 优先使用显式 topic 字段
    explicit = item.get("topic")
    if explicit:
        return str(explicit)
    tags = item.get("tags") or []
    if tags:
        # 选择最具体的标签作为主题
        return str(tags[0])
    # 从 claim 里提取关键词作为兜底主题
    claim = item.get("claim", "")
    words = re.findall(r"[\u4e00-\u9fa5A-Za-z]{2,}", claim)
    return words[0] if words else "未分类"


def group_by_topic(items: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for item in items:
        groups[_topic_key(item)].append(item)
    # 让高可信度证据排在前面
    for topic in groups:
        groups[topic].sort(
            key=lambda x: x.get("_score", 0),
            reverse=True,
        )
    return dict(groups)


# ---------------------------------------------------------------------------
# 阶段 4：提纲生成（融合 B 的回溯纪律）
# ---------------------------------------------------------------------------
def render_outline(
    topic: str,
    groups: Dict[str, List[Dict[str, Any]]],
) -> str:
    lines: List[str] = []
    lines.append(f"# {topic or '事实核查提纲'}")
    lines.append("")
    lines.append(
        f"> 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  "
        f"| 信任阈值：{TRUST_THRESHOLD}  | 信号等级：SELF_TEST → AUDITED"
    )
    lines.append("")
    lines.append("## 0. 防刷纪律")
    for rule in ANTI_GAMING_RULES:
        lines.append(f"- {rule}")
    lines.append("")

    section_no = 1
    for topic_name, items in groups.items():
        lines.append(f"## {section_no}. {topic_name}")
        lines.append("")

        confirmed = [i for i in items if i["_status"] == "confirmed"]
        needs_review = [i for i in items if i["_status"] == "needs_review"]
        rejected = [i for i in items if i["_status"] == "rejected"]

        if confirmed:
            lines.append("### 已核实论点")
            for idx, item in enumerate(confirmed, 1):
                sig_zh = SIGNAL_LABELS_ZH.get(item["_declared_signal"], "未知")
                lines.append(
                    f"{idx}. **{item['claim']}** "
                    f"[{sig_zh} · 评分 {item['_score']:.2f}]"
                )
                lines.append(
                    f"   - 来源：{item.get('source', '未标注')}（{item.get('id', '?')}）"
                )
            lines.append("")

        if needs_review:
            lines.append("### 待核实论点（需补充独立来源）")
            for idx, item in enumerate(needs_review, 1):
                sig_zh = SIGNAL_LABELS_ZH.get(item["_declared_signal"], "未知")
                lines.append(
                    f"{idx}. {item['claim']} "
                    f"[{sig_zh} · 评分 {item['_score']:.2f}]"
                )
                lines.append(
                    f"   - 当前来源：{item.get('source', '未标注')}（{item.get('id', '?')}）"
                )
                if item.get("_questions"):
                    lines.append(f"   - 补充问题：{item['_questions'][0]}")
            lines.append("")

        if rejected:
            lines.append("### 已驳回（自报/低可信度）")
            for item in rejected:
                lines.append(
                    f"- {item['claim']} —— 原因：自报且未达信任阈值 "
                    f"（{item.get('source', '?')}）"
                )
            lines.append("")

        section_no += 1

    lines.append("## 附录：信号等级说明")
    for code in ["SELF_TEST", "SAME_OWNER", "REPEAT", "UNVERIFIED", "VERIFIED", "AUDITED"]:
        lines.append(f"- **{code}** ({SIGNAL_LABELS_ZH[code]})：基础分 {SIGNAL_RANKS[code]}")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 阶段 5：补充问题清单
# ---------------------------------------------------------------------------
def generate_followup_questions(items: List[Dict[str, Any]]) -> List[str]:
    questions: List[str] = []
    for item in items:
        if item["_status"] != "needs_review":
            continue
        signal = item["_declared_signal"]
        claim = item.get("claim", "")
        if signal == "SAME_OWNER":
            questions.append(f"「{claim}」是否具有非利益相关方的独立来源？")
        elif signal == "REPEAT":
            questions.append(f"「{claim}」的多次出现是否来自独立渠道，还是同一来源复述？")
        elif signal == "UNVERIFIED":
            questions.append(f"「{claim}」是否能找到 VERIFIED 或 AUDITED 级别的佐证？")
        else:
            questions.append(f"「{claim}」能否升级为 VERIFIED 或更高？")
    return questions


# ---------------------------------------------------------------------------
# 阶段 6：验证报告
# ---------------------------------------------------------------------------
def render_validation_report(items: List[Dict[str, Any]]) -> str:
    total = len(items)
    confirmed = sum(1 for i in items if i["_status"] == "confirmed")
    needs_review = sum(1 for i in items if i["_status"] == "needs_review")
    rejected = sum(1 for i in items if i["_status"] == "rejected")
    avg_score = sum(i["_score"] for i in items) / total if total else 0.0

    lines: List[str] = []
    lines.append("# 验证报告")
    lines.append("")
    lines.append(f"- 证据条数：{total}")
    lines.append(f"- 已核实：{confirmed}")
    lines.append(f"- 待核实：{needs_review}")
    lines.append(f"- 已驳回：{rejected}")
    lines.append(f"- 平均可信度：{avg_score:.2f} / 5.00")
    lines.append("")
    lines.append("## 明细")
    lines.append("")
    lines.append("| ID | 声明 | 信号 | 评分 | 状态 |")
    lines.append("|----|------|------|------|------|")
    for item in items:
        sig = SIGNAL_LABELS_ZH.get(item["_declared_signal"], "?")
        lines.append(
            f"| {item.get('id', '?')} "
            f"| {item.get('claim', '')[:40]} "
            f"| {sig} "
            f"| {item['_score']:.2f} "
            f"| {item['_status']} |"
        )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def run(evidence_path: str, out_dir: Optional[str] = None) -> Dict[str, str]:
    data = load_evidence(evidence_path)
    topic = data.get("topic", "")
    items: List[Dict[str, Any]] = data["items"]

    enriched: List[Dict[str, Any]] = []
    for item in items:
        score_info = score_signal(item)
        status = classify_status(score_info, item)
        merged = dict(item)
        merged["_score"] = score_info["score"]
        merged["_declared_signal"] = score_info["declared_signal"]
        merged["_status"] = status
        merged["_score_breakdown"] = score_info
        enriched.append(merged)

    # 生成补充问题
    needs_review_items = [i for i in enriched if i["_status"] == "needs_review"]
    questions = generate_followup_questions(enriched)
    for item, q in zip(needs_review_items, questions):
        item["_questions"] = [q]

    groups = group_by_topic(enriched)

    outline_md = render_outline(topic, groups)
    report_md = render_validation_report(enriched)
    followup_md = _render_followup(questions)

    out_dir = out_dir or os.path.dirname(os.path.abspath(evidence_path)) or "."
    # 确保输出目录存在
    os.makedirs(out_dir, exist_ok=True)
    outline_path = os.path.join(out_dir, "outline_template.md")
    report_path = os.path.join(out_dir, "validation_report.md")
    followup_path = os.path.join(out_dir, "followup_questions.md")

    with open(outline_path, "w", encoding="utf-8") as f:
        f.write(outline_md)
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(report_md)
    with open(followup_path, "w", encoding="utf-8") as f:
        f.write(followup_md)

    return {
        "outline": outline_path,
        "report": report_path,
        "followup": followup_path,
        "stats": json.dumps(
            {
                "total": len(enriched),
                "confirmed": sum(1 for i in enriched if i["_status"] == "confirmed"),
                "needs_review": sum(1 for i in enriched if i["_status"] == "needs_review"),
                "rejected": sum(1 for i in enriched if i["_status"] == "rejected"),
            },
            ensure_ascii=False,
        ),
    }


# ---------------------------------------------------------------------------
# 补充问题清单（Markdown 渲染）
# ---------------------------------------------------------------------------
def _render_followup(questions: List[str]) -> str:
    lines: List[str] = []
    lines.append("# 补充问题清单")
    lines.append("")
    lines.append(f"> 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("")
    if not questions:
        lines.append("_本次生成无待核实条目，无需追加补充问题。_")
        lines.append("")
    else:
        lines.append("以下问题由生成器针对 `needs_review` 状态的证据自动生成，供下游研究使用：")
        lines.append("")
        for idx, q in enumerate(questions, 1):
            lines.append(f"{idx}. {q}")
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 演示数据
# ---------------------------------------------------------------------------
DEMO_EVIDENCE = {
    "topic": "远程办公对员工生产力的影响",
    "items": [
        {
            "id": "ev-001",
            "claim": "远程办公使员工生产力平均提升 13%",
            "source": "Stanford 研究 2022",
            "signal": "VERIFIED",
            "owner": "third_party",
            "repeat_count": 3,
            "audit": {"confidence": 0.8},
            "tags": ["生产力", "研究"],
        },
        {
            "id": "ev-002",
            "claim": "我们公司远程办公后产出提升了 20%",
            "source": "公司内部统计",
            "signal": "SELF_TEST",
            "owner": "self",
            "repeat_count": 1,
            "audit": None,
            "tags": ["生产力", "案例"],
        },
        {
            "id": "ev-003",
            "claim": "远程办公节省通勤时间约 2 小时/天",
            "source": "新闻报道 A",
            "signal": "UNVERIFIED",
            "owner": "third_party",
            "repeat_count": 5,
            "audit": None,
            "tags": ["通勤", "时间"],
        },
        {
            "id": "ev-004",
            "claim": "远程协作工具日活用户增长 40%",
            "source": "厂商公告",
            "signal": "SAME_OWNER",
            "owner": "same_owner",
            "repeat_count": 2,
            "audit": None,
            "tags": ["工具", "增长"],
        },
        {
            "id": "ev-005",
            "claim": "远程办公导致员工孤独感上升 25%",
            "source": "哈佛商学院 2023 年报",
            "signal": "AUDITED",
            "owner": "third_party",
            "repeat_count": 1,
            "audit": {"confidence": 0.9},
            "tags": ["心理健康", "研究"],
        },
        {
            "id": "ev-006",
            "claim": "远程办公会让人更懒",
            "source": "个人博客",
            "signal": "REPEAT",
            "owner": "third_party",
            "repeat_count": 7,
            "audit": None,
            "tags": ["态度"],
        },
    ],
}


def write_demo(path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(DEMO_EVIDENCE, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="信号增强的事实核查提纲生成器")
    parser.add_argument("evidence", nargs="?", help="evidence_schema.json 路径")
    parser.add_argument("--demo", action="store_true", help="生成演示数据并运行")
    parser.add_argument("--out", dest="out_dir", default=None,
                        help="输出目录（也可写作 --out-dir）")
    parser.add_argument("--out-dir", dest="out_dir", default=None,
                        help="输出目录（与 --out 等价）")
    args = parser.parse_args(argv)

    if args.demo:
        demo_path = args.evidence or "demo_evidence.json"
        write_demo(demo_path)
        evidence_path = demo_path
    elif args.evidence:
        evidence_path = args.evidence
    else:
        parser.print_help()
        return 1

    result = run(evidence_path, args.out_dir)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())