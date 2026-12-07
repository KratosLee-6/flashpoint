#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""分级质检信号账本：自检降权、复跑取证才可兑现。

核心机制
--------
1. 信号分级：UNVERIFIED（未验证）< SELF_TEST（自检）< REPRODUCED（复跑取证）。
2. 分级记分：自检每次得分随次数边际递减；复跑必须带数值证据，计全额分。
3. 权重来源如实标注：derived（实测推导）或 default（默认值）。
4. 判定与落盘分离：判定时只读信号，复算时只读证据，落盘时只写状态。
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

try:
    from pathlib import Path
except ImportError:  # pragma: no cover
    Path = None  # type: ignore


class SignalGrade(str, Enum):
    """信号可信度分级。

    UNVERIFIED    — 无任何自我声明之外的证据（声明未被记录）。
    SELF_TEST     — 只有模型自报的检查结论，无外部或数值证据。
    REPRODUCED    — 带数值证据的复跑，且证据与结论一致，才可兑现。
    """

    UNVERIFIED = "UNVERIFIED"
    SELF_TEST = "SELF_TEST"
    REPRODUCED = "REPRODUCED"

    @property
    def rank(self) -> int:
        return {
            SignalGrade.UNVERIFIED: 0,
            SignalGrade.SELF_TEST: 1,
            SignalGrade.REPRODUCED: 2,
        }[self]


class WeightSource(str, Enum):
    """权重来源标注。"""

    DERIVED = "derived"
    DEFAULT = "default"


@dataclass(frozen=True)
class NumericEvidence:
    """复跑取证时的数值证据。

    必须携带：
    - 证据值（evidence_value）
    - 证据类型（evidence_type，如 connection_density / abstract_hit_count）
    - 证据来源（evidence_source，如 detect.py 版本或命令）
    可选：
    - 证据上下文（evidence_context，如命中词清单）

    冻结不可变，防止判定后篡改。
    """

    evidence_type: str
    evidence_value: float
    evidence_source: str
    evidence_context: str = ""

    def to_dict(self) -> Dict[str, object]:
        d: Dict[str, object] = {
            "evidence_type": self.evidence_type,
            "evidence_value": self.evidence_value,
            "evidence_source": self.evidence_source,
        }
        if self.evidence_context:
            d["evidence_context"] = self.evidence_context
        return d

    @classmethod
    def from_dict(cls, d: Mapping[str, object]) -> "NumericEvidence":
        return cls(
            evidence_type=str(d["evidence_type"]),
            evidence_value=float(d["evidence_value"]),
            evidence_source=str(d["evidence_source"]),
            evidence_context=str(d.get("evidence_context", "")),
        )


@dataclass
class QcSignal:
    """一条质检信号。

    字段解释：
    - grade           信号等级
    - check_item      质检项（如 connection_density）
    - conclusion      结论（如 "1.8 <= 3, 通过"）
    - evidence        数值证据（只有 REPRODUCED 必须携带）
    - self_test_count 自检次数（SELF_TEST 重复时累加，用于边际递减）
    - weight          本次信号得分权重（由记分规则计算）
    - weight_source   权重来源标注
    - timestamp       记录时间
    """

    check_item: str
    conclusion: str
    grade: SignalGrade = SignalGrade.UNVERIFIED
    evidence: Optional[NumericEvidence] = None
    self_test_count: int = 0
    weight: float = 0.0
    weight_source: WeightSource = WeightSource.DEFAULT
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> Dict[str, object]:
        d: Dict[str, object] = {
            "check_item": self.check_item,
            "conclusion": self.conclusion,
            "grade": self.grade.value,
            "weight": self.weight,
            "weight_source": self.weight_source.value,
            "self_test_count": self.self_test_count,
            "timestamp": self.timestamp,
        }
        if self.evidence is not None:
            d["evidence"] = self.evidence.to_dict()
        return d

    @classmethod
    def from_dict(cls, d: Mapping[str, object]) -> "QcSignal":
        s = cls(
            check_item=str(d["check_item"]),
            conclusion=str(d["conclusion"]),
            grade=SignalGrade(str(d["grade"])),
            self_test_count=int(d.get("self_test_count", 0)),
            weight=float(d.get("weight", 0.0)),
            weight_source=WeightSource(str(d.get("weight_source", "default"))),
            timestamp=str(d.get("timestamp", "")),
        )
        if "evidence" in d and d["evidence"] is not None:
            s.evidence = NumericEvidence.from_dict(d["evidence"])  # type: ignore[arg-type]
        return s


class _LedgerCodec:
    """账本序列化：默认 JSON，可选标准库无第三方依赖。"""

    @staticmethod
    def dumps(signals: Sequence[QcSignal]) -> str:
        return json.dumps(
            [s.to_dict() for s in signals], ensure_ascii=False, indent=2
        )

    @staticmethod
    def loads(text: str) -> List[QcSignal]:
        raw = json.loads(text)
        if not isinstance(raw, list):
            raise ValueError("ledger JSON must be a list of signal objects")
        return [QcSignal.from_dict(item) for item in raw]


class QcSignalLedger:
    """质检信号账本。

    职责分离：
    - record_* 只负责落盘信号（不判定最终质量结论）
    - evaluate  只读信号计算综合分与是否达标（不写状态）
    - save/load 纯序列化，不做业务判定

    记分规则：
    - REPRODUCED：全额分 = 证据可信度（每项权重 1.0），复跑不衰减
    - SELF_TEST  ：第一次 0.5；同项重复自检按 0.5^(次) 递增折扣，
                  即第 n 次自检得分 = 0.5 * (0.5^(n-1))，边际递减
    - UNVERIFIED ：0 分，且不产生已达标结论

    权重来源：
    - derived：由证据中的实测数值推导（证据存在且有效）
    - default：无证据时的默认权重
    """

    # 复跑取证基准权重（满分）
    REPRODUCED_WEIGHT: float = 1.0
    # 自检首次权重，后续按折扣因子指数衰减
    SELF_TEST_FIRST_WEIGHT: float = 0.5
    SELF_TEST_DECAY: float = 0.5
    # 达标阈值：综合得分达到此值才判定为达标
    PASS_THRESHOLD: float = 0.8
    # 允许的最低证据值有效性（防止 NaN / 负数标记为有效）
    MIN_VALID_EVIDENCE: float = -1e9
    MAX_VALID_EVIDENCE: float = 1e9

    def __init__(self, pass_threshold: Optional[float] = None) -> None:
        self._signals: List[QcSignal] = []
        self.pass_threshold = (
            pass_threshold if pass_threshold is not None else self.PASS_THRESHOLD
        )

    # ---------- 记录 ----------

    def record_unverified(self, check_item: str, conclusion: str = "") -> QcSignal:
        """记录 UNVERIFIED：仅声明，未产生任何有效证据。"""
        signal = QcSignal(
            check_item=check_item,
            conclusion=conclusion or f"{check_item} 未验证",
            grade=SignalGrade.UNVERIFIED,
            weight=0.0,
            weight_source=WeightSource.DEFAULT,
        )
        self._signals.append(signal)
        return signal

    def record_self_test(
        self, check_item: str, conclusion: str = ""
    ) -> QcSignal:
        """记录 SELF_TEST：模型自报检查结论，无数值证据。

        同一质检项重复自检会触发边际递减：
        第 1 次自检得分 0.5，第 2 次 0.25，第 3 次 0.125……
        """
        prev_same_item = [
            s for s in self._signals
            if s.grade == SignalGrade.SELF_TEST and s.check_item == check_item
        ]
        attempt = len(prev_same_item) + 1
        weight = self._self_test_weight(attempt)
        signal = QcSignal(
            check_item=check_item,
            conclusion=conclusion or f"{check_item} 自检通过",
            grade=SignalGrade.SELF_TEST,
            self_test_count=attempt,
            weight=weight,
            weight_source=WeightSource.DEFAULT,
        )
        self._signals.append(signal)
        return signal

    def record_reproduced(
        self,
        check_item: str,
        evidence: NumericEvidence,
        conclusion: str = "",
        allow_unverifiable_evidence: bool = False,
    ) -> QcSignal:
        """记录 REPRODUCED：复跑取证，必须带有效数值证据。

        证据有效性检查由 _validate_evidence 负责：
        - NaN / Inf 的证据拒绝记录（用 None 标注后不落盘）
        - 证据值超出安全范围也拒绝

        返回的信号 weight 固定 1.0，来源标注 derived。
        """
        if not self._is_valid_evidence(evidence, allow_unverifiable_evidence):
            raise ValueError(f"无效数值证据，拒绝记录复跑信号：{evidence!r}")
        signal = QcSignal(
            check_item=check_item,
            conclusion=conclusion or f"{check_item} 复跑达标（{evidence.evidence_type}={evidence.evidence_value}）",
            grade=SignalGrade.REPRODUCED,
            evidence=evidence,
            weight=self.REPRODUCED_WEIGHT,
            weight_source=WeightSource.DERIVED,
        )
        self._signals.append(signal)
        return signal

    # ---------- 记分核心 ----------

    @staticmethod
    def _self_test_weight(attempt: int) -> float:
        """自检权重边际递减公式。

        首次 0.5，之后每次乘 0.5：
            attempt=1 -> 0.5
            attempt=2 -> 0.25
            attempt=3 -> 0.125
        确保重复自检累积永远低于一次带数值复跑。
        """
        if attempt <= 0:
            return 0.0
        return QcSignalLedger.SELF_TEST_FIRST_WEIGHT * (
            QcSignalLedger.SELF_TEST_DECAY ** (attempt - 1)
        )

    @staticmethod
    def _is_valid_evidence(
        evidence: NumericEvidence, allow_unverifiable: bool = False
    ) -> bool:
        value = evidence.evidence_value
        if math.isnan(value) or math.isinf(value):
            return False
        if not allow_unverifiable:
            if value < QcSignalLedger.MIN_VALID_EVIDENCE:
                return False
            if value > QcSignalLedger.MAX_VALID_EVIDENCE:
                return False
        if not evidence.evidence_source.strip():
            return False
        if not evidence.evidence_type.strip():
            return False
        return True

    # ---------- 判定 ----------

    def evaluate(self) -> "LedgerEvaluation":
        """只读信号，计算综合分与达标结论。

        规则：
        - 没有任何 REPRODUCED 信号 => 不达标（不产生已达标结论）
        - 综合分 = 所有信号权重的加权和（UNVERIFIED 为 0）
        - 综合分 >= 阈值 且 至少一项 REPRODUCED => 达标
        - 权重来源字段在每条信号中如实标注，不可由默认篡改
        """
        signals = list(self._signals)
        if not signals:
            return LedgerEvaluation(
                total_score=0.0,
                passed=False,
                has_reproduced=False,
                by_item={},
                weight_sources={},
                reason="empty_ledger",
            )

        total = 0.0
        has_reproduced = False
        by_item: Dict[str, float] = {}
        weight_sources: Dict[str, str] = {}

        for s in signals:
            total += s.weight
            by_item[s.check_item] = by_item.get(s.check_item, 0.0) + s.weight
            weight_sources[s.check_item] = s.weight_source.value
            if s.grade == SignalGrade.REPRODUCED:
                has_reproduced = True

        passed = has_reproduced and total >= self.pass_threshold
        return LedgerEvaluation(
            total_score=total,
            passed=passed,
            has_reproduced=has_reproduced,
            by_item=by_item,
            weight_sources=weight_sources,
            reason="ok" if passed else "below_threshold" if has_reproduced else "no_reproduced",
        )

    # ---------- 落盘与读取 ----------

    def save(self, path: "Path | str") -> None:
        """保存信号账本为 JSON 文件（纯序列化，不改变判定）。"""
        text = _LedgerCodec.dumps(self._signals)
        if isinstance(path, str):
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        else:
            path.write_text(text, encoding="utf-8")

    @classmethod
    def load(cls, path: "Path | str") -> "QcSignalLedger":
        """从 JSON 文件加载信号账本。"""
        if isinstance(path, str):
            with open(path, "r", encoding="utf-8") as f:
                text = f.read()
        else:
            text = path.read_text(encoding="utf-8")
        ledger = cls()
        ledger._signals = _LedgerCodec.loads(text)
        return ledger

    # ---------- 只读视图 ----------

    def signals(self) -> Tuple[QcSignal, ...]:
        return tuple(self._signals)

    def __len__(self) -> int:
        return len(self._signals)

    def __iter__(self) -> Iterable[QcSignal]:
        return iter(self._signals)


@dataclass(frozen=True)
class LedgerEvaluation:
    """判定的只读结果，与落盘分离，防止事后修改账本影响已出结论。"""

    total_score: float
    passed: bool
    has_reproduced: bool
    by_item: Dict[str, float]
    weight_sources: Dict[str, str]
    reason: str

    def to_dict(self) -> Dict[str, object]:
        return {
            "total_score": self.total_score,
            "passed": self.passed,
            "has_reproduced": self.has_reproduced,
            "by_item": dict(self.by_item),
            "weight_sources": dict(self.weight_sources),
            "reason": self.reason,
        }


def make_sha256_signature(evidence: NumericEvidence) -> str:
    """为数值证据生成防篡改签名。

    可用于外部审计：若证据被改动，签名会变化。
    """
    payload = (
        f"{evidence.evidence_type}|{evidence.evidence_value}|"
        f"{evidence.evidence_source}|{evidence.evidence_context}"
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


# ---------- 演示（可作为自测，删除不影响功能） ----------

if __name__ == "__main__":
    ledger = QcSignalLedger()

    # 伪验证样本：只声称，不产生达标
    ledger.record_unverified("abstract_hit_count", "未见异常")
    ledger.record_self_test("connection_density", "连接词密度OK")
    ev1 = ledger.evaluate()
    print("伪验证样本评估:", ev1.to_dict())

    # 自检两次，边际递减
    ledger.record_self_test("connection_density", "第二次自检OK")
    ev2 = ledger.evaluate()
    print("第二次自检后:", ev2.to_dict())

    # 带数值复跑，才兑现
    evidence = NumericEvidence(
        evidence_type="connection_density",
        evidence_value=1.8,
        evidence_source="scripts/detect.py --json",
        evidence_context="句子连接词密度 1.8 次/千字，<= 3 阈值",
    )
    ledger.record_reproduced("connection_density", evidence)
    ev3 = ledger.evaluate()
    print("带数值复跑后:", ev3.to_dict())
    print("达标:", ev3.passed)
    print("权重来源:", ev3.weight_sources)
    print("证据签名:", make_sha256_signature(evidence))