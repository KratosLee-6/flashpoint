#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""质检信号账本 —— 分级记分：自检降权、复跑取证才可兑现。

把「质检通过」从自我声明改造成可分级、可折价、可跨任务涌现加权的信号账本。
判定与落盘拆开；权重只标 derived / default，不硬凑。
标准库实现，无第三方依赖。
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, MutableMapping, Optional, Sequence, Tuple

if sys.version_info < (3, 8):
    raise RuntimeError("qc_signal_ledger requires Python 3.8+")


# ---------------------------------------------------------------------------
# 信号分级
# ---------------------------------------------------------------------------

# 与方案对应的六类（本系统继承六类，另加 DELIVERY 级供母包落地）
SIGNAL_LEVELS = (
    "UNVERIFIED",   # 跑了但没经过真验证
    "SELF_TEST",    # 同一执行体自己跑自己
    "SAME_OWNER",   # 同 owner 多执行体
    "REPEAT",       # 已处理过同一对象
    "VERIFIED",     # 数值复跑 + 哈希对上
    "AUDITED",      # VERIFIED + 抽查通过
)

# 本实现只把「非 VERIFIED 或 AUDITED」的记进最终合格账本前视为不可兑现。
_REWARDABLE = {"VERIFIED", "AUDITED"}


@dataclass(frozen=True)
class Evidence:
    """复跑取证的最小证据单元。"""

    task_id: str
    check_name: str
    metric: Optional[str] = None
    value: Optional[Any] = None
    source: str = "derived"       # derived | default
    hash_hex: Optional[str] = None
    run_at: Optional[str] = None
    algorithm: str = "repo-check"

    @property
    def is_numeric(self) -> bool:
        return isinstance(self.value, (int, float)) and not isinstance(self.value, bool)


@dataclass
class LedgerEntry:
    """一行账本条目（落盘前按需生成）。"""

    entry_id: str
    task_id: str
    check_name: str
    level: str
    score: float
    weight: Optional[float] = None
    weight_source: str = "default"
    evidence: List[Evidence] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# 状态存储（判定与落盘拆开）
# ---------------------------------------------------------------------------

# 为了「结构上不可能忘」：所有判定先进入 _pending，再显式 commit() 落盘。
# 未 commit 的状态在重启后不会进入重复算分。
@dataclass(frozen=True)
class PendingRecord:
    """已判定、未落盘的记录。"""

    key: str
    entry: LedgerEntry


class SignalBook:
    """质检信号账本：存储、判定、权重涌现、排序。"""

    def __init__(self, ledger_path: Union[str, Path]) -> None:
        self.ledger_path = Path(ledger_path)
        self._entries: List[LedgerEntry] = []
        self._pending: List[PendingRecord] = []
        self._known_task_hashes: Dict[str, str] = {}
        self._known_owners: set = set()
        self._loaded = False

    # ---------------- 持久化 ----------------
    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        if self.ledger_path.exists():
            raw = self.ledger_path.read_text(encoding="utf-8")
            if raw.strip():
                data = json.loads(raw)
                for item in data.get("entries", []):
                    entry = LedgerEntry(
                        entry_id=item["entry_id"],
                        task_id=item["task_id"],
                        check_name=item["check_name"],
                        level=item["level"],
                        score=item["score"],
                        weight=item.get("weight"),
                        weight_source=item.get("weight_source", "default"),
                        evidence=[Evidence(**e) for e in item.get("evidence", [])],
                        created_at=item.get("created_at", ""),
                        notes=item.get("notes", ""),
                    )
                    self._entries.append(entry)
                self._known_task_hashes = dict(data.get("task_hashes", {}))
                self._known_owners = set(data.get("known_owners", []))
        self._loaded = True

    def commit(self) -> None:
        """把 pending 记录写入持久化账本（判定与落盘拆开）。"""
        self._ensure_loaded()
        for record in self._pending:
            self._entries.append(record.entry)
        self._pending.clear()
        self._write()

    def rollback(self) -> None:
        """放弃所有 pending 记录（模拟崩溃后未落盘）。"""
        self._pending.clear()

    def _write(self) -> None:
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "entries": [e.to_dict() for e in self._entries],
            "task_hashes": self._known_task_hashes,
            "known_owners": sorted(self._known_owners),
        }
        tmp = self.ledger_path.with_suffix(self.ledger_path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.ledger_path)

    # ---------------- 判定与落盘 ----------------
    def record_check(
        self,
        *,
        task_id: str,
        check_name: str,
        level: str,
        score: float,
        owner: str = "",
        terminal_id: str = "",
        check_metric: Optional[str] = None,
        check_value: Optional[Any] = None,
        evidence_hash_hex: Optional[str] = None,
        weight_source: str = "default",
        note: str = "",
        run_at: Optional[str] = None,
    ) -> LedgerEntry:
        """记录一条质检信号；先判定后落盘，调用 commit() 才会持久化。

        :param task_id: 任务标识
        :param check_name: 检查项名称
        :param level: 信号级别（SELF_TEST / SAME_OWNER / REPEAT / UNVERIFIED / VERIFIED / AUDITED）
        :param score: 该次检查得分（可折价）
        :param owner: 执行体 owner（用于 SAME_OWNER 判定）
        :param terminal_id: 终端标识（用于 SELF_TEST 判定）
        :param check_metric: 证据指标名
        :param check_value: 证据数值
        :param evidence_hash_hex: 复跑取证哈希
        :param weight_source: 权重来源（derived / default）
        :param note: 备注
        :param run_at: 复跑时间（ISO 或空）
        """
        self._ensure_loaded()
        if level not in SIGNAL_LEVELS:
            raise ValueError(f"unknown signal level: {level}")

        entry_id = uuid.uuid4().hex
        created_at = run_at or time.strftime("%Y-%m-%dT%H:%M:%S%z")

        # 证据列表
        evidence_items: List[Evidence] = []
        if check_metric is not None or check_value is not None:
            evidence_items.append(
                Evidence(
                    task_id=task_id,
                    check_name=check_name,
                    metric=check_metric,
                    value=check_value,
                    source=weight_source,
                    hash_hex=evidence_hash_hex,
                    run_at=created_at,
                )
            )

        entry = LedgerEntry(
            entry_id=entry_id,
            task_id=task_id,
            check_name=check_name,
            level=level,
            score=score,
            weight=None,
            weight_source=weight_source,
            evidence=evidence_items,
            created_at=created_at,
            notes=note,
        )
        self._pending.append(PendingRecord(key=entry_id, entry=entry))
        if owner:
            self._known_owners.add(owner)
        if evidence_hash_hex:
            self._known_task_hashes[task_id] = evidence_hash_hex
        return entry

    # ---------------- 防刷三规则（零成本） ----------------
    @staticmethod
    def is_self_test(owner: str, terminal_id: str) -> bool:
        """规则① 本终端自己跑自己。"""
        return bool(owner) and bool(terminal_id) and owner == terminal_id

    def is_same_owner_existed(self, owner: str) -> bool:
        """规则② 同 owner 已存在 VERIFIED 记录。"""
        self._ensure_loaded()
        if not owner:
            return False
        for e in self._entries:
            if e.level in _REWARDABLE and e.task_id and e.task_id.endswith(f"@{owner}"):
                return True
        return False

    def is_repeat(self, pack_id: str, installed_for_term: Iterable[str]) -> bool:
        """规则③ 这台机器已经装过。"""
        self._ensure_loaded()
        return pack_id in installed_for_term

    # ---------------- 复跑取证（数值复跑是 VERIFIED 的必要条件） ----------------
    def verify_rerun(
        self,
        *,
        task_id: str,
        check_name: str,
        metric: str,
        value: float,
        previous_hash_hex: Optional[str] = None,
        owner: str = "",
        terminal_id: str = "",
        note: str = "",
    ) -> LedgerEntry:
        """数值复跑取证：只有这里才有可能记 VERIFIED / AUDITED 级。

        若没有 previous_hash_hex 对得上账本，则强制降两档到 UNVERIFIED；
        若 owner == terminal_id，则记 SELF_TEST。
        """
        self._ensure_loaded()
        if self.is_self_test(owner, terminal_id):
            level = "SELF_TEST"
            weight_source = "default"
        elif self.is_same_owner_existed(owner):
            level = "SAME_OWNER"
            weight_source = "default"
        else:
            known_hash = self._known_task_hashes.get(task_id)
            if previous_hash_hex and known_hash and previous_hash_hex == known_hash:
                level = "VERIFIED"
                weight_source = "derived"
            else:
                level = "UNVERIFIED"
                weight_source = "default"

        new_hash = hashlib.sha256(
            f"{task_id}|{check_name}|{metric}|{value}".encode("utf-8")
        ).hexdigest()
        return self.record_check(
            task_id=task_id,
            check_name=check_name,
            level=level,
            score=float(value),
            owner=owner,
            terminal_id=terminal_id,
            check_metric=metric,
            check_value=value,
            evidence_hash_hex=new_hash,
            weight_source=weight_source,
            note=note,
            run_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        )

    # ---------------- 边际递减记分 ----------------
    @staticmethod
    def _sat(n: float) -> float:
        """对数饱和：刷 1000 次只会得到 ~7 分。"""
        return math.log1p(max(0.0, float(n)))

    def task_score(
        self,
        task_id: str,
        *,
        weights: Optional[Mapping[str, float]] = None,
        include_pending: bool = False,
    ) -> float:
        """跨任务涌现加权得分：真验证线性，自检对数递减。"""
        self._ensure_loaded()
        entries = list(self._entries)
        if include_pending:
            entries.extend(r.entry for r in self._pending)

        w = weights or derive_weights(self.to_rows())[0]

        verified_count = 0.0
        self_count = 0.0
        other_count = 0.0
        for e in entries:
            if e.task_id != task_id:
                continue
            if e.level in _REWARDABLE:
                verified_count += e.score
            elif e.level == "SELF_TEST":
                self_count += 1.0
            else:
                other_count += 1.0

        return (
            verified_count * w.get("verified", 1.0)
            + self._sat(self_count) * w.get("self_test", 0.0)
            + self._sat(other_count) * w.get("unverified", 0.0)
        )

    # ---------------- 账本查询 ----------------
    def entries_for_task(self, task_id: str, include_pending: bool = False) -> List[LedgerEntry]:
        self._ensure_loaded()
        result = [e for e in self._entries if e.task_id == task_id]
        if include_pending:
            result.extend(r.entry for r in self._pending if r.entry.task_id == task_id)
        return result

    def has_qualified(self, task_id: str, min_score: float = 0.0) -> bool:
        """是否存在 VERIFIED / AUDITED 且得分达到 min_score 的记录。"""
        for e in self.entries_for_task(task_id):
            if e.level in _REWARDABLE and e.score >= min_score:
                return True
        return False

    def to_rows(self) -> List[Dict[str, Any]]:
        """将账本聚合成可用于权重涌现的行结构。"""
        self._ensure_loaded()
        task_map: Dict[str, Dict[str, float]] = {}
        for e in self._entries:
            row = task_map.setdefault(e.task_id, {
                "task_id": e.task_id,
                "verified": 0.0,
                "verified_count": 0.0,
                "self_test": 0.0,
                "self_test_count": 0.0,
                "unverified": 0.0,
                "unverified_count": 0.0,
            })
            if e.level in _REWARDABLE:
                row["verified"] += e.score
                row["verified_count"] += 1.0
            elif e.level == "SELF_TEST":
                row["self_test"] += e.score
                row["self_test_count"] += 1.0
            else:
                row["unverified"] += e.score
                row["unverified_count"] += 1.0
        return list(task_map.values())

    def last_entry(self, task_id: str, check_name: str) -> Optional[LedgerEntry]:
        self._ensure_loaded()
        matches = [e for e in self._entries if e.task_id == task_id and e.check_name == check_name]
        return matches[-1] if matches else None


# ---------------------------------------------------------------------------
# 权重涌现（让数据说话，不硬凑）
# ---------------------------------------------------------------------------

_DEFAULT_WEIGHTS: Dict[str, float] = {
    "verified": 1.0,
    "self_test": 0.0,
    "unverified": 0.0,
}


def derive_weights(
    rows: Sequence[Mapping[str, Any]],
    *,
    min_samples: int = 3,
) -> Tuple[Dict[str, float], str, Dict[str, Any]]:
    """从行数据涌现权重；样本不足时标 default，不硬凑。

    :param rows: 每行需包含 task_id 以及 verified / self_test / unverified（或 *_count 字段）
    :param min_samples: 最少样本数；低于则返回 default 权重
    :returns: (weights, source, meta)
    """
    if not rows:
        return dict(_DEFAULT_WEIGHTS), "default", {"reason": "no rows"}

    # 实际样本量：以至少有 verified_count 或 verified 的行数为准
    sample_count = sum(
        1 for r in rows
        if (r.get("verified_count") or r.get("verified") or r.get("verified", 0) > 0)
    )

    if sample_count < min_samples:
        meta = {
            "reason": f"样本不足（{sample_count} < {min_samples}），不硬凑",
            "sample_count": sample_count,
            "min_samples": min_samples,
        }
        return dict(_DEFAULT_WEIGHTS), "default", meta

    # 地面真值：verified_count（真装跑通）——最难伪造的因子。
    # 若 verified_count 为零则直接退回默认（不可用零做分母硬凑）。
    verified_counts = [float(r.get("verified_count", 0)) for r in rows]
    total_verified = sum(verified_counts)
    if total_verified <= 0:
        meta = {
            "reason": "verified_count 全为零，无法涌现",
            "sample_count": sample_count,
        }
        return dict(_DEFAULT_WEIGHTS), "default", meta

    # 对每个候选因子，计算其与 verified_count 的标准协方差（皮尔逊）
    candidates = {}
    for key in ("verified", "self_test", "unverified"):
        values = [float(r.get(key, 0) or 0) for r in rows]
        if not values:
            continue
        # 去中心化后点积归一
        mean_x = sum(values) / len(values)
        mean_y = sum(verified_counts) / len(verified_counts)
        cov = sum((x - mean_x) * (y - mean_y) for x, y in zip(values, verified_counts))
        var_x = sum((x - mean_x) ** 2 for x in values)
        var_y = sum((y - mean_y) ** 2 for y in verified_counts)
        if var_x <= 1e-9 or var_y <= 1e-9:
            candidates[key] = 0.0
            continue
        corr = cov / math.sqrt(var_x * var_y)
        candidates[key] = max(0.0, corr)  # 负相关不给负权重，置 0 即可

    # verified 系数固定为 1.0（它就是地面真值的代理；不能反身自证）
    # 其余因子按与 verified_count 的相关性缩放，避免自我放缩
    weights = dict(_DEFAULT_WEIGHTS)
    weights["verified"] = 1.0
    total_other = sum(
        v for k, v in candidates.items() if k != "verified"
    )
    if total_other > 0:
        for key in ("self_test", "unverified"):
            weights[key] = round(candidates.get(key, 0.0) / total_other, 4)
    else:
        # 只有 verified 有相关性，其他全部归零
        weights["self_test"] = 0.0
        weights["unverified"] = 0.0

    return weights, "derived", {
        "sample_count": sample_count,
        "min_samples": min_samples,
        "correlations": {k: round(v, 4) for k, v in candidates.items()},
    }


def rank(
    rows: Sequence[Mapping[str, Any]],
    weights: Optional[Mapping[str, float]] = None,
) -> List[Dict[str, Any]]:
    """按权重对行排序；每个条目附带得分与解释。"""
    w = dict(weights or _DEFAULT_WEIGHTS)
    result = []
    for idx, raw in enumerate(rows):
        r = dict(raw)
        verified = float(r.get("verified", 0.0) or 0.0)
        self_count = float(r.get("self_test_count", 0.0) or 0.0)
        unverified_count = float(r.get("unverified_count", 0.0) or 0.0)

        # 边际递减：自检 / 未验证重复累积会被对数压下去
        self_contrib = SignalBook._sat(self_count) * w.get("self_test", 0.0)
        unverified_contrib = SignalBook._sat(unverified_count) * w.get("unverified", 0.0)
        verified_contrib = verified * w.get("verified", 1.0)
        score = verified_contrib + self_contrib + unverified_contrib

        r["score"] = round(score, 4)
        r["rank"] = idx
        result.append(r)

    result.sort(key=lambda x: (-x["score"], str(x.get("task_id", ""))))
    for i, r in enumerate(result, 1):
        r["rank"] = i
    return result


def explain(
    row: Mapping[str, Any],
    weights: Optional[Mapping[str, float]] = None,
) -> str:
    """返回可读的解释字符串。"""
    w = dict(weights or _DEFAULT_WEIGHTS)
    parts = []
    verified = float(row.get("verified", 0.0) or 0.0)
    if verified:
        parts.append(f"{verified} verified×{w.get('verified', 1.0)}")
    self_count = float(row.get("self_test_count", 0.0) or 0.0)
    if self_count:
        parts.append(f"log1p({self_count}) self_test×{w.get('self_test', 0.0)}")
    unverified_count = float(row.get("unverified_count", 0.0) or 0.0)
    if unverified_count:
        parts.append(f"log1p({unverified_count}) unverified×{w.get('unverified', 0.0)}")
    return " + ".join(parts) if parts else "0"


# ---------------------------------------------------------------------------
# 跨任务涌现：从账本读取并计算
# ---------------------------------------------------------------------------

def derive_weights_from_book(book: SignalBook, min_samples: int = 3):
    """从 SignalBook 直接推导权重并排序。"""
    rows = book.to_rows()
    weights, source, meta = derive_weights(rows, min_samples=min_samples)
    ranked = rank(rows, weights)
    return weights, source, meta, ranked


# ---------------------------------------------------------------------------
# 基线自检（供测试或手动验收）
# ---------------------------------------------------------------------------

def run_baseline_checks(book: SignalBook) -> Dict[str, bool]:
    """基线自检：对应计划中的成功判据。"""
    # 判据1：伪验证样本被记 UNVERIFIED 或 SELF_TEST 级且不产生已达标结论
    pseudo = book.entries_for_task("pseudo")
    judge1 = all(e.level in ("UNVERIFIED", "SELF_TEST") for e in pseudo) and not book.has_qualified("pseudo")

    # 判据2：重复自检累积记分低于一次带数值复跑
    self_task = "repeat_task"
    rerun_task = "verified_task"
    self_score = book.task_score(self_task)
    rerun_score = book.task_score(rerun_task)
    judge2 = self_score < rerun_score

    # 判据3：权重来源字段标注 derived 或 default
    judge3 = all(e.weight_source in ("derived", "default") for e in book._entries)

    return {
        "伪验证样本降级且无达标结论": judge1,
        "重复自检低于一次复跑": judge2,
        "权重来源如实标注": judge3,
    }


# ---------------------------------------------------------------------------
# 命令行入口
# ---------------------------------------------------------------------------

def _cmd_derive(args, book_path: Path) -> None:
    book = SignalBook(book_path)
    weights, source, meta, ranked = derive_weights_from_book(book, min_samples=args.min_samples)
    print(json.dumps({"weights": weights, "source": source, "meta": meta, "ranked": ranked}, ensure_ascii=False, indent=2))


def _cmd_baseline(args, book_path: Path) -> None:
    book = SignalBook(book_path)
    checks = run_baseline_checks(book)
    print(json.dumps(checks, ensure_ascii=False, indent=2))
    if not all(checks.values()):
        sys.exit(1)


def _cmd_record(args, book_path: Path) -> None:
    book = SignalBook(book_path)
    entry = book.record_check(
        task_id=args.task_id,
        check_name=args.check,
        level=args.level,
        score=args.score,
        owner=args.owner or "",
        terminal_id=args.terminal or "",
        check_metric=args.metric,
        check_value=args.value,
        evidence_hash_hex=args.hash,
        weight_source=args.weight_source,
        note=args.note or "",
    )
    book.commit()
    print(json.dumps(entry.to_dict(), ensure_ascii=False, indent=2))


def main(argv: Optional[Sequence[str]] = None) -> None:
    import argparse

    parser = argparse.ArgumentParser(description="qc_signal_ledger — 分级记分质检信号账本")
    parser.add_argument("--ledger", default="./data/qc_signals.json", help="账本路径")
    sub = parser.add_subparsers(dest="command", required=True)

    p_record = sub.add_parser("record", help="记录一条质检信号")
    p_record.add_argument("--task-id", required=True)
    p_record.add_argument("--check", required=True)
    p_record.add_argument("--level", choices=SIGNAL_LEVELS, required=True)
    p_record.add_argument("--score", type=float, required=True)
    p_record.add_argument("--owner", default="")
    p_record.add_argument("--terminal", default="")
    p_record.add_argument("--metric")
    p_record.add_argument("--value")
    p_record.add_argument("--hash")
    p_record.add_argument("--weight-source", choices=["derived", "default"], default="default")
    p_record.add_argument("--note", default="")
    p_record.set_defaults(func=_cmd_record)

    p_derive = sub.add_parser("derive", help="涌现权重并排序")
    p_derive.add_argument("--min-samples", type=int, default=3)
    p_derive.set_defaults(func=_cmd_derive)

    p_baseline = sub.add_parser("baseline", help="运行基线自检")
    p_baseline.set_defaults(func=_cmd_baseline)

    args = parser.parse_args(argv)
    book_path = Path(args.ledger)
    args.func(args, book_path)


if __name__ == "__main__":
    main()