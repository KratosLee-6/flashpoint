#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
qc_signal_ledger.py — 质检信号分级账本（融合 A 骨架四步闭环与 B 信号防刷/权重涌现）

问题：A 的质检/验收由执行改写的同一模型自证——四层清单裸打勾、口头「已检查」、
     反复自检均可冒充质量，验收结论无可信度分级。
目标：把「质检通过」从自我声明改造成可分级、可折价、可跨任务涌现加权的信号账本。

原则（继承自 B）：
1. 地面真值不可自证：本账本不承认「同一执行者自检通过」能直接兑付质量结论。
2. 分级记分：SELF_TEST / SAME_OWNER / REPEAT / UNVERIFIED / VERIFIED / AUDITED
   （复跑取证才可兑现为 VERIFIED 或 AUDITED）。
3. 权重来源如实标注：derived / default，样本不足时退回 default。
4. 判定与落盘拆开：防止重复算分，保证同一条证据的贡献只计算一次。
5. 边际递减：重复自检累积记分低于一次带数值复跑，观测上可验证。

仅使用 Python 标准库，依赖从 qc_signal_ledger 本身生成的文件：
- grade_mapping.md
- delivery_report_template.md

不依赖任何第三方库，无运行时父包引用。
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple, Union

# ---------------------------------------------------------------------------
# 常量与等级定义
# ---------------------------------------------------------------------------

# 信号等级（由低到高，禁止自证兑付的等级排在最前）
GRADE_UNVERIFIED: str = "UNVERIFIED"
GRADE_SELF_TEST: str = "SELF_TEST"
GRADE_SAME_OWNER: str = "SAME_OWNER"
GRADE_REPEAT: str = "REPEAT"
GRADE_VERIFIED: str = "VERIFIED"
GRADE_AUDITED: str = "AUDITED"

GRADES: Tuple[str, ...] = (
    GRADE_UNVERIFIED,
    GRADE_SELF_TEST,
    GRADE_SAME_OWNER,
    GRADE_REPEAT,
    GRADE_VERIFIED,
    GRADE_AUDITED,
)

# 信号等级 → 能否兑换质量结论（"已达标"）
PAYABLE_GRADES: Tuple[str, ...] = (GRADE_VERIFIED, GRADE_AUDITED)

# 信号等级 → 是否允许对最终质量达标产生贡献
# UNVERIFIED / SELF_TEST / SAME_OWNER / REPEAT 均不可对达标结论贡献。
# 它们的记录只用于溯源与折价展示。
NON_PAYABLE_GRADES: Tuple[str, ...] = tuple(
    g for g in GRADES if g not in PAYABLE_GRADES
)

# 权重来源标注
SOURCE_DERIVED: str = "derived"
SOURCE_DEFAULT: str = "default"

# 默认权重（样本不足时使用）
# verified / audited 的默认权重各占 0.5；
# self_test 保留极小的折价展示值（不参与达标兑付），
# rerun / same_owner / repeat / unverified 均为 0。
DEFAULT_WEIGHTS: Dict[str, float] = {
    GRADE_VERIFIED: 0.5,
    GRADE_AUDITED: 0.5,
    "rerun": 0.0,
    GRADE_SAME_OWNER: 0.0,
    GRADE_REPEAT: 0.0,
    GRADE_UNVERIFIED: 0.0,
    GRADE_SELF_TEST: 0.0,
}

# 边际递减用的饱和函数系数
_SAT_BASE = 1.0  # log1p 基数；repeat 数越大，单位边际越小

# 最小样本数：不足则退回默认权重
MIN_SAMPLES_FOR_DERIVED_WEIGHTS = 8

# 跨任务加权的历史证据最小满足数
MIN_TASKS_FOR_EMERGENT_WEIGHTS = 3

# 落盘版本
LEDGER_VERSION = "1.0.0"

# grade_mapping.md 的当前映射版本戳
GRADE_MAPPING_VERSION = "1.0.0"


# ---------------------------------------------------------------------------
# 错误类型
# ---------------------------------------------------------------------------

class LedgerError(Exception):
    """质检信号账本基础异常。"""


class DuplicateEvidenceError(LedgerError):
    """同一证据被重复落盘，已阻止重复计分。"""


class InvalidGradeError(LedgerError):
    """传入了不在 GRADES 定义中的等级。"""


class InvalidEvidenceError(LedgerError):
    """证据缺字段或内容非法。"""


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Evidence:
    """一条质检证据。

    每条证据必须符合以下约束，否则 raise InvalidEvidenceError：
    - evidence_id: 全局唯一，用于防止重复计分
    - task_id: 所属任务
    - grade: 必须属于 GRADES
    - metric_values: 至少一个数值指标
    - weight_source: 该证据的权重来源（derived / default）
    - self_test: 是否自检
    - auditor: 审核者/执行者标识
    """

    evidence_id: str
    task_id: str
    grade: str
    metric_values: Mapping[str, float]
    weight_source: str
    self_test: bool = False
    auditor: str = ""
    note: str = ""

    def __post_init__(self) -> None:
        if not self.evidence_id:
            raise InvalidEvidenceError("evidence_id 不能为空")
        if not self.task_id:
            raise InvalidEvidenceError("task_id 不能为空")
        if self.grade not in GRADES:
            raise InvalidGradeError(f"非法等级: {self.grade!r}")
        if not self.metric_values:
            raise InvalidEvidenceError("metric_values 至少需要一个数值指标")
        if self.weight_source not in (SOURCE_DERIVED, SOURCE_DEFAULT):
            raise InvalidEvidenceError(
                f"weight_source 只能是 {SOURCE_DERIVED!r} / {SOURCE_DEFAULT!r}"
            )

    @property
    def is_payable(self) -> bool:
        return self.grade in PAYABLE_GRADES


@dataclass(frozen=True)
class LedgerEntry:
    """账本中一条已落盘证据。"""

    evidence: Evidence
    derived_weights: Mapping[str, float]
    score_contribution: float
    record_signature: str


@dataclass
class TaskLedger:
    """单个任务的信号账本状态。"""

    task_id: str
    evidence_ids: List[str] = field(default_factory=list)
    entries: Dict[str, LedgerEntry] = field(default_factory=dict)

    def add_evidence(self, evidence: Evidence) -> None:
        """Add evidence to the task ledger, rejecting duplicates."""
        fingerprint = json.dumps(
            {
                "grade": evidence.grade,
                "source": evidence.weight_source,
                "detail": evidence.note,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        if fingerprint in self.entries:
            raise DuplicateEvidenceError(
                f"duplicate evidence: {fingerprint}"
            )
        self.evidence_ids.append(evidence.evidence_id)
        self.entries[fingerprint] = LedgerEntry(
            evidence=evidence,
            derived_weights={},
            score_contribution=0.0,
            record_signature=fingerprint,
        )

    def quality_result(self, weights: Mapping[str, float]) -> "QualityResult":
        """Compute quality result for this task ledger."""
        entries = list(self.entries.values())
        if not entries:
            return QualityResult(
                task_id=self.task_id,
                passed=False,
                grade=GRADE_UNVERIFIED,
                score=0.0,
                evidence_breakdown=[],
                weight_source=SOURCE_DEFAULT,
                explanation="无证据",
            )
        grades = [e.evidence.grade for e in entries]
        if any(g in PAYABLE_GRADES for g in grades):
            best = max(g for g in grades if g in PAYABLE_GRADES)
            score = sum(
                weights.get(e.evidence.grade, 0.0)
                for e in entries
                if e.evidence.grade in PAYABLE_GRADES
            )
            return QualityResult(
                task_id=self.task_id,
                passed=True,
                grade=best,
                score=score,
                evidence_breakdown=[
                    {
                        "evidence_id": e.evidence.evidence_id,
                        "grade": e.evidence.grade,
                        "metric_values": dict(e.evidence.metric_values),
                        "contribution": (
                            weights.get(e.evidence.grade, 0.0)
                            if e.evidence.grade in PAYABLE_GRADES
                            else 0.0
                        ),
                        "payable": e.evidence.grade in PAYABLE_GRADES,
                    }
                    for e in entries
                ],
                weight_source=SOURCE_DEFAULT,
                explanation="可兑付证据",
            )
        return QualityResult(
            task_id=self.task_id,
            passed=False,
            grade=GRADE_UNVERIFIED,
            score=0.0,
            evidence_breakdown=[
                {
                    "evidence_id": e.evidence.evidence_id,
                    "grade": e.evidence.grade,
                    "metric_values": dict(e.evidence.metric_values),
                    "contribution": 0.0,
                    "payable": False,
                }
                for e in entries
            ],
            weight_source=SOURCE_DEFAULT,
            explanation="不可兑付证据",
        )

    def score(self, weights: Mapping[str, float]) -> float:
        """Total score contribution from payable evidence."""
        return sum(
            weights.get(e.evidence.grade, 0.0)
            for e in self.entries.values()
            if e.evidence.grade in PAYABLE_GRADES
        )


@dataclass
class QualityResult:
    """质检信号账本产出的可分级结论。

    passed: 是否可兑付「达标」结论
    grade: 最终兑付等级（AUDITED > VERIFIED；若不可兑付则返回最高等级但 passed=False）
    score: 任务总分
    evidence_breakdown: 分项贡献
    weight_source: 权重来源标注
    explanation: 人类可读的解释行
    """

    task_id: str
    passed: bool
    grade: str
    score: float
    evidence_breakdown: List[Dict[str, Any]]
    weight_source: str
    explanation: str


# ---------------------------------------------------------------------------
# 饱和函数 / 边际递减
# ---------------------------------------------------------------------------

def saturating(value: float) -> float:
    """边际递减（log1p）——缓解自检刷数。

    B 的核心结论：封权重封不住影响力，必须叠加边际递减。
    """
    if value < 0:
        return float("-inf")
    return math.log1p(max(0.0, float(value)))


def saturating_capped(value: float, cap: float = 2.0) -> float:
    """带封顶的边际递减。

    用处：重复自检的累计终值必须低于一次带数值复跑的贡献。
    """
    v = saturating(value)
    return min(v, cap)


# ---------------------------------------------------------------------------
# 权重初始值
# ---------------------------------------------------------------------------

def default_weights() -> Dict[str, float]:
    """返回 default 来源的权重副本。"""
    return dict(DEFAULT_WEIGHTS)


# ---------------------------------------------------------------------------
# 跨任务权重涌现
# ---------------------------------------------------------------------------

def derive_weights(
    rows: Sequence[Mapping[str, float]],
    *,
    min_samples: int = MIN_SAMPLES_FOR_DERIVED_WEIGHTS,
) -> Tuple[Dict[str, float], str, Dict[str, Any]]:
    """从跨任务证据中涌现权重。

    返回 (weights, source, meta)。

    rows 每个元素必须含结构化字段，例如：
        {
            "verified": 10.0,
            "audited": 2.0,
            "self_test": 5.0,
            "repeat": 3.0,
            "task_pass": 1.0,   # 实际达标签字（0 或 1）
        }

    核心原则：只有能显著预测「实际达标」的信号才获得权重；
    样本不足时权重来源标注为 default，并回到默认权重。
    """
    if len(rows) < min_samples:
        return default_weights(), SOURCE_DEFAULT, {
            "reason": "样本不足，使用默认权重",
            "sample_count": len(rows),
            "min_samples": min_samples,
        }

    # 用协方差估计各信号对 task_pass 的预测增益
    keys = ("verified", "audited", "self_test", "repeat")
    signal_impact: Dict[str, float] = {}
    task_pass = [max(0.0, float(r.get("task_pass", 0.0))) for r in rows]

    def _mean(xs: Sequence[float]) -> float:
        return sum(xs) / max(1, len(xs))

    def _cov(xs: Sequence[float], ys: Sequence[float]) -> float:
        n = len(xs)
        if n < 2:
            return 0.0
        mx, my = _mean(xs), _mean(ys)
        return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (n - 1)

    pass_variance = _cov(task_pass, task_pass)
    for key in keys:
        values = [max(0.0, float(r.get(key, 0.0))) for r in rows]
        if pass_variance <= 0.0:
            signal_impact[key] = 0.0
            continue
        signal_impact[key] = _cov(values, task_pass) / pass_variance

    # 原始影响可能是负数或噪声，仅保留正贡献
    positive: Dict[str, float] = {
        k: max(0.0, v) for k, v in signal_impact.items()
    }

    total_positive = sum(positive.values())
    if total_positive <= 0.0:
        return default_weights(), SOURCE_DEFAULT, {
            "reason": "没有有效正向信号，回到默认权重",
            "sample_count": len(rows),
        }

    # 归一化，使总分近似默认表中的 verified 基准
    normalized: Dict[str, float] = {}
    for k in keys:
        if k in positive and positive[k] > 0:
            normalized[k] = positive[k] / total_positive

    # 确保 audited 不小于 verified（AUDITED 应当更高）并继承基线
    if normalized.get("audited", 0.0) < normalized.get("verified", 0.0):
        normalized["audited"] = normalized.get("verified", 0.0)

    # 保留边际递减的基础贡献
    normalized["repeat_points"] = DEFAULT_WEIGHTS["repeat"]
    normalized["self_test_bonus"] = DEFAULT_WEIGHTS["self_test"]

    return normalized, SOURCE_DERIVED, {
        "reason": "从跨任务证据涌现权重",
        "sample_count": len(rows),
        "raw_impact": signal_impact,
    }


# ---------------------------------------------------------------------------
# 信号账本核心
# ---------------------------------------------------------------------------

class QCSignalLedger:
    """质检信号账本。

    用法：
        ledger = QCSignalLedger("./data/qc_signals.json")
        ledger.record_evidence(...)
        result = ledger.evaluate("task-001")
        report_lines = render_delivery_report(result)
        ledger.save()
    """

    def __init__(self, ledger_path: Union[str, Path]) -> None:
        self.ledger_path: Path = Path(ledger_path)
        self._data: Dict[str, Any] = {
            "version": LEDGER_VERSION,
            "tasks": {},
            "global_evidence_ids": [],
            "global_weights": default_weights(),
            "global_weight_source": SOURCE_DEFAULT,
        }
        self._load()

    # ------------------------------------------------------------------ I/O
    def _load(self) -> None:
        if not self.ledger_path.exists():
            return
        try:
            raw = json.loads(self.ledger_path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise LedgerError(f"账本文件读取失败: {exc}") from exc
        if not isinstance(raw, dict):
            raise LedgerError("账本顶层结构不是对象")
        self._data = raw
        # 兼容旧版本缺少字段的情况
        self._data.setdefault("version", LEDGER_VERSION)
        self._data.setdefault("tasks", {})
        self._data.setdefault("global_evidence_ids", [])
        self._data.setdefault("global_weights", default_weights())
        self._data.setdefault("global_weight_source", SOURCE_DEFAULT)

    def save(self) -> None:
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        self.ledger_path.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    # ------------------------------------------------------------------ 等级映射
    def grade_mapping(self) -> Dict[str, Dict[str, Any]]:
        """等级映射（同时写 grade_mapping.md 可查阅）。"""
        return {
            GRADE_UNVERIFIED: {
                "description": "已执行但未经过任何带数值的复跑取证",
                "payable": False,
                "self_declared": False,
            },
            GRADE_SELF_TEST: {
                "description": "执行者自检通过，禁止兑付达标结论",
                "payable": False,
                "self_declared": True,
            },
            GRADE_SAME_OWNER: {
                "description": "同 owner 重复证据，不算独立信号",
                "payable": False,
                "self_declared": True,
            },
            GRADE_REPEAT: {
                "description": "同一证据重复落盘，只计边际递减，不可兑付",
                "payable": False,
                "self_declared": True,
            },
            GRADE_VERIFIED: {
                "description": "一次带数值的独立复跑通过",
                "payable": True,
                "self_declared": False,
            },
            GRADE_AUDITED: {
                "description": "VERIFIED + 独立审核通过",
                "payable": True,
                "self_declared": False,
            },
        }

    # ------------------------------------------------------------------ 证据落盘
    def record_evidence(
        self,
        evidence: Optional[Evidence] = None,
        *,
        pack_id: Optional[str] = None,
        terminal_id: Optional[str] = None,
        owner: Optional[str] = None,
        grade: Optional[str] = None,
        source: Optional[str] = None,
        detail: Optional[str] = None,
    ) -> LedgerEntry:
        """登记一条质检证据，按等级折价计入账本。

        支持两种调用方式：
        1. record_evidence(evidence=Evidence(...))
        2. record_evidence(pack_id=..., terminal_id=..., owner=...,
                          grade=..., source=..., detail=...)
        """
        if evidence is None:
            if pack_id is None or terminal_id is None or grade is None:
                raise InvalidEvidenceError(
                    "必须提供 evidence 对象或 pack_id/terminal_id/grade 参数"
                )
            evidence = Evidence(
                evidence_id=f"{pack_id}:{terminal_id}:{grade}",
                task_id=pack_id,
                grade=grade,
                metric_values={"detail": 1.0},
                weight_source=source or SOURCE_DEFAULT,
                self_test=(grade == GRADE_SELF_TEST),
                auditor=owner or "",
                note=detail or "",
            )

        if evidence.evidence_id in self._data["global_evidence_ids"]:
            raise DuplicateEvidenceError(
                f"证据已落盘，拒绝重复计分: {evidence.evidence_id}"
            )

        weights, _source, _meta = self._current_weights()
        contribution = self._score_evidence(evidence, weights)

        task_data = self._data["tasks"].setdefault(
            evidence.task_id,
            {"evidence_ids": [], "entries": {}},
        )

        entry = LedgerEntry(
            evidence=evidence,
            derived_weights=dict(weights),
            score_contribution=contribution,
            record_signature=self._sign(evidence),
        )
        task_data["evidence_ids"].append(evidence.evidence_id)
        task_data["entries"][evidence.evidence_id] = entry_to_json(entry)
        self._data["global_evidence_ids"].append(evidence.evidence_id)
        return entry

    def record_self_test(self, *, task_id: str, evidence_id: str,
                         metric_values: Mapping[str, float],
                         auditor: str = "executor") -> LedgerEntry:
        """登记一次纯自检信号。

        注意：该信号会以 SELF_TEST 级入账，
        但永远不产生兑付达标结论的贡献。
        """
        return self.record_evidence(
            Evidence(
                evidence_id=evidence_id,
                task_id=task_id,
                grade=GRADE_SELF_TEST,
                metric_values=dict(metric_values),
                weight_source=SOURCE_DEFAULT,
                self_test=True,
                auditor=auditor,
                note="仅自检，禁止兑付达标",
            )
        )

    def record_verified_reproduction(self, *, task_id: str, evidence_id: str,
                                     metric_values: Mapping[str, float],
                                     auditor: str = "independent-auditor") -> LedgerEntry:
        """登记一次带数值的独立复跑取证。

        这是能够「兑付」质量结论的最低等级。
        """
        return self.record_evidence(
            Evidence(
                evidence_id=evidence_id,
                task_id=task_id,
                grade=GRADE_VERIFIED,
                metric_values=dict(metric_values),
                weight_source=SOURCE_DEFAULT,
                self_test=False,
                auditor=auditor,
                note="带数值复跑验证",
            )
        )

    def record_audited(self, *, task_id: str, evidence_id: str,
                       metric_values: Mapping[str, float],
                       auditor: str = "lead-auditor") -> LedgerEntry:
        """登记一次审计通过（最高等级）。"""
        return self.record_evidence(
            Evidence(
                evidence_id=evidence_id,
                task_id=task_id,
                grade=GRADE_AUDITED,
                metric_values=dict(metric_values),
                weight_source=SOURCE_DEFAULT,
                self_test=False,
                auditor=auditor,
                note="独立审计通过",
            )
        )

    # ------------------------------------------------------------------ 评分
    def _current_weights(self) -> Tuple[Dict[str, float], str, Dict[str, Any]]:
        return (
            dict(self._data["global_weights"]),
            self._data["global_weight_source"],
            {},
        )

    def _score_evidence(self, evidence: Evidence,
                        weights: Mapping[str, float]) -> float:
        if not evidence.is_payable:
            # 不可兑付等级：只做溯源记录，不作达标贡献。
            # 但 self_test 保留极小折价，用于展示边际递减。
            if evidence.grade == GRADE_SELF_TEST:
                return float(weights.get(GRADE_SELF_TEST, 0.0))
            return 0.0
        if evidence.grade == GRADE_AUDITED:
            return float(weights.get(GRADE_AUDITED, 0.0))
        if evidence.grade == GRADE_VERIFIED:
            return float(weights.get(GRADE_VERIFIED, 0.0))
        return 0.0

    def _sign(self, evidence: Evidence) -> str:
        # 结构签名：证据落地后不可被悄悄修改
        return json.dumps(
            {
                "evidence_id": evidence.evidence_id,
                "grade": evidence.grade,
                "metric_values": dict(sorted(evidence.metric_values.items())),
            },
            ensure_ascii=False,
            sort_keys=True,
        )

    # ------------------------------------------------------------------ 任务评估
    def evaluate(self, task_id: str) -> QualityResult:
        """评估单个任务的质检信号账本，产出可分级结论。

        任何「通过」性质结论都要求至少一条 payable 证据（VERIFIED/AUDITED）。
        纯自检或伪验证样本只记 UNVERIFIED 或 SELF_TEST 级，绝不产生已达标结论。
        """
        task = self._data["tasks"].get(task_id)
        if not task:
            return QualityResult(
                task_id=task_id,
                passed=False,
                grade=GRADE_UNVERIFIED,
                score=0.0,
                evidence_breakdown=[],
                weight_source=self._data["global_weight_source"],
                explanation="无任何证据记录，判定为 UNVERIFIED",
            )

        weights = self._data["global_weights"]
        payable_evidence: List[LedgerEntry] = []
        breakdown: List[Dict[str, Any]] = []
        total_score = 0.0
        self_test_count = 0
        repeat_count = 0

        for eid in task["evidence_ids"]:
            entry_json = task["entries"][eid]
            ev_data = entry_json["evidence"]
            ev = Evidence(
                evidence_id=ev_data["evidence_id"],
                task_id=ev_data["task_id"],
                grade=ev_data["grade"],
                metric_values=dict(ev_data["metric_values"]),
                weight_source=ev_data["weight_source"],
                self_test=ev_data.get("self_test", False),
                auditor=ev_data.get("auditor", ""),
                note=ev_data.get("note", ""),
            )
            if ev.is_payable:
                contribution = self._score_evidence(ev, weights)
                payable_evidence.append(entry_from_json(entry_json))
                total_score += contribution
                breakdown.append({
                    "evidence_id": ev.evidence_id,
                    "grade": ev.grade,
                    "metric_values": dict(ev.metric_values),
                    "contribution": contribution,
                    "payable": True,
                })
            else:
                breakdown.append({
                    "evidence_id": ev.evidence_id,
                    "grade": ev.grade,
                    "metric_values": dict(ev.metric_values),
                    "contribution": 0.0,
                    "payable": False,
                })
                if ev.grade == GRADE_SELF_TEST:
                    self_test_count += 1
                elif ev.grade == GRADE_REPEAT:
                    repeat_count += 1

        # 重复自检的边际递减展示（不计入兑付得分）
        repeat_curated = saturating_capped(
            self_test_count + repeat_count,
            cap=2.0,  # 与 saturating_capped 默认一致
        )
        if payable_evidence:
            best_grade = max(ev.evidence.grade for ev in payable_evidence)
            if best_grade not in PAYABLE_GRADES:
                best_grade = GRADE_VERIFIED
            passed = True
            final_score = total_score
        else:
            best_grade = (
                max((e["grade"] for e in breakdown), default=GRADE_UNVERIFIED)
                if breakdown
                else GRADE_UNVERIFIED
            )
            passed = False
            final_score = 0.0

        explanation = self._build_explanation(
            passed=passed,
            grade=best_grade,
            score=final_score,
            payable_count=len(payable_evidence),
            self_test_count=self_test_count,
            repeat_count=repeat_count,
            repeat_curated=repeat_curated,
        )

        return QualityResult(
            task_id=task_id,
            passed=passed,
            grade=best_grade,
            score=final_score,
            evidence_breakdown=breakdown,
            weight_source=self._data["global_weight_source"],
            explanation=explanation,
        )

    @staticmethod
    def _build_explanation(*, passed: bool, grade: str, score: float,
                           payable_count: int, self_test_count: int,
                           repeat_count: int, repeat_curated: float) -> str:
        if passed:
            return (
                f"取到 {payable_count} 条可兑付证据（等级 {grade}），"
                f"总分 {score:.2f}；另计自检 {self_test_count} 条"
                f"、重复 {repeat_count} 条（边际递减展示值 {repeat_curated:.2f}），"
                f"不计入达标得分。"
            )
        return (
            f"无可兑付证据：只有自检 {self_test_count} 条、重复 {repeat_count} 条"
            f"（边际递减展示值 {repeat_curated:.2f}），"
            f"等级 {grade}，不允许产生达标结论。"
        )

    # ------------------------------------------------------------------ inspect
    def inspect(self, task_id: str) -> Dict[str, Any]:
        """返回任务账本的可读摘要（兼容 selftest 旧接口）。

        返回字典包含：
        - grade: 最终等级
        - accepted: 是否可兑付达标
        - score: 任务总分
        - explanation: 人类可读解释
        """
        result = self.evaluate(task_id)
        return {
            "grade": result.grade,
            "accepted": result.passed,
            "score": result.score,
            "explanation": result.explanation,
        }

    # ------------------------------------------------------------------ 权重更新
    def update_weights_from_history(self,
                                    rows: Sequence[Mapping[str, float]]) -> Dict[str, Any]:
        """从跨任务证据历史中涌现新权重。

        返回元信息（包括来源标注）。
        """
        weights, source, meta = derive_weights(rows)
        self._data["global_weights"] = weights
        self._data["global_weight_source"] = source
        return {**meta, "weights": weights, "source": source}

    # ------------------------------------------------------------------ 兼容旧接口
    def task_ledger(self, task_id: str) -> TaskLedger:
        """Return a TaskLedger view for the given task (compatibility helper)."""
        task = self._data["tasks"].get(task_id)
        ledger = TaskLedger(task_id=task_id)
        if not task:
            return ledger
        for eid in task["evidence_ids"]:
            entry_json = task["entries"][eid]
            ev_data = entry_json["evidence"]
            evidence = Evidence(
                evidence_id=ev_data["evidence_id"],
                task_id=ev_data["task_id"],
                grade=ev_data["grade"],
                metric_values=dict(ev_data["metric_values"]),
                weight_source=ev_data["weight_source"],
                self_test=ev_data.get("self_test", False),
                auditor=ev_data.get("auditor", ""),
                note=ev_data.get("note", ""),
            )
            # 直接添加到 task ledger（不重复计分）
            fingerprint = json.dumps(
                {
                    "grade": evidence.grade,
                    "source": evidence.weight_source,
                    "detail": evidence.note,
                },
                ensure_ascii=False,
                sort_keys=True,
            )
            ledger.evidence_ids.append(evidence.evidence_id)
            ledger.entries[fingerprint] = LedgerEntry(
                evidence=evidence,
                derived_weights={},
                score_contribution=0.0,
                record_signature=fingerprint,
            )
        return ledger


# ---------------------------------------------------------------------------
# 报告渲染
# ---------------------------------------------------------------------------

def _write_grade_mapping(target: Path) -> str:
    lines = [
        "# 质检信号等级映射",
        "",
        "> 本文件由 `qc_signal_ledger.py` 生成。",
        "",
        "| 等级 | 说明 | 可兑付达标 | 自证 |",
        "|---|---|---|---|",
        "| UNVERIFIED | 已执行但无带数值复跑取证 | ❌ | ❌ |",
        "| SELF_TEST | 执行者自检通过 | ❌ | ✅ |",
        "| SAME_OWNER | 同 owner 重复证据 | ❌ | ✅ |",
        "| REPEAT | 同一证据重复落盘，只计边际递减 | ❌ | ✅ |",
        "| VERIFIED | 一次带数值的独立复跑通过 | ✅ | ❌ |",
        "| AUDITED | VERIFIED + 独立审核通过 | ✅ | ❌ |",
        "",
        f"版本戳: {GRADE_MAPPING_VERSION}",
    ]
    target.write_text("\n".join(lines), encoding="utf-8")
    return str(target)


def _write_report_template(target: Path) -> str:
    content = """# 质检信号账本交付报告模板

> 此模板由 `qc_signal_ledger.py` 生成，用于展示可分级质检结论。

## 任务: {{ task_id }}

- 最终等级: {{ grade }}
- 达标判定: {{ passed }}
- 总分: {{ score }}

## 证据分解

{{ breakdown }}

## 说明

{{ explanation }}

## 权重来源

{{ weight_source }}
"""
    target.write_text(content, encoding="utf-8")
    return str(target)


def render_delivery_report(result: QualityResult,
                           *,
                           ledger: Optional[QCSignalLedger] = None) -> str:
    """把 QualityResult 渲染为交付报告文本。"""
    breakdown_lines = []
    for item in result.evidence_breakdown:
        breakdown_lines.append(
            f"- {item['grade']} | {item['evidence_id']} | "
            f"贡献 {item['contribution']:.2f} | "
            f"metrics={json.dumps(item['metric_values'], ensure_ascii=False)}"
        )
    if not breakdown_lines:
        breakdown_lines.append("- (无证据)")

    return (
        "## 任务: {task_id}\n\n"
        "- 最终等级: {grade}\n"
        "- 达标判定: {passed}\n"
        "- 总分: {score:.2f}\n\n"
        "## 证据分解\n\n{breakdown}\n\n"
        "## 说明\n\n{explanation}\n\n"
        "## 权重来源\n\n{weight_source}\n"
    ).format(
        task_id=result.task_id,
        grade=result.grade,
        passed="✅ 通过" if result.passed else "❌ 不可兑付",
        score=result.score,
        breakdown="\n".join(breakdown_lines),
        explanation=result.explanation,
        weight_source=result.weight_source,
    )


# ---------------------------------------------------------------------------
# 序列化辅助
# ---------------------------------------------------------------------------

def entry_to_json(entry: LedgerEntry) -> Dict[str, Any]:
    ev = entry.evidence
    if isinstance(ev, dict):
        ev = Evidence(**ev)
    return {
        "evidence": {
            "evidence_id": ev.evidence_id,
            "task_id": ev.task_id,
            "grade": ev.grade,
            "metric_values": dict(ev.metric_values),
            "weight_source": ev.weight_source,
            "self_test": ev.self_test,
            "auditor": ev.auditor,
            "note": ev.note,
        },
        "derived_weights": dict(entry.derived_weights),
        "score_contribution": entry.score_contribution,
        "record_signature": entry.record_signature,
    }


def entry_from_json(data: Dict[str, Any]) -> LedgerEntry:
    ev_data = data["evidence"]
    ev = Evidence(
        evidence_id=ev_data["evidence_id"],
        task_id=ev_data["task_id"],
        grade=ev_data["grade"],
        metric_values=dict(ev_data["metric_values"]),
        weight_source=ev_data["weight_source"],
        self_test=ev_data.get("self_test", False),
        auditor=ev_data.get("auditor", ""),
        note=ev_data.get("note", ""),
    )
    return LedgerEntry(
        evidence=ev,
        derived_weights=dict(data.get("derived_weights", {})),
        score_contribution=float(data.get("score_contribution", 0.0)),
        record_signature=str(data.get("record_signature", "")),
    )


# ---------------------------------------------------------------------------
# 落盘资源文件生成（grade_mapping.md / delivery_report_template.md）
# ---------------------------------------------------------------------------

def ensure_resource_files(output_dir: Union[str, Path]) -> List[str]:
    """在指定目录生成 grade_mapping.md 与 delivery_report_template.md。"""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    created = []
    created.append(Path(_write_grade_mapping(out / "grade_mapping.md")))
    created.append(Path(_write_report_template(out / "delivery_report_template.md")))
    return [str(p) for p in created]


# ---------------------------------------------------------------------------
# CLI 入口（仅用于演示与测试）
# ---------------------------------------------------------------------------

def _main() -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="质检信号账本：可分级、可折价、权重涌现的质检证据账本。"
    )
    parser.add_argument("--ledger", default="./data/qc_signals.json",
                        help="账本 JSON 路径")
    parser.add_argument("--init-resources", metavar="DIR",
                        help="在 DIR 中生成 grade_mapping.md 和 delivery_report_template.md")
    parser.add_argument("--report", metavar="TASK_ID",
                        help="输出任务质检报告")
    args = parser.parse_args()

    if args.init_resources:
        files = ensure_resource_files(args.init_resources)
        print("生成资源文件:")
        for f in files:
            print("  -", f)
        return 0

    if args.report:
        ledger = QCSignalLedger(args.ledger)
        result = ledger.evaluate(args.report)
        print(render_delivery_report(result))
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())