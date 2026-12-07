"""信号账本记录器：分级写入、判定与落盘拆开、log1p 折价与权重涌现输出。

分级来源见 grade_mapping.md：
    SELF_TEST   — 同会话自检，独立验证权重 0（借 B 规则①形状）
    UNVERIFIED  — 只跑清单不带数值的口头验证
    VERIFIED    — 重跑 detect.py 且计数与账本一致
    AUDITED     — 人工抽查位；通道未建时最高只到 VERIFIED

设计约束：
    - 判定（是否计入当前轮次）与落盘（写入历史）拆开；
    - 同类自检信号累积记分按 log1p 折价，使反复自检无法压过一次带数值的复跑；
    - 权重来源字段如实标注 derived / default。
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence


GRADE_SELF_TEST = "SELF_TEST"
GRADE_UNVERIFIED = "UNVERIFIED"
GRADE_VERIFIED = "VERIFIED"
GRADE_AUDITED = "AUDITED"

VALID_GRADES = (GRADE_SELF_TEST, GRADE_UNVERIFIED, GRADE_VERIFIED, GRADE_AUDITED)

# 证据类型：自检/复跑/抽查通道
EVIDENCE_KIND_SELF = "self_check"
EVIDENCE_KIND_RERUN = "rerun_detect"
EVIDENCE_KIND_AUDIT = "audit_spot_check"

VALID_EVIDENCE_KINDS = (EVIDENCE_KIND_SELF, EVIDENCE_KIND_RERUN, EVIDENCE_KIND_AUDIT)

# 默认权重：样本不足时如实标 default，不硬凑。
# 自检独立验证权重为 0；复跑数值证据权重 1；人工抽查权重 2。
DEFAULT_WEIGHTS = {
    EVIDENCE_KIND_SELF: 0.0,
    EVIDENCE_KIND_RERUN: 1.0,
    EVIDENCE_KIND_AUDIT: 2.0,
}

# 至少需要多少历史验证样本才可“涌现”权重。
MIN_SAMPLES_FOR_DERIVED = 8


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class EvidenceRecord:
    """一条已作废或被替代之前有效证据的不可变记录。"""

    evidence_id: str
    evidence_type: str  # 六类分级
    evidence_kind: str  # self_check / rerun_detect / audit_spot_check
    description: str
    detect_checksum: Optional[str]  # 重跑 detect.py 的哈希；非复跑证据可为 None
    detect_count: Optional[int]      # 重跑 detect.py 检出计数；非复跑证据可为 None
    created_at: str
    superseded_by: Optional[str]
    voided: bool = False


@dataclass
class LedgerState:
    """账本内存态。"""

    task_id: str
    records: Dict[str, EvidenceRecord] = field(default_factory=dict)
    active_from: str = field(default_factory=_utc_now_iso)
    updated_at: str = field(default_factory=_utc_now_iso)


class QCSignalLedger:
    """质检信号账本。

    职责：
        - record_self_check / record_unverified / record_rerun / record_audit
          只负责判定本轮是否应计入与生成待落盘记录；
        - commit_pending / write_state 才真正落盘；
        - effective_score 按 log1p 折价与权重计算当前可信记分；
        - derive_weights 从历史验证样本涌现权重，不足则标 default；
        - delivery_snapshot 输出仅供报告模板使用的分级记分与解释。
    """

    def __init__(self, task_id: str, storage_path: Optional[Path] = None):
        self.task_id = task_id
        self.storage_path = storage_path
        self._state = LedgerState(task_id=task_id)
        self._pending: List[EvidenceRecord] = []
        self._supersede_stack: List[str] = []  # 待作废旧证据 id（提交时批量生效）
        if storage_path is not None:
            self._load_if_exists()

    # ------------------------------------------------------------------
    # 存取与落盘
    # ------------------------------------------------------------------
    @property
    def state(self) -> LedgerState:
        return self._state

    def _state_file(self) -> Path:
        assert self.storage_path is not None, "storage_path 未设置，无法落盘"
        return self.storage_path / f"{self.task_id}.ledger.json"

    def _load_if_exists(self) -> None:
        path = self._state_file()
        if not path.exists():
            return
        raw = json.loads(path.read_text(encoding="utf-8"))
        state = LedgerState(task_id=raw.get("task_id", self.task_id))
        state.active_from = raw.get("active_from", state.active_from)
        state.updated_at = raw.get("updated_at", state.updated_at)
        for item in raw.get("records", []):
            rec = EvidenceRecord(**item)
            state.records[rec.evidence_id] = rec
        # 账本恢复后，待作废标记与待落盘队列不应自动续存，保持空。
        self._state = state

    def write_state(self) -> Path:
        """把已提交状态写入磁盘。未设置 storage_path 时抛异常。"""
        path = self._state_file()
        payload = {
            "task_id": self._state.task_id,
            "active_from": self._state.active_from,
            "updated_at": self._state.updated_at,
            "records": [self._record_to_dict(r) for r in self._state.records.values()],
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    @staticmethod
    def _record_to_dict(rec: EvidenceRecord) -> Dict[str, Any]:
        return {
            "evidence_id": rec.evidence_id,
            "evidence_type": rec.evidence_type,
            "evidence_kind": rec.evidence_kind,
            "description": rec.description,
            "detect_checksum": rec.detect_checksum,
            "detect_count": rec.detect_count,
            "created_at": rec.created_at,
            "superseded_by": rec.superseded_by,
            "voided": rec.voided,
        }

    # ------------------------------------------------------------------
    # 录入与判定（不落盘）
    # ------------------------------------------------------------------
    def record_self_check(
        self,
        description: str,
        *,
        evidence_id: Optional[str] = None,
    ) -> EvidenceRecord:
        """记录同会话自检：SELF_TEST 级，独立验证权重 0，log1p 折价区内。"""
        return self._prepare_record(
            evidence_id=evidence_id,
            evidence_type=GRADE_SELF_TEST,
            evidence_kind=EVIDENCE_KIND_SELF,
            description=description,
        )

    def record_unverified(
        self,
        description: str,
        *,
        evidence_id: Optional[str] = None,
    ) -> EvidenceRecord:
        """记录只跑清单不带数值的口头验证：UNVERIFIED 级。"""
        return self._prepare_record(
            evidence_id=evidence_id,
            evidence_type=GRADE_UNVERIFIED,
            evidence_kind=EVIDENCE_KIND_SELF,
            description=description,
        )

    def record_rerun(
        self,
        description: str,
        *,
        detect_checksum: str,
        detect_count: int,
        expected_checksum: Optional[str] = None,
        expected_count: Optional[int] = None,
        evidence_id: Optional[str] = None,
    ) -> EvidenceRecord:
        """记录重跑 detect.py 的证据。

        计数与账本记录一致才记 VERIFIED 级；对不上则记 UNVERIFIED。
        """
        count_match = expected_count is None or detect_count == expected_count
        checksum_match = expected_checksum is None or detect_checksum == expected_checksum
        if not (count_match and checksum_match):
            return self._prepare_record(
                evidence_id=evidence_id,
                evidence_type=GRADE_UNVERIFIED,
                evidence_kind=EVIDENCE_KIND_SELF,
                description=(
                    f"{description}；数值验证未通过"
                    f"（计数匹配={count_match}，哈希匹配={checksum_match}）"
                ),
                detect_checksum=detect_checksum,
                detect_count=detect_count,
            )
        return self._prepare_record(
            evidence_id=evidence_id,
            evidence_type=GRADE_VERIFIED,
            evidence_kind=EVIDENCE_KIND_RERUN,
            description=description,
            detect_checksum=detect_checksum,
            detect_count=detect_count,
        )

    def record_audit(
        self,
        description: str,
        *,
        detect_checksum: Optional[str] = None,
        detect_count: Optional[int] = None,
        evidence_id: Optional[str] = None,
        channel_available: bool = False,
    ) -> EvidenceRecord:
        """记录人工抽查位。通道未建时如实缺席，最高只到 VERIFIED。

        若无通道标记为 available，则退回 VERIFIED 并保留原始描述；
        若通道可用才记 AUDITED。
        """
        if not channel_available:
            return self._prepare_record(
                evidence_id=evidence_id,
                evidence_type=GRADE_VERIFIED,
                evidence_kind=EVIDENCE_KIND_RERUN,
                description=f"{description}（人工抽查通道未建立，按 VERIFIED 上限记）",
                detect_checksum=detect_checksum,
                detect_count=detect_count,
            )
        return self._prepare_record(
            evidence_id=evidence_id,
            evidence_type=GRADE_AUDITED,
            evidence_kind=EVIDENCE_KIND_AUDIT,
            description=description,
            detect_checksum=detect_checksum,
            detect_count=detect_count,
        )

    def _prepare_record(
        self,
        *,
        evidence_id: Optional[str],
        evidence_type: str,
        evidence_kind: str,
        description: str,
        detect_checksum: Optional[str] = None,
        detect_count: Optional[int] = None,
    ) -> EvidenceRecord:
        if evidence_type not in VALID_GRADES:
            raise ValueError(f"未知证据分级：{evidence_type}")
        if evidence_kind not in VALID_EVIDENCE_KINDS:
            raise ValueError(f"未知证据类型：{evidence_kind}")
        rid = evidence_id or _sha256_hex(
            f"{self.task_id}|{evidence_type}|{evidence_kind}|{description}|{_utc_now_iso()}"
        )
        rec = EvidenceRecord(
            evidence_id=rid,
            evidence_type=evidence_type,
            evidence_kind=evidence_kind,
            description=description,
            detect_checksum=detect_checksum,
            detect_count=detect_count,
            created_at=_utc_now_iso(),
            superseded_by=None,
            voided=False,
        )
        self._pending.append(rec)
        return rec

    def supersede(self, evidence_id: str) -> None:
        """标记某条旧证据待作废。提交后旧证据不计入有效记分。"""
        self._supersede_stack.append(evidence_id)

    def commit_pending(self) -> int:
        """判定与落盘拆开：把本轮待写入证据真正落进账本，并执行作废。

        返回本提交批次内的证据数（含被作废者不重新计入）。
        """
        committed = 0
        for rec in self._pending:
            self._state.records[rec.evidence_id] = rec
            committed += 1
        for old_id in self._supersede_stack:
            old = self._state.records.get(old_id)
            if old is not None and not old.voided:
                self._state.records[old_id] = EvidenceRecord(
                    evidence_id=old.evidence_id,
                    evidence_type=old.evidence_type,
                    evidence_kind=old.evidence_kind,
                    description=old.description,
                    detect_checksum=old.detect_checksum,
                    detect_count=old.detect_count,
                    created_at=old.created_at,
                    superseded_by=rec.evidence_id if self._pending else None,
                    voided=True,
                )
        self._pending.clear()
        self._supersede_stack.clear()
        self._state.updated_at = _utc_now_iso()
        if self.storage_path is not None:
            self.write_state()
        return committed

    # ------------------------------------------------------------------
    # 分级记分与折价
    # ------------------------------------------------------------------
    def active_records(
        self,
        *,
        evidence_kind: Optional[str] = None,
        evidence_type: Optional[str] = None,
        include_pending: bool = False,
    ) -> List[EvidenceRecord]:
        """返回未作废证据列表。include_pending 可纳入尚未提交的记录。"""
        records = [r for r in self._state.records.values() if not r.voided]
        if include_pending:
            records = records + list(self._pending)
        if evidence_kind is not None:
            records = [r for r in records if r.evidence_kind == evidence_kind]
        if evidence_type is not None:
            records = [r for r in records if r.evidence_type == evidence_type]
        return sorted(records, key=lambda r: r.created_at)

    def _log1p_discounted_count(self, records: Sequence[EvidenceRecord]) -> float:
        """同类证据计数按 log1p 折价，使多次自检无法线性堆分。"""
        n = len(records)
        return math.log1p(n)

    def effective_score(
        self,
        *,
        weights: Optional[Dict[str, float]] = None,
        include_pending: bool = False,
    ) -> Dict[str, float]:
        """按分级权重与 log1p 折价计算有效记分。

        返回：
            score_by_kind  — 每类证据的折价后分值
            kind_source    — 每类证据的权重来源
            total          — 总分
            verified_count — 有效 VERIFIED 级证据条数
        """
        if weights is None:
            weights, _kind_source = self.derive_weights()
        score_by_kind: Dict[str, float] = {}
        for kind in VALID_EVIDENCE_KINDS:
            recs = self.active_records(evidence_kind=kind, include_pending=include_pending)
            if not recs:
                continue
            w = weights.get(kind, DEFAULT_WEIGHTS[kind])
            score_by_kind[kind] = w * self._log1p_discounted_count(recs)

        verified = self.active_records(evidence_type=GRADE_VERIFIED, include_pending=include_pending)
        audited = self.active_records(evidence_type=GRADE_AUDITED, include_pending=include_pending)

        _, kind_source = self.derive_weights()
        return {
            "score_by_kind": score_by_kind,
            "kind_source": kind_source,
            "total": sum(score_by_kind.values()),
            "verified_count": len(verified) + len(audited),
        }

    def derive_weights(self) -> tuple[Dict[str, float], Dict[str, str]]:
        """从历史验证样本涌现权重；样本不足如实标 default 不硬凑。

        涌现规则简版：用 VERIFIED/AUDITED 有效证据数与总证据数之比作基础，
        再乘以证据类型常数。样本量不足时直接退回 default 权重。
        """
        total = sum(
            1
            for r in self._state.records.values()
            if not r.voided and r.evidence_kind in VALID_EVIDENCE_KINDS
        )
        verified_like = sum(
            1
            for r in self._state.records.values()
            if not r.voided and r.evidence_type in (GRADE_VERIFIED, GRADE_AUDITED)
        )
        sources: Dict[str, str] = {}
        weights: Dict[str, float] = {}
        if total < MIN_SAMPLES_FOR_DERIVED or verified_like == 0:
            weights.update(DEFAULT_WEIGHTS)
            for kind in VALID_EVIDENCE_KINDS:
                sources[kind] = "default"
            return weights, sources

        # 有足够样本：以实证验证密度缩放各证据类型权重；如实标 derived。
        verified_ratio = verified_like / total
        for kind in VALID_EVIDENCE_KINDS:
            if kind == EVIDENCE_KIND_SELF:
                # 自检形状规则：独立验证权重恒为 0，防止冒充质量。
                weights[kind] = 0.0
            elif kind == EVIDENCE_KIND_RERUN:
                weights[kind] = 1.0 * verified_ratio
            elif kind == EVIDENCE_KIND_AUDIT:
                weights[kind] = 2.0 * verified_ratio
            sources[kind] = "derived"
        return weights, sources

    # ------------------------------------------------------------------
    # 交付报告所需的快照（供 delivery_report_template.md 使用）
    # ------------------------------------------------------------------
    def delivery_snapshot(
        self,
        *,
        include_pending: bool = False,
    ) -> Dict[str, Any]:
        """生成交付摘要所需的账本快照。不直接写文件。"""
        score_info = self.effective_score(include_pending=include_pending)
        verified = self.active_records(evidence_type=GRADE_VERIFIED, include_pending=include_pending)
        has_verified = len(verified) > 0
        conclusion = "已达标" if has_verified else "已改"
        breakdown_lines: List[str] = []
        for kind in VALID_EVIDENCE_KINDS:
            recs = self.active_records(evidence_kind=kind, include_pending=include_pending)
            if not recs:
                continue
            grades = [r.evidence_type for r in recs]
            breakdown_lines.append(
                f"{kind}: {len(recs)} 条（{', '.join(sorted(set(grades)))}），"
                f"折价计数 {self._log1p_discounted_count(recs):.3f}，"
                f"权重来源 {score_info['kind_source'].get(kind, 'default')}"
            )
        return {
            "task_id": self.task_id,
            "conclusion": conclusion,
            "has_verified_evidence": has_verified,
            "total_score": round(score_info["total"], 4),
            "score_by_kind": {
                k: round(v, 4) for k, v in score_info["score_by_kind"].items()
            },
            "kind_source": score_info["kind_source"],
            "verified_count": score_info["verified_count"],
            "breakdown": breakdown_lines,
            "generated_at": _utc_now_iso(),
        }

    def render_delivery_report(self, *, include_pending: bool = False) -> str:
        """按模板骨架生成分级摘要文本（不含文件落盘）。"""
        snap = self.delivery_snapshot(include_pending=include_pending)
        lines: List[str] = []
        lines.append(f"任务：{snap['task_id']}")
        lines.append(f"交付结论：{snap['conclusion']}")
        if not snap["has_verified_evidence"]:
            lines.append("降格声明：无 VERIFIED 级证据，仅声明「已改」，不声明「已达标」。")
        lines.append(f"总记分：{snap['total_score']}")
        for kind, score in snap["score_by_kind"].items():
            lines.append(
                f"  - {kind}: {score} (来源: {snap['kind_source'].get(kind, 'default')})"
            )
        if snap["breakdown"]:
            lines.append("分项解释：")
            for item in snap["breakdown"]:
                lines.append(f"  - {item}")
        return "\n".join(lines)


def load_ledger(task_id: str, storage_path: Path) -> QCSignalLedger:
    """从磁盘恢复账本。"""
    ledger = QCSignalLedger(task_id=task_id, storage_path=storage_path)
    return ledger


__all__ = [
    "QCSignalLedger",
    "EvidenceRecord",
    "LedgerState",
    "load_ledger",
    "GRADE_SELF_TEST",
    "GRADE_UNVERIFIED",
    "GRADE_VERIFIED",
    "GRADE_AUDITED",
    "EVIDENCE_KIND_SELF",
    "EVIDENCE_KIND_RERUN",
    "EVIDENCE_KIND_AUDIT",
    "DEFAULT_WEIGHTS",
    "MIN_SAMPLES_FOR_DERIVED",
]