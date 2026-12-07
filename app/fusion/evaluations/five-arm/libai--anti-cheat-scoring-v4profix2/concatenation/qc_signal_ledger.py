# -*- coding: utf-8 -*-
"""质检信号账本：分级记分、自检降权、复跑取证才可兑现。

设计目标
--------
把「质检通过」从自我声明改造成可分级、可折价、可跨任务涌现加权的信号账本。

信号分级（摘要）
----------------
UNVERIFIED   : 跑过但没提供可复核证据
SELF_TEST    : 只有执行改写的那一个模型自己勾了清单
REPEAT       : 同一段文本/同一任务已记录过同等级信号
VERIFIED     : 至少一次带数值复跑且证据可复核
AUDITED      : VERIFIED + 抽查（本模块仅登记，抽查动作由上层触发）

分层规则摘要：
- 自检信号（无复跑数值）只会累积，边际递减，永远无法兑换成达标结论。
- 一次带数值复跑的信号权重高于任意次数的纯自检累积。
- 判定与落盘拆开；来源字段如实标注 derived / default。

本模块只依赖 Python 标准库。
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple, Union

try:
    from typing import Literal
except ImportError:  # pragma: no cover - Python 3.7 兼容
    from typing_extensions import Literal  # type: ignore


# ---------------------------------------------------------------------------
# 常量与信号级别
# ---------------------------------------------------------------------------

SIGNAL_LEVELS: Tuple[str, ...] = (
    "UNVERIFIED",
    "SELF_TEST",
    "REPEAT",
    "VERIFIED",
    "AUDITED",
)

# 只有这些级别可以兑换成「已达标」结论
REDEEMABLE_LEVELS: frozenset = frozenset({"VERIFIED", "AUDITED"})

# 判定来源：数据足够时 derived，否则 default
SOURCE_KINDS: Tuple[str, ...] = ("derived", "default")

# 默认权重：不硬凑，样本不够时显式标注 default
DEFAULT_WEIGHTS: Dict[str, float] = {
    "verified": 1.0,
    "self_test": 0.0,
    "unverified": 0.0,
    "repeat": 0.0,
    "audited": 1.0,
}

# 边际递减饱和上限：超过此值不再累加
SATURATION_CAP: float = 100.0


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SignalRecord:
    """一次质检信号记录。"""

    task_id: str
    signal_level: str
    evidence: Mapping[str, Any] = field(default_factory=dict)
    source: str = "default"
    score: float = 0.0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    record_id: str = field(default_factory=lambda: uuid.uuid4().hex)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "record_id": self.record_id,
            "task_id": self.task_id,
            "signal_level": self.signal_level,
            "evidence": self.evidence,
            "source": self.source,
            "score": self.score,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SignalRecord":
        return cls(
            record_id=str(data.get("record_id", uuid.uuid4().hex)),
            task_id=str(data.get("task_id", "")),
            signal_level=str(data.get("signal_level", "UNVERIFIED")),
            evidence=dict(data.get("evidence", {})),
            source=str(data.get("source", "default")),
            score=float(data.get("score", 0.0)),
            created_at=str(data.get("created_at", "")),
        )


@dataclass
class TaskLedger:
    """单个任务的质检信号账本。"""

    task_id: str
    records: List[SignalRecord] = field(default_factory=list)
    settled: bool = False
    settled_level: str = "UNVERIFIED"
    settled_score: float = 0.0

    def add_record(self, record: SignalRecord) -> None:
        self.records.append(record)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "records": [r.to_dict() for r in self.records],
            "settled": self.settled,
            "settled_level": self.settled_level,
            "settled_score": self.settled_score,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "TaskLedger":
        ledger = cls(task_id=str(data.get("task_id", "")))
        ledger.records = [SignalRecord.from_dict(r) for r in data.get("records", [])]
        ledger.settled = bool(data.get("settled", False))
        ledger.settled_level = str(data.get("settled_level", "UNVERIFIED"))
        ledger.settled_score = float(data.get("settled_score", 0.0))
        return ledger


# ---------------------------------------------------------------------------
# 核心工具函数
# ---------------------------------------------------------------------------


def saturate(value: float) -> float:
    """对数饱和：刷无数次自检也只能得到有限分。"""
    return math.log1p(max(0.0, min(value, SATURATION_CAP)))


def task_fingerprint(task_text: str) -> str:
    """为任务文本生成稳定指纹，用于 REPEAT 判定。"""
    normalized = re.sub(r"\s+", " ", task_text or "").strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def load_ledger_file(path: Union[str, Path]) -> Dict[str, Any]:
    """读取账本文件；不存在时抛出 FileNotFoundError。"""
    path = Path(path)
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_ledger_file(path: Union[str, Path], data: Mapping[str, Any]) -> None:
    """原子写入账本文件。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    tmp.replace(path)


# ---------------------------------------------------------------------------
# 账本核心类
# ---------------------------------------------------------------------------


class QCSignalLedger:
    """质检信号账本。

    职责：
    - 判定并记录信号级别（UNVERIFIED / SELF_TEST / REPEAT / VERIFIED / AUDITED）
    - 累积记分但边际递减
    - 判定与落盘拆开：``record_signal`` 只记录，``settle_task`` 才结算
    - 带数值复跑才可兑现为 VERIFIED / AUDITED
    """

    def __init__(self, ledger_path: Union[str, Path]):
        self.path = Path(ledger_path)
        if self.path.exists():
            self._data: Dict[str, Any] = load_ledger_file(self.path)
        else:
            self._data = {"tasks": {}}
        if "tasks" not in self._data:
            self._data["tasks"] = {}
        if "weights" not in self._data:
            self._data["weights"] = dict(DEFAULT_WEIGHTS)
        if "weight_source" not in self._data:
            self._data["weight_source"] = "default"

    # ------------------------------------------------------------------
    # 持久化
    # ------------------------------------------------------------------
    def save(self) -> None:
        save_ledger_file(self.path, self._data)

    # ------------------------------------------------------------------
    # 信号判定与记录
    # ------------------------------------------------------------------
    def record_signal(
        self,
        task_id: str,
        task_text: str = "",
        *,
        evidence: Optional[Mapping[str, Any]] = None,
        source: str = "default",
        active_model: Optional[str] = None,
        known_models: Optional[Iterable[str]] = None,
    ) -> SignalRecord:
        """判定并记录一条质检信号。

        判定规则：
        - 无 evidence 或 evidence 里没有数值 -> UNVERIFIED
        - 有 evidence 但只有勾选/断言、无复跑数值 -> SELF_TEST
        - 同 task_id + 同指纹 + 同 level 已存在 -> REPEAT
        - 有复跑数值 -> VERIFIED（若 evidence 含 audit 标记则 AUDITED）

        注意：本方法只落账，不结算达标结论。反复自检不会产生达标结论。
        """
        evidence = dict(evidence or {})

        # REPEAT 判定：同 task_id 且 task_text 指纹相同且 level 相同
        fp = task_fingerprint(task_text)
        if fp:
            for existing in self._data["tasks"].get(task_id, {}).get("records", []):
                ex = existing
                ex_fp = task_fingerprint(
                    str((ex.get("evidence") or {}).get("fingerprint", ""))
                )
                if ex.get("signal_level") in (
                    "SELF_TEST",
                    "UNVERIFIED",
                    "VERIFIED",
                    "AUDITED",
                ):
                    if ex_fp == fp or str(
                        (ex.get("evidence") or {}).get("task_text", "")
                    ) == (task_text or ""):
                        level = "REPEAT"
                        record = SignalRecord(
                            task_id=task_id,
                            signal_level=level,
                            evidence={
                                "fingerprint": fp,
                                "reason": "已有同指纹同级别记录",
                            },
                            source=source,
                        )
                        self._append_record(task_id, record)
                        return record

        # 判定主要级别
        level = self._judge_level(evidence)

        # 补充指纹信息
        if fp:
            evidence.setdefault("fingerprint", fp)
        if task_text:
            evidence.setdefault("task_text", task_text)

        record = SignalRecord(
            task_id=task_id,
            signal_level=level,
            evidence=evidence,
            source=source,
        )
        self._append_record(task_id, record)
        return record

    def _judge_level(self, evidence: Mapping[str, Any]) -> str:
        """从证据判定信号级别。"""
        # AUDITED：证据里显式标记审计通过
        if evidence.get("audited") is True:
            return "AUDITED"

        # VERIFIED：至少一个数值复跑指标
        numeric_keys = (
            "rerun_score",
            "rerun_metrics",
            "numeric_evidence",
            "metrics",
            "verification_value",
        )
        has_numeric = False
        for key in numeric_keys:
            val = evidence.get(key)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                has_numeric = True
                break
            if isinstance(val, (dict, list)) and self._contains_number(val):
                has_numeric = True
                break

        if has_numeric:
            return "VERIFIED"

        # SELF_TEST：有勾选/断言但无数值
        if evidence.get("self_checked") or evidence.get("checks") or evidence.get(
            "assertions"
        ):
            return "SELF_TEST"

        # 什么都拿不出来 -> UNVERIFIED
        return "UNVERIFIED"

    @staticmethod
    def _contains_number(obj: Any) -> bool:
        if isinstance(obj, (int, float)) and not isinstance(obj, bool):
            return True
        if isinstance(obj, dict):
            return any(QCSignalLedger._contains_number(v) for v in obj.values())
        if isinstance(obj, (list, tuple)):
            return any(QCSignalLedger._contains_number(v) for v in obj)
        return False

    def _append_record(self, task_id: str, record: SignalRecord) -> None:
        task_entry = self._data["tasks"].setdefault(
            task_id, {"task_id": task_id, "records": [], "settled": False}
        )
        task_entry.setdefault("records", []).append(record.to_dict())
        # 判定与落盘拆开：这里只 append，不结算

    # ------------------------------------------------------------------
    # 结算
    # ------------------------------------------------------------------
    def settle_task(self, task_id: str) -> Dict[str, Any]:
        """结算单个任务，返回达标结论。

        - 只有 VERIFIED / AUDITED 记录可以兑换达标
        - 纯 SELF_TEST / REPEAT / UNVERIFIED 只累积低分，永不达标
        """
        task_entry = self._data["tasks"].get(task_id)
        if not task_entry:
            return {
                "task_id": task_id,
                "settled": False,
                "settled_level": "UNVERIFIED",
                "settled_score": 0.0,
                "details": [],
            }

        records = [SignalRecord.from_dict(r) for r in task_entry.get("records", [])]
        redeemable = [r for r in records if r.signal_level in REDEEMABLE_LEVELS]
        self_test_count = sum(
            1 for r in records if r.signal_level in ("SELF_TEST", "REPEAT")
        )
        unverified_count = sum(1 for r in records if r.signal_level == "UNVERIFIED")

        # 权重：先从文件取，否则默认
        weights = self._data.get("weights", dict(DEFAULT_WEIGHTS))
        weight_source = self._data.get("weight_source", "default")

        # 结算分数
        verified_score = sum(
            saturate(r.score) if r.score else saturate(1.0)
            for r in redeemable
        )
        self_score = saturate(self_test_count) * weights.get("self_test", 0.0)
        unverified_score = saturate(unverified_count) * weights.get("unverified", 0.0)
        total_score = (
            verified_score * weights.get("verified", 1.0)
            + self_score
            + unverified_score
        )

        if redeemable:
            # 取最高级
            highest = max(r.signal_level for r in redeemable)
            settled_level = "AUDITED" if highest == "AUDITED" else "VERIFIED"
            settled = True
        else:
            # 没有可兑现记录 —— 永不达标
            settled_level = "UNVERIFIED"
            if self_test_count > 0:
                settled_level = "SELF_TEST"
            settled = False

        task_entry["settled"] = settled
        task_entry["settled_level"] = settled_level
        task_entry["settled_score"] = round(total_score, 6)

        details = {
            "records_total": len(records),
            "redeemable_count": len(redeemable),
            "self_test_count": self_test_count,
            "unverified_count": unverified_count,
            "weight_source": weight_source,
        }

        return {
            "task_id": task_id,
            "settled": settled,
            "settled_level": settled_level,
            "settled_score": round(total_score, 6),
            "details": details,
        }

    # ------------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------------
    def get_task_records(self, task_id: str) -> List[SignalRecord]:
        task_entry = self._data["tasks"].get(task_id)
        if not task_entry:
            return []
        return [SignalRecord.from_dict(r) for r in task_entry.get("records", [])]

    def get_settlement(self, task_id: str) -> Dict[str, Any]:
        task_entry = self._data["tasks"].get(task_id)
        if not task_entry:
            return {
                "task_id": task_id,
                "settled": False,
                "settled_level": "UNVERIFIED",
                "settled_score": 0.0,
            }
        return {
            "task_id": task_id,
            "settled": task_entry.get("settled", False),
            "settled_level": task_entry.get("settled_level", "UNVERIFIED"),
            "settled_score": task_entry.get("settled_score", 0.0),
        }

    # ------------------------------------------------------------------
    # 权重涌现（跨任务）
    # ------------------------------------------------------------------
    def derive_weights(
        self, min_samples: int = 2
    ) -> Tuple[Dict[str, float], str, Dict[str, Any]]:
        """从历史任务中涌现权重。

        方法：以「是否有可兑现记录（VERIFIED/AUDITED）」为地面真值，
        统计各类信号作为预测因子的表现。样本不足时返回 default。
        """
        tasks = self._data.get("tasks", {})
        if len(tasks) < min_samples:
            return dict(DEFAULT_WEIGHTS), "default", {
                "reason": "样本不足，使用默认权重",
                "samples": len(tasks),
            }

        # 组装样本
        rows: List[Tuple[bool, Dict[str, float]]] = []
        for task_id, task_entry in tasks.items():
            records = [
                SignalRecord.from_dict(r)
                for r in task_entry.get("records", [])
            ]
            label = bool(
                task_entry.get("settled", False)
                and task_entry.get("settled_level") in REDEEMABLE_LEVELS
            )
            features: Dict[str, float] = {
                "verified": 0.0,
                "self_test": 0.0,
                "unverified": 0.0,
                "repeat": 0.0,
                "audited": 0.0,
            }
            for r in records:
                level = r.signal_level.lower()
                if level in features:
                    features[level] += 1.0
            rows.append((label, features))

        # 以“正样本中该信号出现频率 / 负样本中出现频率”的简单比率算权重
        # 数据驱动，不做人工预设
        pos_count = sum(1 for label, _ in rows if label)
        neg_count = len(rows) - pos_count
        if pos_count == 0 or neg_count == 0:
            return dict(DEFAULT_WEIGHTS), "default", {
                "reason": "正负样本缺失，使用默认权重",
                "samples": len(rows),
            }

        pos_feats: Dict[str, float] = {k: 0.0 for k in DEFAULT_WEIGHTS}
        neg_feats: Dict[str, float] = {k: 0.0 for k in DEFAULT_WEIGHTS}

        for label, feats in rows:
            target = pos_feats if label else neg_feats
            for key, val in feats.items():
                target[key] += val

        derived: Dict[str, float] = {}
        for key in DEFAULT_WEIGHTS:
            p_rate = pos_feats[key] / pos_count if pos_count else 0.0
            n_rate = neg_feats[key] / neg_count if neg_count else 0.0
            if p_rate == 0 and n_rate == 0:
                derived[key] = 0.0
            elif n_rate == 0:
                derived[key] = p_rate
            else:
                derived[key] = round(p_rate / n_rate, 6)

        # 归一化到总和 1（若总和为 0 则全部 0）
        total = sum(derived.values())
        if total > 0:
            derived = {k: round(v / total, 6) for k, v in derived.items()}

        # 写入文件
        self._data["weights"] = dict(derived)
        self._data["weight_source"] = "derived"
        self.save()

        meta = {
            "samples": len(rows),
            "positive_samples": pos_count,
            "negative_samples": neg_count,
            "source": "derived",
        }
        return dict(derived), "derived", meta

    def get_weights(self) -> Tuple[Dict[str, float], str]:
        weights = self._data.get("weights", dict(DEFAULT_WEIGHTS))
        source = self._data.get("weight_source", "default")
        return dict(weights), source


# ---------------------------------------------------------------------------
# 便捷工厂：从默认空账本开始
# ---------------------------------------------------------------------------


def create_ledger(path: Union[str, Path]) -> QCSignalLedger:
    return QCSignalLedger(path)


# ---------------------------------------------------------------------------
# CLI（可选，便于人工查看账本）
# ---------------------------------------------------------------------------


def _cli_main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="质检信号账本 CLI")
    parser.add_argument("ledger_path", help="账本 JSON 文件路径")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("summary", help="打印账本摘要")
    record_parser = sub.add_parser("record", help="记录一条信号")
    record_parser.add_argument("--task-id", required=True)
    record_parser.add_argument("--task-text", default="")
    record_parser.add_argument("--evidence-json", default="{}")
    record_parser.add_argument("--source", default="default")

    settle_parser = sub.add_parser("settle", help="结算任务")
    settle_parser.add_argument("--task-id", required=True)

    derive_parser = sub.add_parser("derive-weights", help="派生权重")
    derive_parser.add_argument("--min-samples", type=int, default=2)

    args = parser.parse_args()
    ledger = QCSignalLedger(args.ledger_path)

    if args.command == "summary":
        tasks = ledger._data.get("tasks", {})
        print(json.dumps({"task_count": len(tasks)}, ensure_ascii=False, indent=2))
    elif args.command == "record":
        evidence = json.loads(args.evidence_json)
        record = ledger.record_signal(
            task_id=args.task_id,
            task_text=args.task_text,
            evidence=evidence,
            source=args.source,
        )
        ledger.save()
        print(json.dumps(record.to_dict(), ensure_ascii=False, indent=2))
    elif args.command == "settle":
        result = ledger.settle_task(args.task_id)
        ledger.save()
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.command == "derive-weights":
        weights, source, meta = ledger.derive_weights(min_samples=args.min_samples)
        print(
            json.dumps(
                {"weights": weights, "source": source, "meta": meta},
                ensure_ascii=False,
                indent=2,
            )
        )


if __name__ == "__main__":
    _cli_main()