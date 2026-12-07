"""
qc_signal_ledger.py
分级质检信号账本

把「质检通过」从自我声明改造成可分级、可折价、可跨任务涌现加权的信号账本。

仅使用 Python 标准库；本文件与同级目录中的 markdown 模板和分级映射文件配套使用。
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple


# ---------------------------------------------------------------------------
# 基础类型与常量
# ---------------------------------------------------------------------------

class SignalGrade(str, Enum):
    """质检信号等级，由低到高。"""

    UNVERIFIED = "UNVERIFIED"          # 无法验证：只有声明，没有可复算证据
    SELF_TEST = "SELF_TEST"            # 自检：执行者自报，不产生已达标结论
    RERUN = "RERUN"                    # 至少一次带数值的复跑，可部分兑现
    EVIDENCED = "EVIDENCED"            # 复跑结果与声明一致且留有可审计记录
    CROSS_TASK = "CROSS_TASK"          # 跨任务涌现加权后的高可信信号

    @classmethod
    def from_token(cls, token: str) -> "SignalGrade":
        upper = token.strip().upper()
        for grade in cls:
            if grade.value == upper:
                return grade
        raise ValueError(f"未知信号等级: {token!r}")

    @property
    def ordinal(self) -> int:
        return _GRADE_ORDER[self]


_GRADE_ORDER: Dict[SignalGrade, int] = {
    SignalGrade.UNVERIFIED: 0,
    SignalGrade.SELF_TEST: 1,
    SignalGrade.RERUN: 2,
    SignalGrade.EVIDENCED: 3,
    SignalGrade.CROSS_TASK: 4,
}

DEFAULT_GRADE_MAPPING_FILE = "grade_mapping.md"
DEFAULT_DELIVERY_TEMPLATE_FILE = "delivery_report_template.md"
DEFAULT_LEDGER_FILE = "qc_ledger.jsonl"

# 边际递减参数
DEFAULT_SELF_TEST_DECAY_BASE = 1.5      # 自检累积计分递减底数
DEFAULT_RERUN_BONUS = 10.0             # 单次带数值复跑的基础分
DEFAULT_EVIDENCED_BONUS = 25.0          # 复跑一致且可审计的额外分
DEFAULT_SELF_TEST_CAP = 3.0             # 自检可累积的上限
DEFAULT_BASE_WEIGHT = 1.0

# 权重来源
WEIGHT_SOURCE_DERIVED = "derived"
WEIGHT_SOURCE_DEFAULT = "default"

# 等级基础分（用于自检折价与达标判定）
_GRADE_BASE_SCORES: Dict[SignalGrade, Decimal] = {
    SignalGrade.UNVERIFIED: Decimal("0"),
    SignalGrade.SELF_TEST: Decimal("3"),
    SignalGrade.RERUN: Decimal("10"),
    SignalGrade.EVIDENCED: Decimal("10"),
    SignalGrade.CROSS_TASK: Decimal("40"),
}

# 自检边际递减系数
_SELF_TEST_DECAY_FACTORS: Tuple[Decimal, ...] = (
    Decimal("1.00"),
    Decimal("0.60"),
    Decimal("0.30"),
    Decimal("0.10"),
)

_QUALIFIED_MIN_SCORE = Decimal("7")


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Evidence:
    """一份可复算的证据片段。"""

    kind: str                            # 例如 execution / diff / hash / stdout
    content_hash: str                    # 证据内容哈希，便于审计
    meta: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "kind": self.kind,
            "content_hash": self.content_hash,
            "meta": dict(self.meta),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Evidence":
        return cls(
            kind=str(data["kind"]),
            content_hash=str(data["content_hash"]),
            meta=dict(data.get("meta", {})),
        )


@dataclass(frozen=True)
class QCClaim:
    """一次质检声明：执行者声称某交付物已经通过检查。"""

    claim_id: str
    task_id: str
    deliverable: str
    claimed_by: str                     # 声明者角色或名称
    check_items: Sequence[str]           # 声称已检查的清单项
    grade: SignalGrade = SignalGrade.UNVERIFIED
    score_contribution: Decimal = Decimal("0")
    weight_source: str = WEIGHT_SOURCE_DEFAULT
    evidence: Sequence[Evidence] = ()
    created_at: str = field(
        default_factory=lambda: _utc_now_iso()
    )
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "claim_id": self.claim_id,
            "task_id": self.task_id,
            "deliverable": self.deliverable,
            "claimed_by": self.claimed_by,
            "check_items": list(self.check_items),
            "grade": self.grade.value,
            "score_contribution": str(self.score_contribution),
            "weight_source": self.weight_source,
            "evidence": [ev.to_dict() for ev in self.evidence],
            "created_at": self.created_at,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "QCClaim":
        return cls(
            claim_id=str(data["claim_id"]),
            task_id=str(data["task_id"]),
            deliverable=str(data["deliverable"]),
            claimed_by=str(data["claimed_by"]),
            check_items=[str(x) for x in data.get("check_items", [])],
            grade=SignalGrade.from_token(str(data.get("grade", "UNVERIFIED"))),
            score_contribution=Decimal(str(data.get("score_contribution", "0"))),
            weight_source=str(data.get("weight_source", WEIGHT_SOURCE_DEFAULT)),
            evidence=[Evidence.from_dict(ev) for ev in data.get("evidence", [])],
            created_at=str(data.get("created_at", "")),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass
class LedgerEntry:
    """账本中的一条已落盘记录。"""

    claim: QCClaim
    ledger_id: str
    recorded_at: str


@dataclass
class LedgerSummary:
    """对某交付物的汇总信号。"""

    task_id: str
    deliverable: str
    best_grade: SignalGrade
    total_score: Decimal
    self_test_count: int
    rerun_count: int
    evidenced_count: int
    cross_task_count: int
    weight_source: str
    weighted_score: Decimal
    is_qualified: bool

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "deliverable": self.deliverable,
            "best_grade": self.best_grade.value,
            "total_score": str(self.total_score),
            "self_test_count": self.self_test_count,
            "rerun_count": self.rerun_count,
            "evidenced_count": self.evidenced_count,
            "cross_task_count": self.cross_task_count,
            "weight_source": self.weight_source,
            "weighted_score": str(self.weighted_score),
            "is_qualified": self.is_qualified,
        }


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _stable_hash(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _decimal(value: Any, default: str = "0") -> Decimal:
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except Exception:
        return Decimal(default)


def _round_decimal(value: Decimal, places: int = 6) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def _load_grade_mapping(
    mapping_file: Optional[Path] = None,
) -> Dict[str, Any]:
    """从 grade_mapping.md 读取分级映射表。返回字典结构。

    兼容标准库字段：grades、coefficients、thresholds。
    """
    path = mapping_file or Path(__file__).with_name(DEFAULT_GRADE_MAPPING_FILE)
    if not path.exists():
        return _default_grade_mapping()

    raw = path.read_text(encoding="utf-8")
    mapping: Dict[str, Any] = {"grades": {}, "coefficients": {}, "thresholds": {}}

    # 解析文件中的简单 markdown 表格，面向本项目模板的极简解析器。
    current_section: Optional[str] = None
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("## "):
            section = stripped[3:].strip().lower()
            if "grade" in section or "等级" in section:
                current_section = "grades"
            elif "coefficient" in section or "系数" in section:
                current_section = "coefficients"
            elif "threshold" in section or "阈值" in section:
                current_section = "thresholds"
            else:
                current_section = None
            continue

        if stripped.startswith("|") and current_section:
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if len(cells) < 2:
                continue
            key = cells[0]
            if key.startswith("---") or key == "等级" or key == "参数":
                continue
            value = cells[1] if len(cells) > 1 else ""
            if current_section == "grades":
                mapping["grades"][key.upper()] = value
            elif current_section == "coefficients":
                mapping["coefficients"][key] = value
            elif current_section == "thresholds":
                mapping["thresholds"][key] = value

    # 合并默认值
    defaults = _default_grade_mapping()
    for section_name in ("grades", "coefficients", "thresholds"):
        defaults.setdefault(section_name, {}).update(mapping.get(section_name, {}))
    return defaults


def _default_grade_mapping() -> Dict[str, Any]:
    return {
        "grades": {
            "UNVERIFIED": "0.0",
            "SELF_TEST": "1.0",
            "RERUN": "10.0",
            "EVIDENCED": "25.0",
            "CROSS_TASK": "40.0",
        },
        "coefficients": {
            "self_test_decay_base": str(DEFAULT_SELF_TEST_DECAY_BASE),
            "rerun_bonus": str(DEFAULT_RERUN_BONUS),
            "evidenced_bonus": str(DEFAULT_EVIDENCED_BONUS),
            "self_test_cap": str(DEFAULT_SELF_TEST_CAP),
            "base_weight": str(DEFAULT_BASE_WEIGHT),
        },
        "thresholds": {
            "qualified_min_grade": "RERUN",
            "qualified_min_score": "7.0",
        },
    }


def _load_delivery_template(template_file: Optional[Path] = None) -> str:
    path = template_file or Path(__file__).with_name(DEFAULT_DELIVERY_TEMPLATE_FILE)
    if path.exists():
        return path.read_text(encoding="utf-8")
    return (
        "# Delivery Report\n\n"
        "## Delivery Item\n\n"
        "## Evidence\n\n"
        "## Rerun Log\n\n"
        "## Verdict\n\n"
    )


# ---------------------------------------------------------------------------
# 分级记分
# ---------------------------------------------------------------------------

class GradeScorer:
    """根据信号等级与历史记录计算分级分数。

    兼容旧接口：grade_claim / score_claim / compute_contribution。
    """

    def __init__(self, mapping: Optional[Mapping[str, Any]] = None):
        mapping_data: Mapping[str, Any] = mapping or _default_grade_mapping()
        self.grades: Dict[str, Decimal] = {
            k.upper(): _decimal(v)
            for k, v in mapping_data.get("grades", {}).items()
        }
        coeffs = mapping_data.get("coefficients", {})
        self.self_test_decay_base = _decimal(
            coeffs.get("self_test_decay_base", DEFAULT_SELF_TEST_DECAY_BASE)
        )
        self.rerun_bonus = _decimal(
            coeffs.get("rerun_bonus", DEFAULT_RERUN_BONUS)
        )
        self.evidenced_bonus = _decimal(
            coeffs.get("evidenced_bonus", DEFAULT_EVIDENCED_BONUS)
        )
        self.self_test_cap = _decimal(
            coeffs.get("self_test_cap", DEFAULT_SELF_TEST_CAP)
        )
        self.base_weight = _decimal(
            coeffs.get("base_weight", DEFAULT_BASE_WEIGHT)
        )
        thresholds = mapping_data.get("thresholds", {})
        try:
            self.qualified_min_grade = SignalGrade.from_token(
                str(thresholds.get("qualified_min_grade", "RERUN"))
            )
        except ValueError:
            self.qualified_min_grade = SignalGrade.RERUN
        self.qualified_min_score = _decimal(
            thresholds.get("qualified_min_score", "7.0")
        )

    def base_score(self, grade: SignalGrade) -> Decimal:
        # 优先使用 grade_mapping.md 中 grades 表
        if grade.value in self.grades:
            return self.grades[grade.value]
        return _GRADE_BASE_SCORES.get(grade, Decimal("0"))

    def self_test_score(self, self_test_count: int) -> Decimal:
        """带边际递减的自检累积分：第 n 条按固定折价系数计算。

        grade_mapping.md 规定：
        - 第 1 条 100%
        - 第 2 条 60%
        - 第 3 条 30%
        - 第 4 条及以后 10%
        """
        if self_test_count <= 0:
            return Decimal("0")
        idx = min(self_test_count - 1, len(_SELF_TEST_DECAY_FACTORS) - 1)
        factor = _SELF_TEST_DECAY_FACTORS[idx]
        base = Decimal("3")
        return _round_decimal(base * factor)

    def compute_contribution(
        self,
        grade: SignalGrade,
        previous_claims: Sequence[QCClaim],
    ) -> Tuple[Decimal, str]:
        """计算一条新声明可贡献的分数及其权重来源。

        - UNVERIFIED：0 分，不产生已达标结论，权重来源 default。
        - SELF_TEST：按边际递减给分，权重来源 default。
        - RERUN：基础 10 分，权重来源 derived。
        - EVIDENCED：基础 10 分，权重来源 derived。
        - CROSS_TASK：基础 40 分，权重来源 derived。
        """
        if grade == SignalGrade.UNVERIFIED:
            return Decimal("0"), WEIGHT_SOURCE_DEFAULT

        if grade == SignalGrade.SELF_TEST:
            self_test_count = sum(
                1 for c in previous_claims if c.grade == SignalGrade.SELF_TEST
            )
            score = self.self_test_score(self_test_count + 1)
            return score, WEIGHT_SOURCE_DEFAULT

        if grade == SignalGrade.RERUN:
            return Decimal("10"), WEIGHT_SOURCE_DERIVED

        if grade == SignalGrade.EVIDENCED:
            return Decimal("10"), WEIGHT_SOURCE_DERIVED

        if grade == SignalGrade.CROSS_TASK:
            return Decimal("40"), WEIGHT_SOURCE_DERIVED

        return Decimal("0"), WEIGHT_SOURCE_DEFAULT

    def is_qualified(
        self,
        best_grade: SignalGrade,
        weighted_score: Decimal,
    ) -> bool:
        """只有达到最低等级且分数足够时才判为达标。"""
        return (
            _GRADE_ORDER[best_grade] >= _GRADE_ORDER[self.qualified_min_grade]
            and weighted_score >= self.qualified_min_score
        )

    def grade_claim(self, claim: QCClaim) -> SignalGrade:
        """对一条声明进行等级判定。"""
        return claim.grade

    def score_claim(self, claim: QCClaim) -> Decimal:
        """对一条声明计算贡献分。"""
        contribution, _ = self.compute_contribution(claim.grade, [])
        return contribution


# ---------------------------------------------------------------------------
# 证据生产与审计
# ---------------------------------------------------------------------------

def make_evidence(
    content: str,
    kind: str = "content",
    source: Optional[str] = None,
    meta: Optional[Mapping[str, Any]] = None,
) -> Evidence:
    """为文本内容生成可审计证据。"""
    merged_meta = dict(meta or {})
    if source is not None:
        merged_meta["source"] = source
    return Evidence(
        kind=kind,
        content_hash=_stable_hash(content),
        meta=merged_meta,
    )


def verify_evidence(evidence: Evidence, content: str) -> bool:
    """校验证据内容哈希是否与给定内容一致。"""
    return _stable_hash(content) == evidence.content_hash


def make_rerun_evidence(
    content: str,
    command: Optional[str] = None,
    exit_code: Optional[int] = None,
    deliverable: Optional[str] = None,
    output: Optional[str] = None,
    params: Optional[Mapping[str, Any]] = None,
) -> Evidence:
    """构造一次带数值复跑的证据。

    兼容两种调用方式：
    - make_rerun_evidence(content, command=..., exit_code=...)
    - make_rerun_evidence(deliverable=..., output=..., params=...)
    """
    if output is not None:
        payload = {
            "deliverable": deliverable or "",
            "output": output,
            "params": dict(params or {}),
            "timestamp": _utc_now_iso(),
        }
        content_to_hash = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        meta = {"deliverable": deliverable or "", "timestamp": payload["timestamp"]}
    else:
        payload = {
            "content": content,
            "command": command,
            "exit_code": exit_code,
            "timestamp": _utc_now_iso(),
        }
        content_to_hash = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        meta = {"timestamp": payload["timestamp"]}
        if command is not None:
            meta["command"] = command
        if exit_code is not None:
            meta["exit_code"] = exit_code

    return Evidence(
        kind="rerun",
        content_hash=_stable_hash(content_to_hash),
        meta=meta,
    )


# ---------------------------------------------------------------------------
# 账本（兼容旧接口 + 新接口）
# ---------------------------------------------------------------------------

class QCSignalLedger:
    """持久化质检信号账本。

    落盘格式为 JSONL，每条一行；同时保留内存索引便于查询与汇总。

    兼容旧接口：
    - submit(task_id, checker_id, claim)
    - summarize(task_id)
    - entries_for(task_id)
    - record(...)
    - make_claim(...)
    - claims_for(...)
    """

    def __init__(
        self,
        ledger_path: Optional[Path] = None,
        mapping_file: Optional[Path] = None,
        template_file: Optional[Path] = None,
    ):
        self.ledger_path = ledger_path or Path(__file__).with_name(DEFAULT_LEDGER_FILE)
        self.mapping_data = _load_grade_mapping(mapping_file)
        self.scorer = GradeScorer(self.mapping_data)
        self.template_text = _load_delivery_template(template_file)
        self._entries: List[LedgerEntry] = []
        self._claims: List[QCClaim] = []
        self._load()

    # -- 持久化 ------------------------------------------------------------

    def _load(self) -> None:
        self._entries.clear()
        self._claims.clear()
        if not self.ledger_path.exists():
            return
        with self.ledger_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    if "claim" in data:
                        # 新格式
                        claim = QCClaim.from_dict(data["claim"])
                        entry = LedgerEntry(
                            claim=claim,
                            ledger_id=str(data.get("ledger_id", "")),
                            recorded_at=str(data.get("recorded_at", "")),
                        )
                        self._entries.append(entry)
                        self._claims.append(claim)
                    else:
                        # 旧格式兼容（直接是 claim dict）
                        claim = QCClaim.from_dict(data)
                        entry = LedgerEntry(
                            claim=claim,
                            ledger_id=str(data.get("ledger_id", uuid.uuid4().hex)),
                            recorded_at=str(data.get("recorded_at", claim.created_at)),
                        )
                        self._entries.append(entry)
                        self._claims.append(claim)
                except (json.JSONDecodeError, KeyError, TypeError):
                    continue

    def _append_line(self, obj: Mapping[str, Any]) -> None:
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        with self.ledger_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n")

    def record(
        self,
        claim: QCClaim,
        persist: bool = True,
    ) -> LedgerEntry:
        """记录一条质检声明并返回账本条目。"""
        entry = LedgerEntry(
            claim=claim,
            ledger_id=uuid.uuid4().hex,
            recorded_at=_utc_now_iso(),
        )
        self._entries.append(entry)
        self._claims.append(claim)
        if persist:
            self._append_line({
                "ledger_id": entry.ledger_id,
                "recorded_at": entry.recorded_at,
                "claim": claim.to_dict(),
            })
        return entry

    # -- 旧接口兼容 ----------------------------------------------------------

    def submit(
        self,
        task_id: str,
        checker_id: str,
        claim: QCClaim,
    ) -> bool:
        """旧接口：提交一条质检声明。"""
        if not isinstance(claim, QCClaim):
            raise TypeError("claim must be QCClaim")
        previous = self.claims_for(task_id, claim.deliverable)
        contribution, source = self.scorer.compute_contribution(claim.grade, previous)
        claim = QCClaim(
            claim_id=getattr(claim, "claim_id", uuid.uuid4().hex),
            task_id=task_id,
            deliverable=getattr(claim, "deliverable", "default-deliverable"),
            claimed_by=checker_id,
            check_items=list(getattr(claim, "check_items", [])),
            grade=claim.grade,
            score_contribution=contribution,
            weight_source=source,
            evidence=list(getattr(claim, "evidence", []) or []),
            created_at=getattr(claim, "timestamp", _utc_now_iso()),
            metadata=dict(getattr(claim, "metadata", {}) or {}),
        )
        self.record(claim)
        return True

    def summarize(
        self,
        task_id: str,
        deliverable: Optional[str] = None,
        cross_task_weight: Optional[Decimal] = None,
    ) -> LedgerSummary:
        """汇总某任务或某交付物的所有信号。

        兼容旧接口：summarize(task_id)，自动取该任务下所有信号。
        兼容新接口：summarize(task_id, deliverable)。
        """
        if deliverable is None:
            # 旧接口：聚合该任务下所有交付物
            matching = [c for c in self._claims if c.task_id == task_id]
            if not matching:
                return LedgerSummary(
                    task_id=task_id,
                    deliverable="",
                    best_grade=SignalGrade.UNVERIFIED,
                    total_score=Decimal("0"),
                    self_test_count=0,
                    rerun_count=0,
                    evidenced_count=0,
                    cross_task_count=0,
                    weight_source=WEIGHT_SOURCE_DEFAULT,
                    weighted_score=Decimal("0"),
                    is_qualified=False,
                )
            deliverable = matching[0].deliverable
            # 继续走新接口逻辑
        return self._summarize_for_deliverable(
            task_id, deliverable, cross_task_weight
        )

    def _summarize_for_deliverable(
        self,
        task_id: str,
        deliverable: str,
        cross_task_weight: Optional[Decimal] = None,
    ) -> LedgerSummary:
        claims = self.claims_for(task_id, deliverable)
        if not claims:
            return LedgerSummary(
                task_id=task_id,
                deliverable=deliverable,
                best_grade=SignalGrade.UNVERIFIED,
                total_score=Decimal("0"),
                self_test_count=0,
                rerun_count=0,
                evidenced_count=0,
                cross_task_count=0,
                weight_source=WEIGHT_SOURCE_DEFAULT,
                weighted_score=Decimal("0"),
                is_qualified=False,
            )

        best_grade = max(claims, key=lambda c: _GRADE_ORDER[c.grade]).grade
        self_test_count = sum(1 for c in claims if c.grade == SignalGrade.SELF_TEST)
        rerun_count = sum(
            1 for c in claims if c.grade in (SignalGrade.RERUN, SignalGrade.EVIDENCED)
        )
        evidenced_count = sum(1 for c in claims if c.grade == SignalGrade.EVIDENCED)
        cross_task_count = sum(1 for c in claims if c.grade == SignalGrade.CROSS_TASK)

        # 重新计算每条声明的分数贡献（保证持久化后也能正确汇总）
        claims_with_scores: List[QCClaim] = []
        for c in claims:
            contribution, source = self.scorer.compute_contribution(
                c.grade, claims_with_scores
            )
            # 构建带分数的声明副本
            claims_with_scores.append(QCClaim(
                claim_id=c.claim_id,
                task_id=c.task_id,
                deliverable=c.deliverable,
                claimed_by=c.claimed_by,
                check_items=list(c.check_items),
                grade=c.grade,
                score_contribution=contribution,
                weight_source=source,
                evidence=list(c.evidence),
                created_at=c.created_at,
                metadata=dict(c.metadata),
            ))

        raw_total = sum(
            (c.score_contribution for c in claims_with_scores),
            Decimal("0"),
        )

        if cross_task_weight is not None:
            weight = _decimal(cross_task_weight)
            weight_source = WEIGHT_SOURCE_DERIVED
        elif cross_task_count > 0:
            weight = self.scorer.base_weight + Decimal("0.2") * Decimal(str(cross_task_count))
            weight_source = WEIGHT_SOURCE_DERIVED
        else:
            weight = self.scorer.base_weight
            weight_source = WEIGHT_SOURCE_DEFAULT

        weighted_score = _round_decimal(raw_total * weight)
        qualified = self.scorer.is_qualified(best_grade, weighted_score)

        return LedgerSummary(
            task_id=task_id,
            deliverable=deliverable,
            best_grade=best_grade,
            total_score=_round_decimal(raw_total),
            self_test_count=self_test_count,
            rerun_count=rerun_count,
            evidenced_count=evidenced_count,
            cross_task_count=cross_task_count,
            weight_source=weight_source,
            weighted_score=weighted_score,
            is_qualified=qualified,
        )

    # -- 声明构造 ------------------------------------------------------------

    def make_claim(
        self,
        task_id: str,
        deliverable: str,
        claimed_by: str,
        check_items: Sequence[str],
        grade: SignalGrade,
        evidence: Sequence[Evidence] = (),
        metadata: Optional[Mapping[str, Any]] = None,
    ) -> QCClaim:
        """构造一条质检声明，并自动计算分数贡献与权重来源。"""
        previous = self.claims_for(task_id, deliverable)
        contribution, source = self.scorer.compute_contribution(grade, previous)
        return QCClaim(
            claim_id=uuid.uuid4().hex,
            task_id=task_id,
            deliverable=deliverable,
            claimed_by=claimed_by,
            check_items=list(check_items),
            grade=grade,
            score_contribution=contribution,
            weight_source=source,
            evidence=list(evidence),
            metadata=dict(metadata or {}),
        )

    def record_claim(
        self,
        task_id: str,
        deliverable: str,
        claimed_by: str,
        check_items: Sequence[str],
        grade: SignalGrade,
        evidence: Sequence[Evidence] = (),
        metadata: Optional[Mapping[str, Any]] = None,
    ) -> QCClaim:
        """构造并立即记录一条声明。"""
        claim = self.make_claim(
            task_id=task_id,
            deliverable=deliverable,
            claimed_by=claimed_by,
            check_items=check_items,
            grade=grade,
            evidence=evidence,
            metadata=metadata,
        )
        self.record(claim)
        return claim

    # -- 查询 ----------------------------------------------------------------

    def claims_for(self, task_id: str, deliverable: str) -> List[QCClaim]:
        return [
            c
            for c in self._claims
            if c.task_id == task_id and c.deliverable == deliverable
        ]

    def entries_for(self, task_id: str) -> List[LedgerEntry]:
        """旧接口兼容：获取某任务的所有账本条目。"""
        return [
            e
            for e in self._entries
            if e.claim.task_id == task_id
        ]

    def all_claims(self) -> List[QCClaim]:
        return list(self._claims)

    def latest_claim_for(self, task_id: str, deliverable: str) -> Optional[QCClaim]:
        claims = self.claims_for(task_id, deliverable)
        if not claims:
            return None
        return claims[-1]

    # -- 报告 ----------------------------------------------------------------

    def export_summary(self, task_id: str, deliverable: str) -> Dict[str, Any]:
        return self.summarize(task_id, deliverable).to_dict()

    def render_delivery_report(
        self,
        task_id: str,
        deliverable: str,
    ) -> str:
        """使用交付模板填充分级信号，生成可读报告。"""
        summary = self.summarize(task_id, deliverable)
        claims = self.claims_for(task_id, deliverable)
        template = self.template_text

        # 兼容模板占位符
        report = template
        replacements = {
            "{{task_id}}": task_id,
            "{{deliverable}}": deliverable,
            "{{best_grade}}": summary.best_grade.value,
            "{{weighted_score}}": str(summary.weighted_score),
            "{{total_score}}": str(summary.total_score),
            "{{self_test_count}}": str(summary.self_test_count),
            "{{rerun_count}}": str(summary.rerun_count),
            "{{evidenced_count}}": str(summary.evidenced_count),
            "{{cross_task_count}}": str(summary.cross_task_count),
            "{{weight_source}}": summary.weight_source,
            "{{qualified}}": "PASS" if summary.is_qualified else "NOT QUALIFIED",
            "<TASK_ID>": task_id,
            "<ARTIFACT_PATH>": deliverable,
        }
        for key, value in replacements.items():
            report = report.replace(key, value)

        claim_lines = []
        for c in claims:
            claim_lines.append(
                f"- [{c.grade.value}] {c.claimed_by} "
                f"score={c.score_contribution} "
                f"source={c.weight_source} "
                f"items={len(c.check_items)}"
            )
        claim_block = "\n".join(claim_lines) if claim_lines else "- (no claims)"
        report = report.replace("{{claim_summary}}", claim_block)

        marker = "## Verdict"
        if marker in report:
            verdict = (
                f"{marker}\n\n"
                f"best_grade: {summary.best_grade.value}\n"
                f"weighted_score: {summary.weighted_score}\n"
                f"weight_source: {summary.weight_source}\n"
                f"qualified: {'PASS' if summary.is_qualified else 'NOT QUALIFIED'}\n"
            )
            report = report.replace(marker, verdict)
        else:
            report += "\n\n" + json.dumps(summary.to_dict(), ensure_ascii=False, indent=2)

        return report


# ---------------------------------------------------------------------------
# 命令行入口
# ---------------------------------------------------------------------------

def _cli(argv: Optional[Sequence[str]] = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="分级质检信号账本 CLI",
    )
    sub = parser.add_subparsers(dest="command")

    record_parser = sub.add_parser("record", help="记录一条质检声明")
    record_parser.add_argument("--task-id", required=True)
    record_parser.add_argument("--deliverable", required=True)
    record_parser.add_argument("--claimed-by", default="self")
    record_parser.add_argument("--grade", required=True)
    record_parser.add_argument("--check-item", action="append", default=[])
    record_parser.add_argument("--evidence-kind", default=None)
    record_parser.add_argument("--evidence-content", default=None)

    summary_parser = sub.add_parser("summary", help="查看交付物信号汇总")
    summary_parser.add_argument("--task-id", required=True)
    summary_parser.add_argument("--deliverable", required=True)

    report_parser = sub.add_parser("report", help="生成交付报告")
    report_parser.add_argument("--task-id", required=True)
    report_parser.add_argument("--deliverable", required=True)

    args = parser.parse_args(argv)

    ledger = QCSignalLedger()

    if args.command == "record":
        grade = SignalGrade.from_token(args.grade)
        evidence: List[Evidence] = []
        if args.evidence_kind and args.evidence_content is not None:
            evidence.append(make_evidence(content=args.evidence_content, kind=args.evidence_kind))
        claim = ledger.record_claim(
            task_id=args.task_id,
            deliverable=args.deliverable,
            claimed_by=args.claimed_by,
            check_items=args.check_item or ["unchecked"],
            grade=grade,
            evidence=evidence,
        )
        print(json.dumps(claim.to_dict(), ensure_ascii=False, indent=2))
        return 0

    if args.command == "summary":
        summary = ledger.summarize(args.task_id, args.deliverable)
        print(json.dumps(summary.to_dict(), ensure_ascii=False, indent=2))
        return 0

    if args.command == "report":
        print(ledger.render_delivery_report(args.task_id, args.deliverable))
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(_cli())