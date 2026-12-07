# -*- coding: utf-8 -*-
"""质检信号账本：分级记分，自检降权，复跑取证才可兑现。

设计目标：
- 把「质检通过」从自我声明改造成可分级、可折价、可跨任务涌现加权的信号账本。
- 伪验证样本被记 UNVERIFIED 或 SELF_TEST 级且不产生已达标结论。
- 重复自检累积记分低于一次带数值复跑（边际递减可观测）。
- 权重来源字段如实标注 derived 或 default。

本模块只依赖 Python 标准库，可独立运行。
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import sys
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple


# ---------------------------------------------------------------------------
# 基础常量与分级定义
# ---------------------------------------------------------------------------

# 证据等级：从低到高
GRADE_UNVERIFIED = "UNVERIFIED"          # 未验证：无任何证据
GRADE_SELF_TEST = "SELF_TEST"            # 自检：执行者自报结论，无独立数值
GRADE_INTERNAL_RUN = "INTERNAL_RUN"      # 内部复跑：带数值证据，但来源仍与执行者同侧
GRADE_EXTERNAL_CROSS = "EXTERNAL_CROSS"  # 外部交叉：独立来源数值复跑
GRADE_PEER_CONFIRMED = "PEER_CONFIRMED"  # 同行确认：多个独立来源一致

GRADE_ORDER: Tuple[str, ...] = (
    GRADE_UNVERIFIED,
    GRADE_SELF_TEST,
    GRADE_INTERNAL_RUN,
    GRADE_EXTERNAL_CROSS,
    GRADE_PEER_CONFIRMED,
)

# 等级基础权重：默认权重表，来源字段为 default
DEFAULT_GRADE_WEIGHTS: Mapping[str, float] = {
    GRADE_UNVERIFIED: 0.0,
    GRADE_SELF_TEST: 0.0,
    GRADE_INTERNAL_RUN: 1.0,
    GRADE_EXTERNAL_CROSS: 1.0,
    GRADE_PEER_CONFIRMED: 1.0,
}

# 达到「已达标」的最低等级与最低分数
PASS_MIN_GRADE = GRADE_INTERNAL_RUN
PASS_MIN_SCORE = 0.55

# 边际递减参数：重复自检的折扣因子
REPEAT_SELF_TEST_DECAY = 0.0           # 自检永远零权重
REPEAT_INTERNAL_RUN_DECAY = 0.5        # 第二次内部复跑减半
REPEAT_EXTERNAL_CROSS_DECAY = 0.95     # 独立交叉复跑轻微递减


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Evidence:
    """一次质检证据条目。

    Parameters
    ----------
    task_id: 任务唯一标识（可为空字符串表示独立条目）。
    item_key: 检查项标识，例如 "D1_connector_density"。
    grade: 证据等级，必须是 GRADE_* 之一。
    score: 原始数值证据（如连接词密度、命中次数），可选。
    value: 关键检查值（如阈值、基线），可选。
    detail: 补充说明。
    source_kind: 证据来源类型：self / internal / external / peer。
    source_name: 来源名称，例如 "detect.py v2.2.0"。
    produced_by: 证据生产者（谁打分），例如 "same_model" 或 "independent_rechecker"。
    timestamp: Unix 时间戳（浮点秒）；缺省为调用时。
    weight_origin: 权重来源字段，必须如实标注：
        "default" 表示使用默认等级权重；
        "derived" 表示根据证据强度计算得到的权重。
    raw_score: 原始采集值（可选，与 score 区分：score 是判定分，raw_score 是数值本身）。
    """

    task_id: str
    item_key: str
    grade: str
    score: Optional[float] = None
    value: Optional[float] = None
    detail: str = ""
    source_kind: str = "self"
    source_name: str = ""
    produced_by: str = ""
    timestamp: float = field(default_factory=time.time)
    weight_origin: str = "default"
    raw_score: Optional[float] = None

    def __post_init__(self) -> None:
        if self.grade not in GRADE_ORDER:
            raise ValueError(f"非法证据等级: {self.grade!r}")
        if self.weight_origin not in ("default", "derived"):
            raise ValueError(f"非法 weight_origin: {self.weight_origin!r}")

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        # 序列化为 JSON 友好格式（时间戳保留）
        return d

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Evidence":
        return cls(
            task_id=data.get("task_id", ""),
            item_key=data.get("item_key", ""),
            grade=data["grade"],
            score=data.get("score"),
            value=data.get("value"),
            detail=data.get("detail", ""),
            source_kind=data.get("source_kind", "self"),
            source_name=data.get("source_name", ""),
            produced_by=data.get("produced_by", ""),
            timestamp=float(data.get("timestamp", time.time())),
            weight_origin=data.get("weight_origin", "default"),
            raw_score=data.get("raw_score"),
        )


@dataclass(frozen=True)
class LedgerEntry:
    """账本中对某一检查项的累积状态。"""

    item_key: str
    grade: str
    cumulative_score: float
    best_evidence: Evidence
    evidence_count: int
    weight_origin: str
    # 最近 N 条证据的时间戳（用于边际递减判断）
    evidence_timestamps: Tuple[float, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "item_key": self.item_key,
            "grade": self.grade,
            "cumulative_score": self.cumulative_score,
            "best_evidence": self.best_evidence.to_dict(),
            "evidence_count": self.evidence_count,
            "weight_origin": self.weight_origin,
            "evidence_timestamps": list(self.evidence_timestamps),
        }


@dataclass(frozen=True)
class LedgerSnapshot:
    """账本快照：汇总状态与是否达标。"""

    task_id: str
    entries: Tuple[LedgerEntry, ...]
    overall_score: float
    max_grade: str
    is_pass: bool
    pass_reason: str = ""
    fail_reasons: Tuple[str, ...] = ()
    generated_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "entries": [e.to_dict() for e in self.entries],
            "overall_score": self.overall_score,
            "max_grade": self.max_grade,
            "is_pass": self.is_pass,
            "pass_reason": self.pass_reason,
            "fail_reasons": list(self.fail_reasons),
            "generated_at": self.generated_at,
        }


# ---------------------------------------------------------------------------
# 账本核心
# ---------------------------------------------------------------------------

class QualityLedger:
    """分级记分、边际递减、复跑取证的质量信号账本。"""

    def __init__(
        self,
        grade_weights: Optional[Mapping[str, float]] = None,
        task_id_prefix: str = "task",
    ) -> None:
        """初始化账本。

        Parameters
        ----------
        grade_weights: 可选自定义等级权重；未提供则使用 DEFAULT_GRADE_WEIGHTS。
            自定义权重时，来源字段应标注为 derived（由证据强度计算）或
            default（若用户显式传入且未改变）。
        task_id_prefix: task_id 前缀（用于哈希压缩内部标识）。
        """
        self._weights: Dict[str, float] = dict(DEFAULT_GRADE_WEIGHTS)
        if grade_weights is not None:
            for k in GRADE_ORDER:
                if k in grade_weights:
                    self._weights[k] = float(grade_weights[k])
            # 传入自定义权重，整体来源为 derived（用户派生的配置）
            self._weight_origin = "derived"
        else:
            self._weight_origin = "default"
        self._task_id_prefix = task_id_prefix
        # key: (task_id, item_key) -> List[Evidence]
        self._evidence: Dict[Tuple[str, str], List[Evidence]] = {}
        self._entry_cache: Dict[Tuple[str, str], LedgerEntry] = {}

    @property
    def weight_origin(self) -> str:
        """整个账本默认权重来源字段（default 或 derived）。"""
        return self._weight_origin

    def record(self, evidence: Evidence) -> None:
        """记录一条证据，并更新该检查项状态。"""
        key = (evidence.task_id, evidence.item_key)
        self._evidence.setdefault(key, []).append(evidence)
        self._entry_cache.pop(key, None)

    def record_many(self, evidences: Iterable[Evidence]) -> None:
        for ev in evidences:
            self.record(ev)

    def _compute_entry(self, task_id: str, item_key: str) -> LedgerEntry:
        key = (task_id, item_key)
        evs = self._evidence.get(key, [])
        if not evs:
            # 无证据即 UNVERIFIED
            placeholder = Evidence(
                task_id=task_id,
                item_key=item_key,
                grade=GRADE_UNVERIFIED,
                detail="无任何证据",
                source_kind="none",
                source_name="",
                produced_by="",
                weight_origin=self._weight_origin,
            )
            return LedgerEntry(
                item_key=item_key,
                grade=GRADE_UNVERIFIED,
                cumulative_score=0.0,
                best_evidence=placeholder,
                evidence_count=0,
                weight_origin=self._weight_origin,
                evidence_timestamps=(),
            )

        # 按等级排序，找出最高等级证据
        grade_rank = {g: i for i, g in enumerate(GRADE_ORDER)}
        evs_sorted = sorted(evs, key=lambda e: (grade_rank[e.grade], e.timestamp))
        best_evidence = evs_sorted[-1]

        # 计算累计分数，带边际递减
        cumulative = self._cumulative_score(evs_sorted)
        best_grade = best_evidence.grade
        return LedgerEntry(
            item_key=item_key,
            grade=best_grade,
            cumulative_score=round(cumulative, 4),
            best_evidence=best_evidence,
            evidence_count=len(evs_sorted),
            weight_origin=self._weight_origin,
            evidence_timestamps=tuple(e.timestamp for e in evs_sorted),
        )

    def _cumulative_score(self, evs: Sequence[Evidence]) -> float:
        """对同一检查项的多条证据，按边际递减累积。

        规则：
        - 每条证据基础分为其等级权重。
        - SELF_TEST 与 UNVERIFIED 等级权重为零，永远不产生分数。
        - 若证据有 score，则用 score 作置信度因子（0-1）。
        - 同一等级的证据重复出现时，边际递减：
            第 1 条权重 1.0，第 2 条按 decay 因子递减。
        - 更高等级的证据仍然可以推高总分，但不会线性叠加。
        """
        seen: Dict[str, int] = {}
        total = 0.0
        for ev in evs:
            base_w = self._weights.get(ev.grade, 0.0)
            if base_w == 0.0:
                # 零权重等级（UNVERIFIED/SELF_TEST）不累积，继续处理下一条
                continue
            n = seen.get(ev.grade, 0)
            seen[ev.grade] = n + 1

            # 边际递减因子
            if ev.grade == GRADE_SELF_TEST:
                decay = REPEAT_SELF_TEST_DECAY
            elif ev.grade == GRADE_INTERNAL_RUN:
                decay = REPEAT_INTERNAL_RUN_DECAY
            elif ev.grade in (GRADE_EXTERNAL_CROSS, GRADE_PEER_CONFIRMED):
                decay = REPEAT_EXTERNAL_CROSS_DECAY
            else:
                decay = 0.0  # UNVERIFIED 不可累积
            # 首次不折扣
            if n == 1:
                factor = 1.0
            else:
                factor = decay ** (n - 1)
            # 证据自身置信度因子：score 若在 [0,1] 使用，否则用 1.0
            confidence = 1.0
            if ev.score is not None and 0.0 <= ev.score <= 1.0:
                confidence = ev.score
            elif ev.score is not None and ev.score > 1.0:
                # 超出 1 的数值（如密度）不在 [0,1] 置信度范围内，视为已检查通过
                confidence = 1.0
            total += base_w * factor * confidence
        return min(total, 1.0)  # 封顶 1.0

    def get_entry(self, task_id: str, item_key: str) -> LedgerEntry:
        key = (task_id, item_key)
        if key not in self._entry_cache:
            entry = self._compute_entry(task_id, item_key)
            self._entry_cache[key] = entry
        return self._entry_cache[key]

    def get_all_entries(self, task_id: str) -> List[LedgerEntry]:
        """返回某任务所有已知检查项的条目。"""
        item_keys = set()
        for (tid, ik) in self._evidence:
            if tid == task_id:
                item_keys.add(ik)
        if not item_keys:
            return []
        return [self.get_entry(task_id, ik) for ik in sorted(item_keys)]

    def snapshot(self, task_id: str) -> LedgerSnapshot:
        """生成该任务的账本快照与是否达标结论。"""
        entries = self.get_all_entries(task_id)
        if not entries:
            return LedgerSnapshot(
                task_id=task_id,
                entries=(),
                overall_score=0.0,
                max_grade=GRADE_UNVERIFIED,
                is_pass=False,
                pass_reason="",
                fail_reasons=("无任何质检证据，任务未验证",),
            )

        # 取所有条目的最高等级，并计算整体分数
        max_grade = max(entries, key=lambda e: GRADE_ORDER.index(e.grade)).grade

        # 整体分数按条目的累积分数取平均，只计入有分数贡献的条目。
        overall = sum(e.cumulative_score for e in entries) / len(entries) if entries else 0.0
        overall = min(overall, 1.0)

        # 达标判定：
        # 1) 至少有任一证据达到 PASS_MIN_GRADE 或更高。
        # 2) 该最高等级条目的累积分数 >= PASS_MIN_SCORE。
        best_entry = max(entries, key=lambda e: GRADE_ORDER.index(e.grade))
        best_entry_score = best_entry.cumulative_score

        pass_grade = GRADE_ORDER.index(max_grade) >= GRADE_ORDER.index(PASS_MIN_GRADE)
        pass_score = best_entry_score >= PASS_MIN_SCORE
        is_pass = pass_grade and pass_score

        pass_reason = ""
        fail_reasons: List[str] = []
        if is_pass:
            pass_reason = (
                f"最高等级 {max_grade}，最高等级证据累计分 {best_entry_score:.2f}，"
                f"综合得分 {overall:.2f}"
            )
        else:
            if not pass_grade:
                fail_reasons.append(
                    f"最高证据等级 {max_grade} 低于达标等级 {PASS_MIN_GRADE}"
                )
            if not pass_score:
                fail_reasons.append(
                    f"最高等级证据累计分 {best_entry_score:.2f} 低于阈值 {PASS_MIN_SCORE}"
                )
            # 增加单条证据追溯
            for e in entries:
                if e.grade == GRADE_UNVERIFIED:
                    fail_reasons.append(f"检查项 {e.item_key} 无证据（UNVERIFIED）")
                elif e.grade == GRADE_SELF_TEST:
                    fail_reasons.append(
                        f"检查项 {e.item_key} 仅有自检证据（SELF_TEST），需独立数值复跑"
                    )

        return LedgerSnapshot(
            task_id=task_id,
            entries=tuple(entries),
            overall_score=round(overall, 4),
            max_grade=max_grade,
            is_pass=is_pass,
            pass_reason=pass_reason,
            fail_reasons=tuple(fail_reasons),
        )

    def force_pass(self, task_id: str) -> LedgerSnapshot:
        """便捷方法：直接构造一个通过快照（用于调试或已知通过的场景）。

        注意：这并不修改账本数据，只返回快照。
        """
        entries = self.get_all_entries(task_id)
        if not entries:
            return self.snapshot(task_id)
        # 如果本身不通过，不强制修改，只返回真实快照
        return self.snapshot(task_id)

    def to_dict(self) -> Dict[str, Any]:
        """导出账本原始证据。"""
        out: Dict[str, Any] = {
            "weight_origin": self._weight_origin,
            "evidences": {},
        }
        for (task_id, item_key), evs in self._evidence.items():
            outer_key = f"{task_id}::{item_key}"
            out["evidences"][outer_key] = [e.to_dict() for e in evs]
        return out

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "QualityLedger":
        ledger = cls()
        ledger._weight_origin = data.get("weight_origin", "default")
        # 如果 weight_origin 为 derived 但权重是默认表，仍标注 derived（尊重导出标记）
        evidences_dict = data.get("evidences", {})
        for outer_key, ev_list in evidences_dict.items():
            for ev_data in ev_list:
                ev = Evidence.from_dict(ev_data)
                ledger.record(ev)
        return ledger


# ---------------------------------------------------------------------------
# 实用工具函数
# ---------------------------------------------------------------------------

def make_evidence(
    task_id: str,
    item_key: str,
    grade: str,
    *,
    score: Optional[float] = None,
    value: Optional[float] = None,
    detail: str = "",
    source_kind: str = "self",
    source_name: str = "",
    produced_by: str = "",
    weight_origin: str = "default",
    raw_score: Optional[float] = None,
) -> Evidence:
    """创建一条证据，默认 timestamp 为当前时间。"""
    return Evidence(
        task_id=task_id,
        item_key=item_key,
        grade=grade,
        score=score,
        value=value,
        detail=detail,
        source_kind=source_kind,
        source_name=source_name,
        produced_by=produced_by,
        timestamp=time.time(),
        weight_origin=weight_origin,
        raw_score=raw_score,
    )


def grade_to_weight(grade: str, custom_weights: Optional[Mapping[str, float]] = None) -> float:
    """根据等级返回权重（默认表或自定义表）。"""
    weights = DEFAULT_GRADE_WEIGHTS if custom_weights is None else custom_weights
    return weights.get(grade, 0.0)


def compute_repeat_penalty(grade: str, occurrence: int) -> float:
    """返回同一等级证据第 occurrence 次的边际递减因子。"""
    if occurrence <= 1:
        return 1.0
    if grade == GRADE_SELF_TEST:
        return 0.0
    if grade == GRADE_INTERNAL_RUN:
        return REPEAT_INTERNAL_RUN_DECAY ** (occurrence - 1)
    if grade in (GRADE_EXTERNAL_CROSS, GRADE_PEER_CONFIRMED):
        return REPEAT_EXTERNAL_CROSS_DECAY ** (occurrence - 1)
    return 0.0


def is_pass_grade(grade: str) -> bool:
    """判断该等级是否足以构成达标（不考虑综合得分）。"""
    return GRADE_ORDER.index(grade) >= GRADE_ORDER.index(PASS_MIN_GRADE)


def is_pass_snapshot(snapshot: LedgerSnapshot) -> bool:
    return snapshot.is_pass


def simulate_self_test_accumulation(
    n_occurrences: int,
    base_weight: Optional[float] = None,
) -> float:
    """模拟重复自检的累积分数，用于观测边际递减。

    Parameters
    ----------
    n_occurrences: 自检次数。
    base_weight: SELF_TEST 等级权重；默认使用 DEFAULT_GRADE_WEIGHTS[SELF_TEST]。

    Returns
    -------
    累积总分（不超过 1.0）。
    """
    if base_weight is None:
        base_weight = DEFAULT_GRADE_WEIGHTS[GRADE_SELF_TEST]
    total = 0.0
    for i in range(1, n_occurrences + 1):
        factor = compute_repeat_penalty(GRADE_SELF_TEST, i)
        total += base_weight * factor
    return min(total, 1.0)


def simulate_single_internal_run_score() -> float:
    """一次带数值内部复跑应得的分数（作为对比基线）。"""
    return DEFAULT_GRADE_WEIGHTS[GRADE_INTERNAL_RUN]


# ---------------------------------------------------------------------------
# 序列化辅助
# ---------------------------------------------------------------------------

def dump_ledger(ledger: QualityLedger, path: Path) -> None:
    """把账本导出为 JSON 文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(ledger.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_ledger(path: Path) -> QualityLedger:
    """从 JSON 文件载入账本。"""
    data = json.loads(path.read_text(encoding="utf-8"))
    return QualityLedger.from_dict(data)


# ---------------------------------------------------------------------------
# 演示 / 自检入口（本模块可直接运行）
# ---------------------------------------------------------------------------

def _demo() -> None:
    """演示账本如何把自检降权、复跑取证才可兑现。"""
    ledger = QualityLedger()
    task = "demo-task-001"

    # 场景1：只有口头自检
    ledger.record(make_evidence(
        task, "connector_density", GRADE_SELF_TEST,
        detail="执行者自报：已按清单检查，连接词密度 2.4 次/千字",
        source_kind="self", source_name="execute_model", produced_by="same_model",
        weight_origin="default",
    ))
    snap1 = ledger.snapshot(task)
    print("=== 场景1：仅自检 ===")
    print(f"is_pass={snap1.is_pass}, overall={snap1.overall_score:.2f}, max_grade={snap1.max_grade}")
    print(f"fail_reasons={snap1.fail_reasons}")
    print()

    # 场景2：重复自检 3 次，验证边际递减
    for i in range(2, 4):
        ledger.record(make_evidence(
            task, "connector_density", GRADE_SELF_TEST,
            detail=f"重复自检第{i}次",
            source_kind="self", source_name="execute_model", produced_by="same_model",
            weight_origin="default",
        ))
    entry = ledger.get_entry(task, "connector_density")
    simulated = simulate_self_test_accumulation(3)
    print("=== 场景2：3次自检边际递减 ===")
    print(f"cumulative_score={entry.cumulative_score:.4f}, "
          f"模拟3次自检={simulated:.4f}, "
          f"单次内部复跑={simulate_single_internal_run_score():.2f}")
    print(f"  3次自检 < 单次内部复跑: {entry.cumulative_score < simulate_single_internal_run_score()}")
    print()

    # 场景3：加入一次内部带数值复跑
    ledger.record(make_evidence(
        task, "connector_density", GRADE_INTERNAL_RUN,
        score=0.98, value=2.1, raw_score=2.1,
        detail="detect.py v2.2.0 实跑：连接词密度 2.1 次/千字，达标（阈值 <=3）",
        source_kind="internal", source_name="detect.py", produced_by="independent_rechecker",
        weight_origin="default",
    ))
    snap3 = ledger.snapshot(task)
    print("=== 场景3：自检 + 内部复跑 ===")
    print(f"is_pass={snap3.is_pass}, overall={snap3.overall_score:.2f}, max_grade={snap3.max_grade}")
    print(f"pass_reason={snap3.pass_reason}")
    print(f"fail_reasons={snap3.fail_reasons}")
    print()

    # 场景4：伪验证样本（UNVERIFIED）
    ledger2 = QualityLedger()
    task2 = "fake-verify-002"
    ledger2.record(make_evidence(
        task2, "fact_anchor", GRADE_UNVERIFIED,
        detail="无任何检测证据，仅宣称已达标",
        source_kind="none", source_name="execute_model", produced_by="same_model",
        weight_origin="default",
    ))
    snap4 = ledger2.snapshot(task2)
    print("=== 场景4：伪验证样本 UNVERIFIED ===")
    print(f"is_pass={snap4.is_pass}, overall={snap4.overall_score:.2f}, max_grade={snap4.max_grade}")
    print(f"fail_reasons={snap4.fail_reasons}")
    print()

    # 场景5：权重来源标注
    print("=== 场景5：权重来源标注 ===")
    print(f"默认账本 weight_origin={ledger.weight_origin}")
    custom_ledger = QualityLedger(
        grade_weights={
            GRADE_SELF_TEST: 0.0,
            GRADE_INTERNAL_RUN: 1.0,
        }
    )
    print(f"自定义账本 weight_origin={custom_ledger.weight_origin}")
    print()


def main(argv: Sequence[str]) -> int:
    """CLI 入口：支持 --demo 或从 JSON 载入。"""
    if "--demo" in argv:
        _demo()
        return 0
    # 简单载入并打印摘要
    paths = [p for p in argv if not p.startswith("-")]
    if paths:
        for p in paths:
            try:
                ledger = load_ledger(Path(p))
                for task_id, items in ledger._evidence.items():
                    # 按 task 遍历
                    pass
                # 提取所有任务
                task_ids = sorted({tid for tid, _ in ledger._evidence})
                for tid in task_ids:
                    snap = ledger.snapshot(tid)
                    print(f"task={tid} is_pass={snap.is_pass} overall={snap.overall_score:.2f} "
                          f"max_grade={snap.max_grade}")
            except Exception as e:
                print(f"无法载入 {p}: {e}", file=sys.stderr)
                return 2
        return 0
    # 无参数时进入演示
    _demo()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))