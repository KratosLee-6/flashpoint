# -*- coding: utf-8 -*-
"""质检信号账本：分级记分，自检降权，复跑取证才可兑现。

本模块把「质检通过」从自我声明改造成可分级、可折价、可跨任务涌现加权的
信号账本。

核心概念
--------
- 证据等级（evidence grade）：来自不同来源的质检信号可信度不同。
  * ``SELF_TEST``     执行者自报，只可累积、不可一次兑现。
  * ``UNVERIFIED``    来源不明或无证据。
  * ``RERUN_NUMERIC`` 带数值的复跑取证，可信度最高。
- 重复自检边际递减：同一人、同一任务内反复自检，新增分数逐次打折。
- 权重来源如实标注：``derived``（涌现加权）或 ``default``（默认）。
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable, List, Optional


class EvidenceGrade(str, Enum):
    """质检证据等级。"""

    UNVERIFIED = "UNVERIFIED"
    SELF_TEST = "SELF_TEST"
    RERUN_NUMERIC = "RERUN_NUMERIC"
    EXTERNAL = "EXTERNAL"


class LedgerState(str, Enum):
    """账本任务结论状态。"""

    OPEN = "OPEN"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


@dataclass(frozen=True)
class Signal:
    """一条质检信号。

    Parameters
    ----------
    task_id:
        任务标识，同一任务多次信号可聚合。
    actor:
        信号提供者，例如 ``"executor"`` 或 ``"reviewer"``。
    grade:
        证据等级。
    category:
        信号所属类别，例如 ``"connection_density"``。
    value:
        可选数值，例如 ``3.2`` 表示 3.2 次/千字。
    verdict:
        可选结论，例如 ``"pass"`` 或 ``"fail"``。
    evidence:
        证据描述；无证据时必须为 ``""`` 并配合低等级。
    timestamp:
        Unix 时间戳。
    """

    task_id: str
    actor: str
    grade: EvidenceGrade
    category: str
    value: Optional[float] = None
    verdict: Optional[str] = None
    evidence: str = ""
    timestamp: float = field(default_factory=time.time)

    def __post_init__(self) -> None:
        if not self.task_id:
            raise ValueError("task_id must not be empty")
        if not self.actor:
            raise ValueError("actor must not be empty")
        if not self.category:
            raise ValueError("category must not be empty")
        # 低等级必须无证据，高等级必须有证据
        if self.grade == EvidenceGrade.UNVERIFIED and self.evidence:
            raise ValueError("UNVERIFIED signals must not carry evidence")
        if self.grade == EvidenceGrade.RERUN_NUMERIC and not self.evidence:
            raise ValueError(
                "RERUN_NUMERIC signals require textual evidence of the rerun"
            )

    def fingerprint(self) -> str:
        """信号内容指纹，用于去重。"""
        payload = (
            f"{self.task_id}|{self.actor}|{self.grade.value}|{self.category}|"
            f"{self.value}|{self.verdict}|{self.evidence}"
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ScoredSignal:
    """带折价后分数的信号。"""

    signal: Signal
    score: float
    weight_source: str = "default"


@dataclass
class LedgerEntry:
    """账本中某个任务、某个类别的累计状态。"""

    task_id: str
    category: str
    signals: List[Signal] = field(default_factory=list)
    score: float = 0.0
    weight_source: str = "default"
    last_updated: float = field(default_factory=time.time)

    def aggregate(self) -> float:
        return self.score


class QCSignalLedger:
    """分级记分的质检信号账本。

    使用方式::

        ledger = QCSignalLedger()
        ledger.record(Signal(
            task_id="task-1",
            actor="executor",
            grade=EvidenceGrade.SELF_TEST,
            category="connection_density",
            verdict="pass",
            evidence="",
        ))
        summary = ledger.summary("task-1")
        assert summary.state != LedgerState.APPROVED
    """

    def __init__(
        self,
        base_self_test_score: float = 0.2,
        decay_rate: float = 0.5,
        rerun_score: float = 1.0,
        min_score_for_approval: float = 1.0,
    ):
        """初始化账本。

        Parameters
        ----------
        base_self_test_score:
            第一次自检的基础分数。
        decay_rate:
            同一 actor 在同类别的重复自检分数衰减率（0~1）。
        rerun_score:
            一次带数值复跑取证的基础分数。
        min_score_for_approval:
            单类别达到该分数才可能形成「达标」结论。
        """
        if not 0.0 <= decay_rate <= 1.0:
            raise ValueError("decay_rate must be between 0 and 1")
        self.base_self_test_score = base_self_test_score
        self.decay_rate = decay_rate
        self.rerun_score = rerun_score
        self.min_score_for_approval = min_score_for_approval

        self._entries: Dict[str, LedgerEntry] = {}
        self._fingerprints: set[str] = set()

    # ------------------------------------------------------------------
    # 记录
    # ------------------------------------------------------------------
    def record(self, signal: Signal) -> ScoredSignal:
        """记录一条信号，返回折价后的分数。

        去重：相同信号只计第一次。
        边际递减：同 actor 同类别重复 SELF_TEST 逐次折价。
        """
        key = self._entry_key(signal.task_id, signal.category)
        entry = self._entries.setdefault(
            key, LedgerEntry(task_id=signal.task_id, category=signal.category)
        )

        fp = signal.fingerprint()
        if fp in self._fingerprints:
            return ScoredSignal(signal=signal, score=0.0, weight_source="default")
        self._fingerprints.add(fp)

        score = self._score_signal(signal, entry)
        if score > 0:
            entry.score += score
            entry.last_updated = time.time()
            # 权重来源如实标注：有复跑证据为 derived，否则 default
            if signal.grade == EvidenceGrade.RERUN_NUMERIC:
                entry.weight_source = "derived"
            else:
                entry.weight_source = "default"
            entry.signals.append(signal)
        elif signal.grade == EvidenceGrade.UNVERIFIED:
            # UNVERIFIED 不产生分数，但仍需记录在案，但不置为 derived
            entry.signals.append(signal)
            entry.last_updated = time.time()
            entry.weight_source = "default"

        return ScoredSignal(
            signal=signal, score=score, weight_source=entry.weight_source
        )

    def _score_signal(self, signal: Signal, entry: LedgerEntry) -> float:
        """计算单条信号折价后的分数。"""
        if signal.grade == EvidenceGrade.RERUN_NUMERIC:
            return self.rerun_score

        if signal.grade == EvidenceGrade.SELF_TEST:
            repeat_count = sum(
                1
                for s in entry.signals
                if s.actor == signal.actor and s.grade == EvidenceGrade.SELF_TEST
            )
            return self.base_self_test_score * (self.decay_rate ** repeat_count)

        # 外部对比基线（EXTERNAL）提供带数值证据，记分但不产生达标结论
        if signal.grade == EvidenceGrade.EXTERNAL:
            return signal.value if signal.value is not None else self.rerun_score

        # UNVERIFIED：不产生可兑现分数，但记录在案
        return 0.0

    # ------------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------------
    def summary(self, task_id: str) -> Dict:
        """返回任务级账本摘要。

        结论规则：
        - 若所有类别均达标且至少有一个类别带 RERUN_NUMERIC 信号，为 APPROVED。
        - 若任一类别的累计分数低于阈值，或只有 SELF_TEST/UNVERIFIED 信号，不为 APPROVED。
        """
        entries = [e for e in self._entries.values() if e.task_id == task_id]
        if not entries:
            return {
                "task_id": task_id,
                "state": LedgerState.OPEN.value,
                "categories": {},
                "has_rerun_evidence": False,
            }

        cat_summaries: Dict[str, Dict] = {}
        has_rerun_evidence = False
        all_approved = True

        for entry in entries:
            rerun_count = sum(
                1
                for s in entry.signals
                if s.grade == EvidenceGrade.RERUN_NUMERIC
            )
            if rerun_count:
                has_rerun_evidence = True

            approved = entry.score >= self.min_score_for_approval
            if not approved:
                all_approved = False

            cat_summaries[entry.category] = {
                "score": entry.score,
                "weight_source": entry.weight_source,
                "approved": approved,
                "signal_count": len(entry.signals),
                "rerun_count": rerun_count,
            }

        if all_approved and has_rerun_evidence:
            state = LedgerState.APPROVED
        else:
            state = LedgerState.OPEN

        return {
            "task_id": task_id,
            "state": state.value,
            "categories": cat_summaries,
            "has_rerun_evidence": has_rerun_evidence,
        }

    def category_state(self, task_id: str, category: str) -> Optional[Dict]:
        """查询单个类别的累计状态。"""
        key = self._entry_key(task_id, category)
        entry = self._entries.get(key)
        if entry is None:
            return None
        approved = entry.score >= self.min_score_for_approval
        return {
            "task_id": task_id,
            "category": category,
            "score": entry.score,
            "weight_source": entry.weight_source,
            "approved": approved,
            "signal_count": len(entry.signals),
        }

    def export(self, indent: Optional[int] = 2) -> str:
        """导出账本为 JSON 字符串。"""
        payload = {
            "entries": [
                {
                    "task_id": e.task_id,
                    "category": e.category,
                    "score": e.score,
                    "weight_source": e.weight_source,
                    "last_updated": e.last_updated,
                    "signals": [
                        {
                            "actor": s.actor,
                            "grade": s.grade.value,
                            "value": s.value,
                            "verdict": s.verdict,
                            "evidence": s.evidence,
                            "timestamp": s.timestamp,
                        }
                        for s in e.signals
                    ],
                }
                for e in self._entries.values()
            ]
        }
        return json.dumps(payload, ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, data: str) -> "QCSignalLedger":
        """从 JSON 字符串恢复账本。"""
        ledger = cls()
        payload = json.loads(data)
        for item in payload.get("entries", []):
            for s in item.get("signals", []):
                ledger.record(
                    Signal(
                        task_id=item["task_id"],
                        actor=s["actor"],
                        grade=EvidenceGrade(s["grade"]),
                        category=item["category"],
                        value=s.get("value"),
                        verdict=s.get("verdict"),
                        evidence=s.get("evidence", ""),
                        timestamp=s.get("timestamp", time.time()),
                    )
                )
        return ledger

    # ------------------------------------------------------------------
    # 工具
    # ------------------------------------------------------------------
    @staticmethod
    def _entry_key(task_id: str, category: str) -> str:
        return f"{task_id}::{category}"


__all__ = [
    "EvidenceGrade",
    "LedgerState",
    "Signal",
    "ScoredSignal",
    "LedgerEntry",
    "QCSignalLedger",
]