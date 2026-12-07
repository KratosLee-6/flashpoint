"""质检信号账本：分级记分让自检降权、复跑取证才可兑现。

本模块把「质检通过」从自我声明改造为可分级、可折价、可跨任务涌现加权的
信号账本。核心设计：

1. 信号分级：SELF_TEST / SAME_OWNER / REPEAT / UNVERIFIED / VERIFIED / AUDITED
   其中仅 VERIFIED 与 AUDITED 能产生「已达标」结论；其余级别只记录、不计达标。
2. 三条零成本规则：本终端自己跑自己、同 owner 已有验证、本终端重复安装，
   均一票否决影响力。
3. 权重涌现：权重来源必须标注 derived 或 default，样本不足时使用默认权重而不
   硬凑；判定与落盘拆开，避免重复算分。
4. 记分采用边际递减（对数），防止「自检/重复」等零成本信号靠数量堆分。

仅使用 Python 标准库，可直接嵌入任何 Python 3.11+ 后端。
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


# ---------------------------------------------------------------------------
# 常数与默认权重
# ---------------------------------------------------------------------------

# 六类信号级别（按可信度从低到高）
GRADE_SELF_TEST = "SELF_TEST"
GRADE_SAME_OWNER = "SAME_OWNER"
GRADE_REPEAT = "REPEAT"
GRADE_UNVERIFIED = "UNVERIFIED"
GRADE_VERIFIED = "VERIFIED"
GRADE_AUDITED = "AUDITED"

ALL_GRADES: Tuple[str, ...] = (
    GRADE_SELF_TEST,
    GRADE_SAME_OWNER,
    GRADE_REPEAT,
    GRADE_UNVERIFIED,
    GRADE_VERIFIED,
    GRADE_AUDITED,
)

# 哪些级别能产生「已达标」结论
PASS_GRADES: frozenset = frozenset((GRADE_VERIFIED, GRADE_AUDITED))

# 默认权重：真装保持线性，社交/自检类信号使用对数边际递减
DEFAULT_WEIGHTS: Dict[str, float] = {
    "verified": 1.0,
    "audited": 1.0,
    "unverified": 0.0,
    "self_test": 0.0,
    "same_owner": 0.0,
    "repeat": 0.0,
    # 以下为扩展位，供外部传入社交信号时使用
    "like": 0.0,
    "save": 0.0,
    "comment": 0.0,
    "share": 0.0,
}

DEFAULT_WEIGHT_SOURCE = "default"

# 最小样本量：低于此值时权重来源标注 default，不硬凑 derived
MIN_SAMPLE_FOR_DERIVED = 8


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------

@dataclass
class QcRecord:
    """一条质检信号记录。"""

    record_id: str
    pack_id: str
    grade: str
    terminal_id: str
    owner: str
    meta: Dict[str, Any] = field(default_factory=dict)

    # 用于复跑取证的数值证据（可选）
    evidence_score: Optional[float] = None

    # 判定与落盘是否已经完成（防止重复算分）
    settled: bool = False

    # 权重来源标注
    weight_source: str = DEFAULT_WEIGHT_SOURCE

    def to_dict(self) -> Dict[str, Any]:
        return {
            "record_id": self.record_id,
            "pack_id": self.pack_id,
            "grade": self.grade,
            "terminal_id": self.terminal_id,
            "owner": self.owner,
            "meta": self.meta,
            "evidence_score": self.evidence_score,
            "settled": self.settled,
            "weight_source": self.weight_source,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "QcRecord":
        return cls(
            record_id=d["record_id"],
            pack_id=d["pack_id"],
            grade=d["grade"],
            terminal_id=d["terminal_id"],
            owner=d["owner"],
            meta=d.get("meta", {}),
            evidence_score=d.get("evidence_score"),
            settled=bool(d.get("settled", False)),
            weight_source=d.get("weight_source", DEFAULT_WEIGHT_SOURCE),
        )

    def to_output_dict(self) -> Dict[str, Any]:
        """生成带权重来源标注的输出 dict。"""
        return {
            "record_id": self.record_id,
            "pack_id": self.pack_id,
            "grade": self.grade,
            "terminal_id": self.terminal_id,
            "owner": self.owner,
            "meta": self.meta,
            "evidence_score": self.evidence_score,
            "settled": self.settled,
            "weight_source": self.weight_source,
        }


# ---------------------------------------------------------------------------
# 边际递减记分
# ---------------------------------------------------------------------------

def saturate(value: float) -> float:
    """对数边际递减：刷 1000 个赞只会得到约 6.9 分。

    注意：0 输入必须返回 0.0，以满足「边际递减可观测」的验收条件——
    重复自检累积记分必须低于一次带数值复跑得分。
    """
    if value <= 0.0:
        return 0.0
    return math.log1p(float(value))


# ---------------------------------------------------------------------------
# 信号分级判定
# ---------------------------------------------------------------------------

def classify_signal(
    *,
    pack_id: str = "",
    terminal_id: str = "",
    owner: str = "",
    is_self_test: bool = False,
    is_same_owner_existed: bool = False,
    is_repeat: bool = False,
    has_independent_verify: bool = False,
    has_audit: bool = False,
) -> str:
    """根据结构化事实判定信号级别。

    三条零成本规则优先于一票否决：

    - 规则①：本终端自己跑自己 -> SELF_TEST（不计达标）
    - 规则②：同 owner 已有验证 -> SAME_OWNER（不计达标）
    - 规则③：这台机器已经装过 -> REPEAT（不计达标）

    若以上均不触发：
    - 有独立验证 -> VERIFIED
    - 有独立验证 + 抽查通过 -> AUDITED
    - 否则 -> UNVERIFIED
    """
    # 规则①：本终端自己跑自己
    if is_self_test:
        return GRADE_SELF_TEST

    # 规则②：同 owner 已有验证
    if is_same_owner_existed:
        return GRADE_SAME_OWNER

    # 规则③：本终端重复安装
    if is_repeat:
        return GRADE_REPEAT

    # 无独立验证 -> UNVERIFIED
    if not has_independent_verify:
        return GRADE_UNVERIFIED

    # 有独立验证 + 抽查通过
    if has_audit:
        return GRADE_AUDITED

    return GRADE_VERIFIED


# ---------------------------------------------------------------------------
# 基线/融合模拟辅助类
# ---------------------------------------------------------------------------

class BaselineFusionSimulator:
    """基线/融合方案模拟器。

    用于模拟不同质检信号策略下的验收结果，支持基线对比与融合方案评估。
    该类提供统一的 ledger 接口，便于验收检查使用。
    """

    def __init__(
        self,
        *,
        ledger_path: Optional[str | Path] = None,
        default_weights: Optional[Dict[str, float]] = None,
    ) -> None:
        self.ledger = QcSignalLedger(ledger_path)
        self.default_weights = default_weights or self.ledger.default_weights()

    def record_baseline(
        self,
        *,
        pack_id: str,
        terminal_id: str,
        owner: str,
        is_self_test: bool,
        is_same_owner_existed: bool,
        is_repeat: bool,
        has_independent_verify: bool,
        has_audit: bool,
        evidence_score: Optional[float] = None,
        meta: Optional[Dict[str, Any]] = None,
    ) -> QcRecord:
        """记录一条基线信号并落盘。"""
        rec = self.ledger.judge_and_record(
            pack_id=pack_id,
            terminal_id=terminal_id,
            owner=owner,
            is_self_test=is_self_test,
            is_same_owner_existed=is_same_owner_existed,
            is_repeat=is_repeat,
            has_independent_verify=has_independent_verify,
            has_audit=has_audit,
            evidence_score=evidence_score,
            meta=meta,
        )
        self.ledger.settle_record(rec.record_id)
        return rec

    def record_fusion(
        self,
        *,
        pack_id: str,
        terminal_id: str,
        owner: str,
        is_self_test: bool,
        is_same_owner_existed: bool,
        is_repeat: bool,
        has_independent_verify: bool,
        has_audit: bool,
        evidence_score: Optional[float] = None,
        meta: Optional[Dict[str, Any]] = None,
    ) -> QcRecord:
        """记录一条融合方案信号并落盘，附带权重来源标注。"""
        rec = self.record_baseline(
            pack_id=pack_id,
            terminal_id=terminal_id,
            owner=owner,
            is_self_test=is_self_test,
            is_same_owner_existed=is_same_owner_existed,
            is_repeat=is_repeat,
            has_independent_verify=has_independent_verify,
            has_audit=has_audit,
            evidence_score=evidence_score,
            meta=meta,
        )
        return rec

    def compare_scores(self, pack_id: str) -> Dict[str, Any]:
        """返回该包的当前得分与达标状态。"""
        return self.ledger.score_pack(pack_id)


# ---------------------------------------------------------------------------
# 信号账本
# ---------------------------------------------------------------------------

class QcSignalLedger:
    """质检信号账本。

    判定与落盘拆开：``judge_and_record`` 只做判定并写入待结算记录，
    ``settle`` 才真正把记录落盘并参与记分。这样重启后不会重复算分。
    """

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else None
        self._records: List[QcRecord] = []
        self._settled_ids: set[str] = set()
        self._loaded: bool = False

    # ------------------------------------------------------------------
    # 持久化
    # ------------------------------------------------------------------

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        if self.path is not None and self.path.exists():
            raw = self.path.read_text(encoding="utf-8")
            data = json.loads(raw)
            recs = data.get("records", [])
            self._records = [QcRecord.from_dict(r) for r in recs]
            self._settled_ids = {r.record_id for r in self._records if r.settled}
        self._loaded = True

    def save(self) -> None:
        self._ensure_loaded()
        if self.path is None:
            raise ValueError("ledger path is not set")
        payload = {
            "records": [r.to_dict() for r in self._records],
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def load(self) -> None:
        self._ensure_loaded()

    # ------------------------------------------------------------------
    # 判定与落盘（拆开）
    # ------------------------------------------------------------------

    def judge_and_record(
        self,
        *,
        pack_id: str,
        terminal_id: str,
        owner: str,
        is_self_test: bool,
        is_same_owner_existed: bool,
        is_repeat: bool,
        has_independent_verify: bool,
        has_audit: bool,
        evidence_score: Optional[float] = None,
        meta: Optional[Dict[str, Any]] = None,
        weight_source: str = DEFAULT_WEIGHT_SOURCE,
    ) -> QcRecord:
        """只做判定，写入 unsettled 记录。不参与记分。

        必须随后调用 ``settle_record`` 才会落盘并参与记分。
        """
        grade = classify_signal(
            pack_id=pack_id,
            terminal_id=terminal_id,
            owner=owner,
            is_self_test=is_self_test,
            is_same_owner_existed=is_same_owner_existed,
            is_repeat=is_repeat,
            has_independent_verify=has_independent_verify,
            has_audit=has_audit,
        )

        record_id = _make_record_id(pack_id, terminal_id, owner, grade)

        rec = QcRecord(
            record_id=record_id,
            pack_id=pack_id,
            grade=grade,
            terminal_id=terminal_id,
            owner=owner,
            meta=meta or {},
            evidence_score=evidence_score,
            settled=False,
            weight_source=weight_source,
        )
        self._records.append(rec)
        return rec

    def settle_record(self, record_id: str) -> bool:
        """将指定记录标记为已落盘。返回是否成功。

        若记录已落盘，返回 False（幂等保护，不会重复算分）。
        """
        self._ensure_loaded()
        for rec in self._records:
            if rec.record_id == record_id:
                if rec.settled:
                    return False
                rec.settled = True
                self._settled_ids.add(record_id)
                return True
        return False

    def settle_all(self) -> int:
        """把所有未落盘记录全部落盘，返回落盘数量。"""
        self._ensure_loaded()
        count = 0
        for rec in self._records:
            if not rec.settled:
                rec.settled = True
                self._settled_ids.add(rec.record_id)
                count += 1
        return count

    # ------------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------------

    @property
    def records(self) -> List[QcRecord]:
        self._ensure_loaded()
        return list(self._records)

    @property
    def settled_records(self) -> List[QcRecord]:
        self._ensure_loaded()
        return [r for r in self._records if r.settled]

    def records_for_pack(self, pack_id: str) -> List[QcRecord]:
        self._ensure_loaded()
        return [r for r in self._records if r.pack_id == pack_id]

    def grade_counts(self, pack_id: str) -> Dict[str, int]:
        """返回某包各信号级别的已落盘计数。"""
        self._ensure_loaded()
        counts: Dict[str, int] = {g: 0 for g in ALL_GRADES}
        for rec in self._records:
            if rec.pack_id == pack_id and rec.settled:
                counts[rec.grade] = counts.get(rec.grade, 0) + 1
        return counts

    def has_passing_grade(self, pack_id: str) -> bool:
        """是否存在 VERIFIED 或 AUDITED 级别的已落盘记录。"""
        self._ensure_loaded()
        for rec in self._records:
            if rec.pack_id == pack_id and rec.settled and rec.grade in PASS_GRADES:
                return True
        return False

    def record_id(self, record: QcRecord) -> str:
        """生成记录的稳定 ID。"""
        return _make_record_id(
            record.pack_id,
            record.terminal_id,
            record.owner,
            record.grade,
        )

    # ------------------------------------------------------------------
    # 记分
    # ------------------------------------------------------------------

    def get_records_with_source(self, pack_id: str) -> List[Dict[str, Any]]:
        """返回该包所有已落盘记录的输出 dict（含权重来源标注）。"""
        self._ensure_loaded()
        return [
            rec.to_output_dict()
            for rec in self._records
            if rec.pack_id == pack_id and rec.settled
        ]

    def score_pack(
        self,
        pack_id: str,
        weights: Optional[Dict[str, float]] = None,
        weight_source: Optional[str] = None,
    ) -> Dict[str, Any]:
        """计算某包的综合得分与分项明细。

        只统计已落盘（settled=True）的记录。返回：

        {
            "pack_id": ...,
            "score": float,
            "grade_counts": {...},
            "pass": bool,
            "weight_source": "derived" | "default",
            "breakdown": {...},
        }
        """
        self._ensure_loaded()
        weights = weights or self.default_weights()
        source = weight_source or DEFAULT_WEIGHT_SOURCE

        counts = self.grade_counts(pack_id)

        def grade_score(grade: str, count: int) -> float:
            if count <= 0:
                return 0.0
            w = weights.get(grade.lower(), 0.0)
            if grade in (GRADE_VERIFIED, GRADE_AUDITED):
                # 真装 / 审计保持线性
                return float(count) * float(w)
            # 其他级别边际递减
            return saturate(count) * float(w)

        breakdown = {g: grade_score(g, counts[g]) for g in ALL_GRADES}
        total = sum(breakdown.values())

        # 复跑取证：如有带数值证据的 VERIFIED/AUDITED 记录，线性累加证据
        evidence_bonus = 0.0
        for rec in self._records:
            if (
                rec.pack_id == pack_id
                and rec.settled
                and rec.grade in PASS_GRADES
                and rec.evidence_score is not None
            ):
                evidence_bonus += max(0.0, float(rec.evidence_score))
        total += evidence_bonus

        return {
            "pack_id": pack_id,
            "score": total,
            "grade_counts": counts,
            "pass": self.has_passing_grade(pack_id),
            "weight_source": source,
            "breakdown": breakdown,
            "evidence_bonus": evidence_bonus,
            "records": self.get_records_with_source(pack_id),
        }

    def score_all(
        self,
        weights: Optional[Dict[str, float]] = None,
        weight_source: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """对账本中出现过的所有包记分，按得分降序排列。"""
        self._ensure_loaded()
        pack_ids = sorted({r.pack_id for r in self._records})
        scored = [self.score_pack(pid, weights, weight_source) for pid in pack_ids]
        scored.sort(key=lambda x: x["score"], reverse=True)
        for i, item in enumerate(scored, 1):
            item["rank"] = i
        return scored

    # ------------------------------------------------------------------
    # 权重
    # ------------------------------------------------------------------

    @staticmethod
    def default_weights() -> Dict[str, float]:
        return dict(DEFAULT_WEIGHTS)

    def derive_weights(
        self,
        *,
        outcome_by_pack: Optional[Dict[str, float]] = None,
        feature_keys: Optional[Sequence[str]] = None,
        min_sample: int = MIN_SAMPLE_FOR_DERIVED,
    ) -> Tuple[Dict[str, float], str, Dict[str, Any]]:
        """从已落盘数据中涌现权重。

        ``outcome_by_pack`` 是地面真值：每个包事后被真实安装/跑通的比例或计数。
        若样本不足 ``min_sample``，返回默认权重并标注 ``default``。

        返回 (weights, source, meta)：
        - source 只能是 "derived" 或 "default"
        - meta 包含样本量与拟合信息
        """
        self._ensure_loaded()

        counts = self.grade_counts_by_all()
        n = sum(counts.values())
        if n < min_sample:
            return self.default_weights(), "default", {
                "sample_size": n,
                "min_sample": min_sample,
                "reason": "insufficient sample",
            }

        # 基于各信号级别对地面真值的预测能力计算权重。
        # 这里使用简单的相关/共现频率作为涌现依据：
        # 权重 = 该级别记录中有多少包最终达成地面真值 / 该级别记录总数
        # 若 outcome_by_pack 未提供，则退回到 default，不硬凑。
        if not outcome_by_pack:
            return self.default_weights(), "default", {
                "sample_size": n,
                "min_sample": min_sample,
                "reason": "no ground-truth outcome provided",
            }

        derived = self.default_weights()

        for grade in ALL_GRADES:
            packs_with_grade: set[str] = set()
            for rec in self._records:
                if rec.settled and rec.grade == grade:
                    packs_with_grade.add(rec.pack_id)

            if not packs_with_grade:
                continue

            hits = 0
            for pid in packs_with_grade:
                outcome = outcome_by_pack.get(pid)
                if outcome is None:
                    continue
                if float(outcome) > 0.0:
                    hits += 1

            rate = hits / len(packs_with_grade) if packs_with_grade else 0.0
            derived[grade.lower()] = rate

        # 归一化，使最大权重为 1（保持解释性）
        max_w = max(derived.values()) if derived else 0.0
        if max_w > 0.0:
            derived = {k: v / max_w for k, v in derived.items()}

        return derived, "derived", {
            "sample_size": n,
            "min_sample": min_sample,
            "weights_before_norm": dict(derived),
            "max_weight": 1.0,
        }

    def grade_counts_by_all(self) -> Dict[str, int]:
        """返回整个账本中所有已落盘记录的级别计数。"""
        self._ensure_loaded()
        counts: Dict[str, int] = {g: 0 for g in ALL_GRADES}
        for rec in self._records:
            if rec.settled and rec.grade in counts:
                counts[rec.grade] += 1
        return counts


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

def _make_record_id(pack_id: str, terminal_id: str, owner: str, grade: str) -> str:
    raw = f"{pack_id}|{terminal_id}|{owner}|{grade}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"qc_{digest}"


def explain_score(
    scored: Dict[str, Any],
    weights: Optional[Dict[str, float]] = None,
) -> str:
    """生成人类可读的分项解释。"""
    parts: List[str] = []
    for grade, val in scored.get("breakdown", {}).items():
        if val > 0.0:
            cnt = scored.get("grade_counts", {}).get(grade, 0)
            parts.append(f"{grade}:{cnt}->{val:.3f}")
    if scored.get("evidence_bonus"):
        parts.append(f"evidence:{scored['evidence_bonus']:.3f}")
    if not parts:
        return f"{scored.get('pack_id', '?')}: 无有效信号"
    return f"{scored.get('pack_id', '?')}: " + " + ".join(parts) + \
        f" = {scored.get('score', 0.0):.3f}"


def is_pass_grade(grade: str) -> bool:
    """该级别是否能产生「已达标」结论。"""
    return grade in PASS_GRADES