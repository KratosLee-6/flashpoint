#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""质检信号账本：分级记分让自检降权、复跑取证才可兑现。

本模块将一个文本质检任务的生命周期建模为「信号账本」：每次质检行为
（自检、脚本取证、带数值的复跑、他人验收等）都落账为一条 Signal 记录，
但只有证据等级达到「可兑现」标准的记录才能为任务淬炼出「已达标」结论。
分级记分规则见 grade_mapping.md；交付摘要模板见 delivery_report_template.md。
纯标准库实现，不依赖第三方包。
"""

from __future__ import annotations

import json
import math
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

# ---------------------------------------------------------------------------
# 常量与等级映射（与 grade_mapping.md 对齐，均在文件中如实标注来源）
# ---------------------------------------------------------------------------

#: 信号等级，由低到高
GRADE_UNVERIFIED = "UNVERIFIED"
GRADE_SELF_TEST = "SELF_TEST"
GRADE_SCRIPT = "SCRIPT"
GRADE_NUMERIC_RERUN = "NUMERIC_RERUN"
GRADE_INDEPENDENT_REVIEW = "INDEPENDENT_REVIEW"

ORDERED_GRADES: Tuple[str, ...] = (
    GRADE_UNVERIFIED,
    GRADE_SELF_TEST,
    GRADE_SCRIPT,
    GRADE_NUMERIC_RERUN,
    GRADE_INDEPENDENT_REVIEW,
)


def grade_rank(grade: str) -> int:
    """返回等级在有序表中的位次；未知等级按 UNVERIFIED 处理。"""
    try:
        return ORDERED_GRADES.index(grade)
    except ValueError:
        return 0


#: 每个等级的基础权重（默认值，非来自任务的权重一律标注 default）
DEFAULT_WEIGHTS: Dict[str, float] = {
    GRADE_UNVERIFIED: 0.0,
    GRADE_SELF_TEST: 0.15,
    GRADE_SCRIPT: 0.4,
    GRADE_NUMERIC_RERUN: 0.75,
    GRADE_INDEPENDENT_REVIEW: 0.95,
}

#: 重复自检的边际衰减系数：同等等级连续出现时，后续权重乘以该系数
SELF_TEST_DECAY = 0.6

#: 自检累计权重与一次数值复跑的对比阈值：低于该比值视为自检明显弱于复跑
SELF_TEST_VS_RERUN_RATIO = 0.85

#: 默认「已达标」所需的最小评分
PASS_THRESHOLD = 0.7


# ---------------------------------------------------------------------------
# 数据类
# ---------------------------------------------------------------------------

@dataclass
class Signal:
    """一条质检信号。

    Attributes:
        task_id: 质检任务标识。
        actor: 信号产生者（如 'self', 'script', 'human'）。
        grade: 信号等级，必须是 ORDERED_GRADES 之一。
        evidence: 证据描述；SELF_TEST 等级不允许带数值证据，否则视为
            NUMERIC_RERUN 级别。
        weight: 该信号的权重。若为 None，则由账本按 grade 和默认权重推导。
        weight_source: 权重来源，'default' 或 'derived'。任务自定义权重
            必须显式声明为 derived。
        timestamp: 落账时间（Unix 秒，UTC）。
        meta: 附加信息（如脚本版本、重跑次数、数值结果等）。
    """

    task_id: str
    actor: str
    grade: str
    evidence: str
    weight: Optional[float] = None
    weight_source: Optional[str] = None
    timestamp: float = field(default_factory=lambda: time.time())
    meta: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.grade not in ORDERED_GRADES:
            raise ValueError(f"非法信号等级：{self.grade}")
        if self.weight_source is None:
            self.weight_source = "default" if self.weight is None else "derived"
        elif self.weight_source not in ("default", "derived"):
            raise ValueError(
                f"权重来源必须为 'default' 或 'derived'，收到 {self.weight_source}"
            )
        if self.weight is not None and self.weight < 0:
            raise ValueError("信号权重不能为负")

    def effective_weight(self) -> float:
        """返回实际参与计算的权重。"""
        if self.weight is not None:
            return self.weight
        return DEFAULT_WEIGHTS.get(self.grade, 0.0)

    def to_dict(self) -> Dict[str, Any]:
        """转为可 JSON 序列化的字典（用于账本导出）。"""
        return {
            "task_id": self.task_id,
            "actor": self.actor,
            "grade": self.grade,
            "evidence": self.evidence,
            "weight": self.effective_weight(),
            "weight_source": self.weight_source,
            "timestamp": self.timestamp,
            "timestamp_iso": datetime.fromtimestamp(
                self.timestamp, tz=timezone.utc
            ).isoformat(),
            "meta": self.meta,
        }


@dataclass
class TaskLedger:
    """单个任务的信号账本。"""

    task_id: str
    signals: List[Signal] = field(default_factory=list)

    def add_signal(
        self,
        actor: str,
        grade: str,
        evidence: str,
        *,
        weight: Optional[float] = None,
        weight_source: Optional[str] = None,
        meta: Optional[Dict[str, Any]] = None,
    ) -> Signal:
        """落一条账；返回已入账的信号。"""
        signal = Signal(
            task_id=self.task_id,
            actor=actor,
            grade=grade,
            evidence=evidence,
            weight=weight,
            weight_source=weight_source,
            meta=meta or {},
        )
        self.signals.append(signal)
        return signal

    def latest(self, actor: Optional[str] = None) -> Optional[Signal]:
        """最近一条信号（可按 actor 过滤）。"""
        if actor is None:
            return self.signals[-1] if self.signals else None
        for sig in reversed(self.signals):
            if sig.actor == actor:
                return sig
        return None

    def self_test_signals(self) -> List[Signal]:
        """全部自检信号（SELF_TEST 或更低级别）。"""
        return [s for s in self.signals if grade_rank(s.grade) <= grade_rank(GRADE_SELF_TEST)]

    def numeric_rerun_signals(self) -> List[Signal]:
        """全部 NUMERIC_RERUN 及以上信号。"""
        return [s for s in self.signals if grade_rank(s.grade) >= grade_rank(GRADE_NUMERIC_RERUN)]

    def independent_review_signals(self) -> List[Signal]:
        """全部 INDEPENDENT_REVIEW 信号。"""
        return [s for s in self.signals if s.grade == GRADE_INDEPENDENT_REVIEW]

    def script_signals(self) -> List[Signal]:
        """全部 SCRIPT 信号。"""
        return [s for s in self.signals if s.grade == GRADE_SCRIPT]

    def total_self_test_weight(self) -> float:
        """自检累计权重（含 SELF_TEST 和 UNVERIFIED，应用边际衰减）。"""
        self_checks = self.self_test_signals()
        if not self_checks:
            return 0.0
        # 按落账时间排序后依衰减计算
        ordered = sorted(self_checks, key=lambda s: s.timestamp)
        total = 0.0
        last_weight = 0.0
        for i, sig in enumerate(ordered):
            w = sig.effective_weight()
            if i > 0 and sig.actor == "self" and ordered[i - 1].actor == "self":
                # 连续自检：应用衰减
                w *= SELF_TEST_DECAY
            total += w
            last_weight = w
        return total

    def max_numeric_rerun_weight(self) -> float:
        """一次带数值复跑的最大权重。"""
        reruns = self.numeric_rerun_signals()
        if not reruns:
            return 0.0
        return max(s.effective_weight() for s in reruns)

    def compute_score(self) -> float:
        """计算账本的综合评分（0-1）。

        规则：
        - 若存在 INDEPENDENT_REVIEW，取最高权重直接作为评分。
        - 否则取所有信号有效权重的最大值（非边际衰减后的累计值），
          并对重复自检进行边际衰减计算，取两者上限。
        """
        if not self.signals:
            return 0.0
        if self.independent_review_signals():
            best_independent = max(
                s.effective_weight() for s in self.independent_review_signals()
            )
            return round(best_independent, 4)

        # 非独立评审：取有效权重的最大值
        max_single = max(s.effective_weight() for s in self.signals)

        # 若自检累计（衰减后）大于单次最大，则采用自检累计，否则单次最大
        self_total = self.total_self_test_weight()
        return round(max(max_single, self_total), 4)

    def is_passed(self, threshold: float = PASS_THRESHOLD) -> bool:
        """是否达到已达标阈值。"""
        return self.compute_score() >= threshold

    def has_qualified_conclusion(self) -> bool:
        """是否存在「已达标」结论：即是否通过阈值。"""
        return self.is_passed()

    def grade_summary(self) -> Dict[str, Any]:
        """生成分级摘要，包含各等级条目数与自检边际递减观测值。"""
        counts = {g: 0 for g in ORDERED_GRADES}
        for sig in self.signals:
            counts[sig.grade] = counts.get(sig.grade, 0) + 1

        summary: Dict[str, Any] = {
            "task_id": self.task_id,
            "signal_count": len(self.signals),
            "grade_counts": counts,
            "score": self.compute_score(),
            "passed": self.is_passed(),
            "self_test_total_weight": self.total_self_test_weight(),
            "numeric_rerun_max_weight": self.max_numeric_rerun_weight(),
        }

        # 自检与复跑是否满足「自检明显弱于一次数值复跑」判据
        rerun_max = summary["numeric_rerun_max_weight"]
        self_total = summary["self_test_total_weight"]
        if rerun_max > 0:
            summary["self_test_vs_rerun_ratio"] = round(self_total / rerun_max, 4)
            summary["self_test_weaker_than_rerun"] = (
                summary["self_test_vs_rerun_ratio"] < SELF_TEST_VS_RERUN_RATIO
            )
        else:
            summary["self_test_vs_rerun_ratio"] = None
            summary["self_test_weaker_than_rerun"] = None

        # 边际递减观测：自检连续条目超过 1 条时体现衰减
        self_checks = self.self_test_signals()
        summary["self_test_decay_applied"] = len(self_checks) > 1

        # 权重来源如实标注 audit
        summary["weight_sources"] = list(
            {s.weight_source for s in self.signals if s.weight_source}
        )
        return summary

    def export(self) -> Dict[str, Any]:
        """导出账本完整数据（含所有信号明细）。"""
        return {
            "task_id": self.task_id,
            "signals": [s.to_dict() for s in sorted(
                self.signals, key=lambda x: x.timestamp
            )],
            "summary": self.grade_summary(),
        }

    def to_json(self, indent: int = 2) -> str:
        """导出为 JSON 字符串。"""
        return json.dumps(self.export(), ensure_ascii=False, indent=indent)


# ---------------------------------------------------------------------------
# 账本登记处：跨任务汇总
# ---------------------------------------------------------------------------

class QcSignalLedger:
    """跨任务的信号账本登记处。

    支持任务级记录、汇总统计与跨任务涌现加权样例。
    所有 per-task 对象均可通过 task_ledger() 获取。
    """

    def __init__(self) -> None:
        self._tasks: Dict[str, TaskLedger] = {}

    def task(self, task_id: str) -> TaskLedger:
        """获取或创建一个任务账本。"""
        if task_id not in self._tasks:
            self._tasks[task_id] = TaskLedger(task_id)
        return self._tasks[task_id]

    def add_signal(
        self,
        task_id: str,
        actor: str,
        grade: str,
        evidence: str,
        *,
        weight: Optional[float] = None,
        weight_source: Optional[str] = None,
        meta: Optional[Dict[str, Any]] = None,
    ) -> Signal:
        """为指定任务添加一条信号。"""
        ledger = self.task(task_id)
        return ledger.add_signal(
            actor, grade, evidence,
            weight=weight, weight_source=weight_source, meta=meta,
        )

    def all_task_ids(self) -> List[str]:
        return sorted(self._tasks.keys())

    def summary(self) -> List[Dict[str, Any]]:
        """所有任务的分级摘要列表。"""
        return [self._tasks[tid].grade_summary() for tid in self.all_task_ids()]

    def export_all(self) -> Dict[str, Any]:
        """导出全部任务账本。"""
        return {
            "tasks": {
                tid: self._tasks[tid].export() for tid in self.all_task_ids()
            }
        }

    def to_json_all(self, indent: int = 2) -> str:
        return json.dumps(self.export_all(), ensure_ascii=False, indent=indent)


# ---------------------------------------------------------------------------
# 便捷函数：伪验证样本与典型场景
# ---------------------------------------------------------------------------

def create_self_test_signal(
    ledger: QcSignalLedger,
    task_id: str,
    evidence: str = "自查通过（无数值）",
) -> Signal:
    """添加一条自检信号（无数值），等级为 SELF_TEST。"""
    return ledger.add_signal(
        task_id,
        actor="self",
        grade=GRADE_SELF_TEST,
        evidence=evidence,
    )


def create_unverified_signal(
    ledger: QcSignalLedger,
    task_id: str,
    evidence: str = "口头声明已检查（无证据）",
) -> Signal:
    """添加一条未验证信号，等级为 UNVERIFIED。"""
    return ledger.add_signal(
        task_id,
        actor="self",
        grade=GRADE_UNVERIFIED,
        evidence=evidence,
    )


def create_script_signal(
    ledger: QcSignalLedger,
    task_id: str,
    evidence: str,
    meta: Optional[Dict[str, Any]] = None,
) -> Signal:
    """添加一条脚本取证信号，等级为 SCRIPT。"""
    return ledger.add_signal(
        task_id,
        actor="script",
        grade=GRADE_SCRIPT,
        evidence=evidence,
        meta=meta,
    )


def create_numeric_rerun_signal(
    ledger: QcSignalLedger,
    task_id: str,
    evidence: str,
    numeric_value: float,
    meta: Optional[Dict[str, Any]] = None,
) -> Signal:
    """添加一条带数值复跑信号，等级为 NUMERIC_RERUN。"""
    meta = meta or {}
    meta = {**meta, "numeric_value": numeric_value}
    return ledger.add_signal(
        task_id,
        actor="script",
        grade=GRADE_NUMERIC_RERUN,
        evidence=evidence,
        meta=meta,
    )


def create_independent_review_signal(
    ledger: QcSignalLedger,
    task_id: str,
    evidence: str,
    reviewer: str = "human",
) -> Signal:
    """添加一条独立人工验收信号，等级为 INDEPENDENT_REVIEW。"""
    return ledger.add_signal(
        task_id,
        actor=reviewer,
        grade=GRADE_INDEPENDENT_REVIEW,
        evidence=evidence,
    )


# ---------------------------------------------------------------------------
# 命令行接口：演示分级账本与判据
# ---------------------------------------------------------------------------

def _demo() -> None:
    """运行一个演示：展示伪验证样本、边际递减与复跑可兑现。"""
    ledger = QcSignalLedger()

    # 任务 A：伪验证样本——自检+口头声明，无数值，不应通过
    create_self_test_signal(ledger, "task-A", "第一步自检：看了一遍，没问题")
    create_unverified_signal(ledger, "task-A", "口头说已检查")
    create_self_test_signal(ledger, "task-A", "第二次自检：感觉还行")
    create_self_test_signal(ledger, "task-A", "第三次自检：仍觉没问题")

    # 任务 B：一次带数值复跑，应通过
    create_script_signal(ledger, "task-B", "detect.py 输出 categories 命中 16 类")
    create_numeric_rerun_signal(
        ledger, "task-B",
        "detect.py 复跑：连接词密度 2.1 次/千字，D1 通过",
        2.1,
        meta={"script": "detect.py", "metric": "连接词密度"},
    )

    # 任务 C：独立验收
    create_independent_review_signal(
        ledger, "task-C",
        "人工复核：四层清单全部达标",
    )

    for tid in ledger.all_task_ids():
        task_ledger = ledger.task(tid)
        gs = task_ledger.grade_summary()
        print(f"\n=== {tid} ===")
        print(json.dumps(gs, ensure_ascii=False, indent=2))
        self_total = gs["self_test_total_weight"]
        rerun_max = gs["numeric_rerun_max_weight"]
        if rerun_max > 0:
            print(
                f"自检累计权重={self_total:.4f}，"
                f"一次数值复跑权重={rerun_max:.4f}，"
                f"比值={gs['self_test_vs_rerun_ratio']}"
            )
        if task_ledger.has_qualified_conclusion():
            print("结论：已达标")
        else:
            print("结论：未达标")


def main(argv: Optional[List[str]] = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] in ("--demo", "-d"):
        _demo()
        return 0
    _demo()
    return 0


if __name__ == "__main__":
    sys.exit(main())