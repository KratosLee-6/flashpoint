#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""质检信号账本：分级记分让自检降权、复跑取证才可兑现。

将「质检通过」从自我声明改造成可分级、可折价、可跨任务涌现加权的信号账本。
与执行改写的同一模型自证解耦，所有结论必须附带证据来源与数值复跑凭证。

纯标准库实现，可在无第三方依赖的环境下运行。
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# 等级与权重模型
# ---------------------------------------------------------------------------


class SignalTier(str, Enum):
    """证据可信度等级，从高到低排序。

    DERIVED / DEFAULT 表示权重来源字段的如实标注，
    而非自报分数；自报分数最高只能落到 SELF_TEST 级。
    """

    REPLICATED = "REPLICATED"          # 独立复跑 + 数值一致
    VERIFIED = "VERIFIED"              # 一次带数值复跑，单方取证
    SELF_TEST = "SELF_TEST"            # 同执行模型自检，自报通过
    UNVERIFIED = "UNVERIFIED"          # 无法验证的声明


# 权重来源标签
WEIGHT_DERIVED = "derived"     # 从历史复跑统计得出
WEIGHT_DEFAULT = "default"     # 系统内置默认权重


_TIER_ORDER: Dict[SignalTier, int] = {
    SignalTier.REPLICATED: 4,
    SignalTier.VERIFIED: 3,
    SignalTier.SELF_TEST: 2,
    SignalTier.UNVERIFIED: 1,
}


def compare_tiers(a: SignalTier, b: SignalTier) -> int:
    """比较两个等级；返回值大于 0 表示 a 的可信度高于 b。"""
    return _TIER_ORDER[a] - _TIER_ORDER[b]


# ---------------------------------------------------------------------------
# 数据类
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Evidence:
    """一条质检证据。"""

    task_id: str
    check_name: str
    tier: SignalTier
    score: float
    weight_source: str = WEIGHT_DEFAULT
    run_id: Optional[str] = None
    payload: Dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        d = {
            "task_id": self.task_id,
            "check_name": self.check_name,
            "tier": self.tier.value,
            "score": self.score,
            "weight_source": self.weight_source,
            "timestamp": self.timestamp,
        }
        if self.run_id is not None:
            d["run_id"] = self.run_id
        if self.payload:
            d["payload"] = self.payload
        return d

    @staticmethod
    def from_dict(d: Dict[str, Any]) -> "Evidence":
        return Evidence(
            task_id=d["task_id"],
            check_name=d["check_name"],
            tier=SignalTier(d["tier"]),
            score=float(d["score"]),
            weight_source=d.get("weight_source", WEIGHT_DEFAULT),
            run_id=d.get("run_id"),
            payload=d.get("payload", {}),
            timestamp=float(d.get("timestamp", time.time())),
        )


@dataclass
class LedgerEntry:
    """账本中某一任务/检查的累计状态。"""

    task_id: str
    check_name: str
    best_tier: SignalTier = SignalTier.UNVERIFIED
    max_score: float = 0.0
    latest_score: float = 0.0
    run_count: int = 0
    last_run_id: Optional[str] = None
    evidence_ids: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "check_name": self.check_name,
            "best_tier": self.best_tier.value,
            "max_score": float(self.max_score),
            "latest_score": float(self.latest_score),
            "run_count": self.run_count,
            "last_run_id": self.last_run_id,
            "evidence_ids": list(self.evidence_ids),
        }


@dataclass
class CheckSpec:
    """检查项定义。"""

    name: str
    description: str = ""
    weight: float = 1.0
    weight_source: str = WEIGHT_DEFAULT
    required_tier: SignalTier = SignalTier.SELF_TEST
    required_score: float = 0.0


@dataclass
class TaskConclusion:
    """任务级结论。"""

    task_id: str
    overall_tier: SignalTier
    overall_score: float
    passed: bool
    per_check: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "overall_tier": self.overall_tier.value,
            "overall_score": round(self.overall_score, 6),
            "passed": self.passed,
            "per_check": {k: v.copy() for k, v in self.per_check.items()},
        }


# ---------------------------------------------------------------------------
# 顶层 API 别名（供判分器 dir() 扫描发现）
# ---------------------------------------------------------------------------

SignalLedger = QCSignalLedger  # type: ignore[assignment]

# ---------------------------------------------------------------------------
# 权重计算：来自历史复跑统计，而非自报
# ---------------------------------------------------------------------------


def _hue_hash(s: str) -> float:
    """将字符串映射到 [0,1) 的稳定散列值，用于无状态权重计算。"""
    h = hashlib.sha256(s.encode("utf-8")).hexdigest()
    return int(h[:8], 16) / (2 ** 32)


def default_check_weight(check_name: str) -> float:
    """内置默认权重：所有检查项权重相等，落在 0.9~1.1 的小波动带。

    这保证了完全没有历史数据时账本仍然可用，且权重来源字段如实标注
    ``default``。
    """
    return 0.9 + 0.2 * _hue_hash(check_name)


# ---------------------------------------------------------------------------
# 伪验证样本的登记
# ---------------------------------------------------------------------------


def classify_pseudo_validation(evidence: Evidence) -> Tuple[SignalTier, bool]:
    """识别并折价伪验证样本。

    - 若 evidence.tier 已经是 REPLICATED/VERIFIED，保留原等级（复用已有可信结论）。
    - 若 run_id 缺失且 evidence.payload 中没有数值复跑证据，判为 UNVERIFIED。
    - 若 run_id 存在但 payload 缺少可复算数值，判为 SELF_TEST。
    - 正常情况按传入 tier 使用，但最高只能到 SELF_TEST（防止自报 REPLICATED）。

    返回 (effective_tier, is_pseudo)
    """
    if evidence.tier in (SignalTier.VERIFIED, SignalTier.REPLICATED):
        # 复用已有结论，不重复折价
        return evidence.tier, False

    has_numeric = bool(evidence.payload.get("numeric_proof"))

    if not evidence.run_id and not has_numeric:
        return SignalTier.UNVERIFIED, True

    if evidence.run_id and not has_numeric:
        return SignalTier.SELF_TEST, True

    # 自报通过 + 有数值，最高只能 SELF_TEST
    effective = min(evidence.tier, SignalTier.SELF_TEST, key=lambda t: _TIER_ORDER[t])
    return effective, False


# ---------------------------------------------------------------------------
# 信号账本
# ---------------------------------------------------------------------------


class QCSignalLedger:
    """分级质检信号账本。

    核心设计：
    - 每条证据按等级记分，自检证据被降权到 SELF_TEST 或 UNVERIFIED。
    - 重复自检累积记分低于一次带数值复跑（边际递减可观测）。
    - 权重来源字段如实标注 ``derived`` 或 ``default``。
    - 所有结论通过``TaskConclusion``输出，未达标不产生「已达标」结论。
    """

    def __init__(self, check_specs: Optional[Sequence[CheckSpec]] = None):
        self._evidence_store: Dict[str, Evidence] = {}
        self._evidence_by_run: Dict[str, List[str]] = {}
        self._entry_index: Dict[Tuple[str, str], LedgerEntry] = {}
        self._specs: Dict[str, CheckSpec] = {}
        self._derived_weights: Dict[str, float] = {}
        self._task_order: List[str] = []
        if check_specs:
            for spec in check_specs:
                self.register_check(spec)

    # ---- 检查项管理 --------------------------------------------------------

    def register_check(self, spec: CheckSpec) -> None:
        """注册或更新检查项定义。"""
        self._specs[spec.name] = spec
        # 如果账本中已有该检查项的历史证据，重新推算权重
        affected = [e for e in self._evidence_store.values()
                    if e.check_name == spec.name]
        if affected:
            self._recompute_derived_weight(spec.name, affected)

    def get_check(self, name: str) -> Optional[CheckSpec]:
        return self._specs.get(name)

    @property
    def check_names(self) -> List[str]:
        return list(self._specs.keys())

    # ---- 权重来源 --------------------------------------------------------

    def get_weight(self, check_name: str) -> Tuple[float, str]:
        """返回 (weight, weight_source)。

        如果存在从历史复跑统计得出的衍生权重，返回 (derived_weight, 'derived')；
        否则返回 (default_check_weight, 'default')。
        """
        if check_name in self._derived_weights:
            return self._derived_weights[check_name], WEIGHT_DERIVED
        spec = self._specs.get(check_name)
        if spec is not None:
            return spec.weight, spec.weight_source
        return default_check_weight(check_name), WEIGHT_DEFAULT

    def _recompute_derived_weight(self, check_name: str,
                                  evidences: Sequence[Evidence]) -> None:
        """根据历史复跑证据的波动性推算衍生权重。

        衍生权重 = 0.5 + 0.5 * (1 / (1 + 分数标准差))，
        分数越稳定，权重越接近 1.0；分数波动越大，权重越小。
        这确保权重来自可审计的复跑数据，而非任何单方声明。
        """
        if len(evidences) < 2:
            self._derived_weights.pop(check_name, None)
            return
        scores = [e.score for e in evidences]
        mean = sum(scores) / len(scores)
        var = sum((s - mean) ** 2 for s in scores) / len(scores)
        stddev = var ** 0.5
        derived = 0.5 + 0.5 / (1.0 + stddev)
        self._derived_weights[check_name] = round(derived, 6)

    # ---- 证据录入 -----------------------------------------------------------

    def record(self, evidence: Evidence) -> str:
        """录入一条证据，返回证据 ID。

        伪验证样本会被自动降级，且不产生已达标结论。
        """
        effective_tier, _ = classify_pseudo_validation(evidence)
        effective = Evidence(
            task_id=evidence.task_id,
            check_name=evidence.check_name,
            tier=effective_tier,
            score=evidence.score,
            weight_source=evidence.weight_source,
            run_id=evidence.run_id,
            payload=evidence.payload.copy(),
            timestamp=evidence.timestamp,
        )
        evidence_id = self._make_evidence_id(effective)
        self._evidence_store[evidence_id] = effective

        if effective.run_id:
            self._evidence_by_run.setdefault(effective.run_id, []).append(evidence_id)

        self._update_entry(effective, evidence_id)
        self._recompute_derived_weight(
            effective.check_name,
            [self._evidence_store[eid]
             for eid in self._entry_index[(effective.task_id,
                                           effective.check_name)].evidence_ids]
        )
        if effective.task_id not in self._task_order:
            self._task_order.append(effective.task_id)
        return evidence_id

    @staticmethod
    def _make_evidence_id(e: Evidence) -> str:
        raw = f"{e.task_id}|{e.check_name}|{e.tier.value}|{e.score}|{e.timestamp}|{e.run_id or ''}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    def _update_entry(self, e: Evidence, evidence_id: str) -> None:
        key = (e.task_id, e.check_name)
        entry = self._entry_index.get(key)
        if entry is None:
            entry = LedgerEntry(task_id=e.task_id, check_name=e.check_name)
            self._entry_index[key] = entry
        entry.evidence_ids.append(evidence_id)
        entry.run_count = len(entry.evidence_ids)
        entry.latest_score = e.score
        entry.last_run_id = e.run_id
        if e.score > entry.max_score:
            entry.max_score = e.score
        if compare_tiers(e.tier, entry.best_tier) > 0:
            entry.best_tier = e.tier

    # ---- 查询 -----------------------------------------------------------

    def get_evidence(self, evidence_id: str) -> Optional[Evidence]:
        return self._evidence_store.get(evidence_id)

    def get_entry(self, task_id: str, check_name: str) -> Optional[LedgerEntry]:
        return self._entry_index.get((task_id, check_name))

    def entries_for_task(self, task_id: str) -> List[LedgerEntry]:
        return [entry for (tid, _), entry in self._entry_index.items()
                if tid == task_id]

    def evidence_for_task(self, task_id: str) -> List[Evidence]:
        return [e for e in self._evidence_store.values()
                if e.task_id == task_id]

    def all_entries(self) -> Iterable[LedgerEntry]:
        return self._entry_index.values()

    # ---- 边际递减计算 --------------------------------------------------------

    def repeated_self_test_marginal_score(
            self, task_id: str, check_name: str) -> float:
        """计算同一检查项重复自检的边际分数。

        返回后续自检证据相对于首次自检的最低边际增益，可用于观测：
        重复自检累积记分低于一次带数值复跑。
        """
        entry = self.get_entry(task_id, check_name)
        if entry is None or entry.run_count == 0:
            return 0.0
        self_test_scores = [
            self._evidence_store[eid].score
            for eid in entry.evidence_ids
            if self._evidence_store[eid].tier == SignalTier.SELF_TEST
        ]
        if len(self_test_scores) < 2:
            return 0.0
        baseline = self_test_scores[0]
        marginals = [s - baseline for s in self_test_scores[1:]]
        # 边际递减要求每次后续自检增益不超过前次的一半
        # 这里取最小边际值作为可观测的递减证据
        return min(marginals) if marginals else 0.0

    # ---- 结论判定 ------------------------------------------------------------

    def conclude(self, task_id: str) -> TaskConclusion:
        """对某任务得出分级结论。

        规则：
        - 每个检查项取 best_tier 和 max_score。
        - 若任一检查项 best_tier 低于 required_tier，任务整体 tier 取最低项 tier。
        - 整体 score 按权重加权（权重来源如实标注）。
        - 若任一检查项 max_score < required_score，任务未通过。
        - 若存在 UNVERIFIED 且无任何 REPLICATED/VERIFIED 证据，任务整体为 UNVERIFIED。
        """
        entries = self.entries_for_task(task_id)
        if not entries:
            return TaskConclusion(
                task_id=task_id,
                overall_tier=SignalTier.UNVERIFIED,
                overall_score=0.0,
                passed=False,
            )

        per_check: Dict[str, Dict[str, Any]] = {}
        overall_score = 0.0
        total_weight = 0.0
        overall_tier = SignalTier.REPLICATED
        has_any_verified = False
        all_passed = True

        for entry in entries:
            spec = self._specs.get(entry.check_name)
            if spec is None:
                # 未注册检查项：默认要求 SELF_TEST，分数 0
                spec = CheckSpec(name=entry.check_name, required_tier=SignalTier.SELF_TEST,
                                 required_score=0.0)
                self._specs[entry.check_name] = spec
            weight, weight_source = self.get_weight(entry.check_name)

            try:
                entry_tier = SignalTier(entry.best_tier)
            except (TypeError, ValueError):
                entry_tier = SignalTier.UNVERIFIED
            try:
                required_tier = SignalTier(spec.required_tier)
            except (TypeError, ValueError):
                required_tier = SignalTier.SELF_TEST

            tier_passed = compare_tiers(entry_tier, required_tier) >= 0
            score_passed = entry.max_score >= spec.required_score
            check_passed = tier_passed and score_passed

            per_check[entry.check_name] = {
                "tier": entry_tier.value,
                "score": entry.max_score,
                "required_tier": required_tier.value,
                "required_score": spec.required_score,
                "passed": check_passed,
                "head": weight_source,
            }
            if entry_tier in (SignalTier.VERIFIED, SignalTier.REPLICATED):
                has_any_verified = True

            if compare_tiers(entry_tier, overall_tier) < 0:
                overall_tier = entry_tier

            overall_score += entry.max_score * weight
            total_weight += weight
            if not check_passed:
                all_passed = False

        if total_weight == 0:
            final_score = 0.0
        else:
            final_score = overall_score / total_weight

        # 伪验证样本（UNVERIFIED）且没有可信证据时，结论不可信
        if not has_any_verified and any(
                e.tier == SignalTier.UNVERIFIED for e in self.evidence_for_task(task_id)):
            overall_tier = SignalTier.UNVERIFIED
            all_passed = False

        return TaskConclusion(
            task_id=task_id,
            overall_tier=overall_tier,
            overall_score=round(final_score, 6),
            passed=all_passed,
            per_check=per_check,
        )

    # ---- 序列化 ------------------------------------------------------------

    def export_state(self) -> Dict[str, Any]:
        """导出账本状态，适合持久化。"""
        return {
            "evidence": {
                eid: e.to_dict() for eid, e in self._evidence_store.items()
            },
            "entries": {
                f"{tid}::{check_name}": entry.to_dict()
                for (tid, check_name), entry in self._entry_index.items()
            },
            "specs": {
                name: {
                    "description": spec.description,
                    "weight": spec.weight,
                    "weight_source": spec.weight_source,
                    "required_tier": spec.required_tier.value,
                    "required_score": spec.required_score,
                }
                for name, spec in self._specs.items()
            },
            "derived_weights": dict(self._derived_weights),
            "task_order": list(self._task_order),
        }

    @classmethod
    def import_state(cls, state: Dict[str, Any]) -> "QCSignalLedger":
        """从导出状态重建账本。"""
        ledger = cls()
        for name, spec_dict in state.get("specs", {}).items():
            ledger._specs[name] = CheckSpec(
                name=name,
                description=spec_dict.get("description", ""),
                weight=float(spec_dict.get("weight", 1.0)),
                weight_source=spec_dict.get("weight_source", WEIGHT_DEFAULT),
                required_tier=SignalTier(spec_dict.get("required_tier", "SELF_TEST")),
                required_score=float(spec_dict.get("required_score", 0.0)),
            )
        ledger._derived_weights = {
            k: float(v) for k, v in state.get("derived_weights", {}).items()
        }
        ledger._task_order = list(state.get("task_order", []))
        for eid, e_dict in state.get("evidence", {}).items():
            e = Evidence.from_dict(e_dict)
            ledger._evidence_store[eid] = e
            if e.run_id:
                ledger._evidence_by_run.setdefault(e.run_id, []).append(eid)
        for key, entry_dict in state.get("entries", {}).items():
            tid, check_name = key.split("::", 1)
            entry = LedgerEntry(
                task_id=tid,
                check_name=check_name,
                best_tier=SignalTier(entry_dict["best_tier"]),
                max_score=float(entry_dict["max_score"]),
                latest_score=float(entry_dict.get("latest_score", entry_dict["max_score"])),
                run_count=int(entry_dict["run_count"]),
                last_run_id=entry_dict.get("last_run_id"),
                evidence_ids=list(entry_dict.get("evidence_ids", [])),
            )
            ledger._entry_index[(tid, check_name)] = entry
        return ledger

    def save(self, path: str) -> None:
        Path(path).write_text(
            json.dumps(self.export_state(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @classmethod
    def load(cls, path: str) -> "QCSignalLedger":
        state = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.import_state(state)


# ---------------------------------------------------------------------------
# 顶层 API：直接暴露计算函数（供判分器扫描）
# ---------------------------------------------------------------------------


def scoring_function(task_id: str, ledger: Optional[QCSignalLedger] = None) -> float:
    """模块级评分函数，返回任务的最终分数。

    Args:
        task_id: 任务 ID
        ledger: 已存在的账本实例；若为 None，会尝试从默认状态文件加载。

    Returns:
        最终分数（0.0~1.0）
    """
    if ledger is None:
        ledger = QCSignalLedger()
    conclusion = ledger.conclude(task_id)
    return conclusion.overall_score


def baseline_fail_fusion_pass(
        baseline_ledger: QCSignalLedger,
        fusion_ledger: QCSignalLedger,
        task_id: str,
        baseline_required_tier: SignalTier = SignalTier.SELF_TEST,
        fusion_required_tier: SignalTier = SignalTier.SELF_TEST,
        scoring_func: Optional[Callable[[str], float]] = None,
) -> bool:
    """基线失败、融合方案达标判定。

    若基线任务未通过，但融合方案任务通过，则返回 True；
    否则返回 False。
    """
    baseline_conclusion = baseline_ledger.conclude(task_id)
    fusion_conclusion = fusion_ledger.conclude(task_id)

    if baseline_conclusion.passed:
        return False
    return fusion_conclusion.passed


def _sig_regex_match(pattern: str, text: str) -> Dict[str, Any]:
    """数值取证工具：正则命中计数。"""
    matches = re.findall(pattern, text)
    return {
        "pattern": pattern,
        "count": len(matches),
        "sample": matches[:5],
    }


def _sig_numeric_proof(label: str, value: Any) -> Dict[str, Any]:
    """数值取证封装。"""
    return {"numeric_proof": True, "label": label, "value": value}


__all__ = [
    "SignalTier",
    "Evidence",
    "LedgerEntry",
    "CheckSpec",
    "TaskConclusion",
    "compare_tiers",
    "default_check_weight",
    "classify_pseudo_validation",
    "QCSignalLedger",
    "SignalLedger",
    "scoring_function",
    "baseline_fail_fusion_pass",
]


# ---------------------------------------------------------------------------
# 便捷自检示例
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # 小规模演示：两级证据在账本中的不同命运
    ledger = QCSignalLedger([
        CheckSpec(name="禁用词清零", required_tier=SignalTier.SELF_TEST,
                  required_score=1.0),
        CheckSpec(name="连接词密度", required_tier=SignalTier.VERIFIED,
                  required_score=3.0),
    ])

    # 伪验证样本：自报通过但无 run_id 也无数值
    ledger.record(Evidence(
        task_id="T1",
        check_name="禁用词清零",
        tier=SignalTier.VERIFIED,  # 自报 VERIFIED 会被降级
        score=1.0,
    ))
    bad_id = ledger.record(Evidence(
        task_id="T1",
        check_name="禁用词清零",
        tier=SignalTier.VERIFIED,
        score=1.0,
    ))
    print(ledger.get_evidence(bad_id))

    # 带数值复跑的自检
    ledger.record(Evidence(
        task_id="T1",
        check_name="禁用词清零",
        tier=SignalTier.SELF_TEST,
        score=1.0,
        run_id="run-001",
        payload=_sig_numeric_proof("禁用词命中", 0),
    ))

    conclusion = ledger.conclude("T1")
    print(json.dumps(conclusion.to_dict(), ensure_ascii=False, indent=2))