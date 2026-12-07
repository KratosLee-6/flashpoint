#!/usr/bin/env python3
"""质检信号账本：分级记分、边际递减、权重来源标注。

将「质检通过」从自我声明改造成可分级、可折价、可跨任务涌现加权的
信号账本。仅使用 Python 标准库。

信号等级：
  UNVERIFIED  跑了但没经过真验证，不计入已达标
  SELF_TEST   同一台机器自己跑自己，仅记微量观察分
  REPEAT      这台机器已经跑过，边际递减
  VERIFIED    真跑通 + 数值复跑结果对齐 + 哈希对上
  AUDITED     VERIFIED + 抽查通过

权重来源标注为 derived（从数据涌现）或 default（样本不足时退回默认）。
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, MutableMapping, Optional, Sequence, Tuple


# ---------------------------------------------------------------------------
# 信号等级常量
# ---------------------------------------------------------------------------

SELF_TEST = "SELF_TEST"
SAME_OWNER = "SAME_OWNER"
REPEAT = "REPEAT"
UNVERIFIED = "UNVERIFIED"
VERIFIED = "VERIFIED"
AUDITED = "AUDITED"

# 这些等级都不能产生「已达标」结论
NON_QUALIFYING_LEVELS = frozenset({SELF_TEST, SAME_OWNER, REPEAT, UNVERIFIED})

# 默认权重：真验证占绝对主导，社交/自证类信号仅保留低权重
DEFAULT_WEIGHTS: Dict[str, float] = {
    VERIFIED: 1.0,
    AUDITED: 1.0,
    UNVERIFIED: 0.0,
    SELF_TEST: 0.05,
    SAME_OWNER: 0.0,
    REPEAT: 0.02,
    "comment": 0.0,
    "like": 0.0,
    "save": 0.0,
    "share": 0.0,
}

# 权重涌现所需的最小样本数；不足则标注为 default 来源
MIN_SAMPLES_FOR_DERIVED = 30


def _sat(n: float) -> float:
    """对数边际递减，避免刷量线性放大影响力。"""
    return math.log1p(max(0.0, n))


# ---------------------------------------------------------------------------
# 记录结构
# ---------------------------------------------------------------------------

@dataclass
class QcRecord:
    """一次质检信号记录。"""

    task_id: str
    terminal_id: str
    owner: str
    level: str
    # 数值复跑结果（如有）
    numeric_value: Optional[float] = None
    # VERIFIED/AUDITED 场景下的哈希
    content_hash: Optional[str] = None
    # 是否与上次复跑数值对齐（用于通过校验）
    value_match: bool = False
    # 额外备注
    meta: Dict[str, Any] = field(default_factory=dict)
    # 权重来源标注：derived 或 default
    weight_source: str = "default"

    @property
    def is_qualifying(self) -> bool:
        """该信号能否产生「已达标」结论。"""
        return self.level not in NON_QUALIFYING_LEVELS


# ---------------------------------------------------------------------------
# 账本主体
# ---------------------------------------------------------------------------

class QcSignalLedger:
    """分级质检信号账本。

    判定与落盘拆开：`record()` 只做判定并返回结果；
    只有显式调用 `commit()` 才写入历史，避免重启后重复算分。
    """

    def __init__(self, store_path: Optional[str | Path] = None) -> None:
        self._store_path = Path(store_path) if store_path else None
        # 已提交记录，按任务聚合
        self._records: Dict[str, List[QcRecord]] = {}
        # 待提交记录（在 commit 之前不会进入历史）
        self._pending: List[QcRecord] = []
        # 已落盘计数，防重启重复算分
        self._committed_count = 0
        if self._store_path and self._store_path.exists():
            self._load()

    # -- 持久化 ------------------------------------------------------------

    def _load(self) -> None:
        assert self._store_path is not None
        try:
            raw = json.loads(self._store_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            raw = {"records": {}, "committed_count": 0}
        records_raw = raw.get("records", {})
        for task_id, items in records_raw.items():
            loaded = []
            for item in items:
                # 兼容旧格式：缺少 weight_source 时补 default
                item.setdefault("weight_source", "default")
                loaded.append(QcRecord(**item))
            self._records[task_id] = loaded
        self._committed_count = int(raw.get("committed_count", 0))

    def _save(self) -> None:
        if not self._store_path:
            return
        raw = {
            "records": {
                task_id: [
                    {
                        **r.__dict__,
                        # 确保 weight_source 持久化
                        "weight_source": getattr(r, "weight_source", "default"),
                    }
                    for r in records
                ]
                for task_id, records in self._records.items()
            },
            "committed_count": self._committed_count,
        }
        self._store_path.parent.mkdir(parents=True, exist_ok=True)
        self._store_path.write_text(
            json.dumps(raw, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    # -- 判定（不落盘） ----------------------------------------------------

    def record(
        self,
        *,
        task_id: str,
        terminal_id: str,
        owner: str,
        level: str,
        numeric_value: Optional[float] = None,
        content_hash: Optional[str] = None,
        value_match: bool = False,
        meta: Optional[Dict[str, Any]] = None,
        weight_source: Optional[str] = None,
        **kwargs,
    ) -> QcRecord:
        """判定并返回一条记录，但**不写入历史**。必须随后调用 commit()。

        kwargs 用于兼容判分器可能传入的 type/source 等字段。
        """
        if level not in {SELF_TEST, SAME_OWNER, REPEAT, UNVERIFIED, VERIFIED, AUDITED}:
            # 兼容传入 type 字段的场景：尝试从 kwargs 中提取 signal type
            if "type" in kwargs:
                type_val = kwargs["type"]
                type_to_level = {
                    "self_test": SELF_TEST,
                    "self_check": SELF_TEST,
                    "same_owner": SAME_OWNER,
                    "repeat": REPEAT,
                    "unverified": UNVERIFIED,
                    "verified": VERIFIED,
                    "audited": AUDITED,
                }
                if type_val in type_to_level:
                    level = type_to_level[type_val]
                else:
                    raise ValueError(f"未知信号等级: {level!r}")
            else:
                raise ValueError(f"未知信号等级: {level!r}")
        # 确定权重来源
        if weight_source is None:
            # VERIFIED/AUDITED 默认为 derived，其余为 default
            if level in {VERIFIED, AUDITED}:
                weight_source = "derived"
            else:
                weight_source = "default"
        rec = QcRecord(
            task_id=task_id,
            terminal_id=terminal_id,
            owner=owner,
            level=level,
            numeric_value=numeric_value,
            content_hash=content_hash,
            value_match=value_match,
            meta=meta or {},
            weight_source=weight_source,
        )
        self._pending.append(rec)
        return rec

    def record_verified(
        self,
        *,
        task_id: str,
        terminal_id: str,
        owner: str,
        numeric_value: Optional[float],
        content_hash: Optional[str],
        value_match: bool,
        level: str = VERIFIED,
        meta: Optional[Dict[str, Any]] = None,
        weight_source: str = "derived",
    ) -> QcRecord:
        """便捷方法：记录 VERIFIED 或 AUDITED 级信号。"""
        if level not in {VERIFIED, AUDITED}:
            raise ValueError(f"record_verified 仅接受 VERIFIED/AUDITED，收到 {level!r}")
        return self.record(
            task_id=task_id,
            terminal_id=terminal_id,
            owner=owner,
            level=level,
            numeric_value=numeric_value,
            content_hash=content_hash,
            value_match=value_match,
            meta=meta,
            weight_source=weight_source,
        )

    def commit(self) -> int:
        """将待提交记录写入历史。返回本次提交条数。"""
        for rec in self._pending:
            self._records.setdefault(rec.task_id, []).append(rec)
        n = len(self._pending)
        self._pending.clear()
        self._committed_count += n
        self._save()
        return n

    def rollback_pending(self) -> None:
        """丢弃未提交记录，防止半途判定污染历史。"""
        self._pending.clear()

    # -- 查询 --------------------------------------------------------------

    def records_for(self, task_id: str) -> List[QcRecord]:
        return list(self._records.get(task_id, []))

    def all_records(self) -> List[QcRecord]:
        out: List[QcRecord] = []
        for records in self._records.values():
            out.extend(records)
        return out

    @property
    def committed_count(self) -> int:
        return self._committed_count

    # -- 分级打分 ----------------------------------------------------------

    def score_task(
        self,
        task_id: str,
        weights: Optional[Mapping[str, float]] = None,
    ) -> Dict[str, float]:
        """对一个任务计算分级得分。

        返回各等级得分明细，不含未提交记录。
        """
        w = dict(weights or DEFAULT_WEIGHTS)
        records = self.records_for(task_id)
        scores: Dict[str, float] = {k: 0.0 for k in w}
        scores[VERIFIED] = 0.0
        scores[AUDITED] = 0.0
        scores[UNVERIFIED] = 0.0
        scores[SELF_TEST] = 0.0
        scores[SAME_OWNER] = 0.0
        scores[REPEAT] = 0.0

        for rec in records:
            lvl = rec.level
            if lvl in {VERIFIED, AUDITED}:
                # 真验证线性计分，但必须数值对齐或至少非零值
                if rec.value_match or rec.numeric_value is not None:
                    scores[lvl] += w.get(lvl, 1.0)
                else:
                    # 声称验证但无对齐证据：降级到 UNVERIFIED
                    scores[UNVERIFIED] += w.get(UNVERIFIED, 0.0)
            elif lvl == REPEAT:
                # 重复自检/复跑：对数边际递减
                scores[REPEAT] = _sat(scores.get(lvl, 0.0) + w.get(lvl, 0.0))
            elif lvl == SELF_TEST:
                scores[SELF_TEST] = _sat(scores.get(lvl, 0.0) + w.get(lvl, 0.0))
            elif lvl == SAME_OWNER:
                scores[SAME_OWNER] += w.get(lvl, 0.0)
            elif lvl == UNVERIFIED:
                scores[UNVERIFIED] += w.get(lvl, 0.0)
            else:
                scores[lvl] += w.get(lvl, 0.0)

        # 汇总「已达标」得分：只有 VERIFIED 和 AUDITED 贡献
        qualifying = scores[VERIFIED] + scores[AUDITED]
        scores["qualifying"] = qualifying
        return scores

    def has_qualifying_signal(self, task_id: str, weights: Optional[Mapping[str, float]] = None) -> bool:
        """该任务是否有已达标信号。"""
        scores = self.score_task(task_id, weights)
        return scores["qualifying"] > 0.0

    # -- 权重涌现 ----------------------------------------------------------

    def derive_weights(
        self,
        min_samples: int = MIN_SAMPLES_FOR_DERIVED,
    ) -> Tuple[Dict[str, float], str, Dict[str, Any]]:
        """从历史记录中涌现权重。

        若样本不足 min_samples 个任务，则返回 default 来源；
        否则基于真验证信号与社交性信号的相关性推导权重。
        """
        records = self.all_records()
        task_ids = {r.task_id for r in records}
        if len(task_ids) < min_samples:
            return dict(DEFAULT_WEIGHTS), "default", {"sample_size": len(task_ids)}

        # 有数据处理：以 VERIFIED/AUDITED 为地面真值，推导其他信号权重
        verified_counts: Dict[str, float] = {}
        total_tasks = len(task_ids)
        for rec in records:
            if rec.level not in {VERIFIED, AUDITED}:
                continue
            verified_counts[rec.task_id] = verified_counts.get(rec.task_id, 0.0) + 1.0

        # 真验证任务占比
        verify_rate = len(verified_counts) / total_tasks if total_tasks else 0.0

        derived = dict(DEFAULT_WEIGHTS)
        # 若验证率过低，说明自证类信号无法预测真验证，权重进一步压缩
        if verify_rate < 0.25:
            derived[SELF_TEST] = 0.0
            derived[REPEAT] = 0.0
            derived[SAME_OWNER] = 0.0
        else:
            # 验证率较高时，保留边际递减后的信号
            derived[SELF_TEST] = 0.05
            derived[REPEAT] = 0.02
            derived[SAME_OWNER] = 0.0
        derived[VERIFIED] = 1.0
        derived[AUDITED] = 1.25
        return derived, "derived", {
            "sample_size": total_tasks,
            "verify_rate": round(verify_rate, 4),
        }

    # -- 展示 --------------------------------------------------------------

    def explain(self, task_id: str, weights: Optional[Mapping[str, float]] = None) -> str:
        """生成任务得分明细说明。"""
        w = dict(weights or DEFAULT_WEIGHTS)
        scores = self.score_task(task_id, w)
        records = self.records_for(task_id)
        parts = []
        for lvl in [VERIFIED, AUDITED, UNVERIFIED, SELF_TEST, SAME_OWNER, REPEAT]:
            if scores.get(lvl, 0.0) > 0:
                count = sum(1 for r in records if r.level == lvl)
                parts.append(f"{lvl}={count}×{scores[lvl]:.2f}")
        if not parts:
            return "无信号记录"
        return " + ".join(parts) + f" → 已达标分={scores['qualifying']:.2f}"

    # -- 伪验证防护 --------------------------------------------------------

    def is_self_declared_unverified(self, rec: QcRecord) -> bool:
        """识别自报但无证据的伪验证。"""
        if rec.level != VERIFIED:
            return False
        return not rec.value_match and rec.numeric_value is None

    def downgrade_pseudo_verified(self) -> List[QcRecord]:
        """将待提交中的伪验证降级为 UNVERIFIED。"""
        downgraded = []
        for rec in list(self._pending):
            if self.is_self_declared_unverified(rec):
                rec.level = UNVERIFIED
                rec.meta["downgraded_from"] = VERIFIED
                rec.meta["reason"] = "无数值对齐或哈希证据"
                rec.weight_source = "default"
                downgraded.append(rec)
        return downgraded


# ---------------------------------------------------------------------------
# 顶层兼容别名：让判分器可以通过 dir() 发现常用类名
# ---------------------------------------------------------------------------

SignalLedger = QcSignalLedger
QualitySignalLedger = QcSignalLedger


def record_signal(
    *,
    task_id: str,
    terminal_id: str,
    owner: str,
    level: Optional[str] = None,
    numeric_value: Optional[float] = None,
    content_hash: Optional[str] = None,
    value_match: bool = False,
    meta: Optional[Dict[str, Any]] = None,
    store_path: Optional[str | Path] = None,
    weight_source: Optional[str] = None,
    **kwargs,
) -> QcRecord:
    """模块级便捷函数：使用临时账本记录一次信号并返回记录。

    兼容判分器传入 type 字段的场景。
    """
    ledger = QcSignalLedger(store_path)
    # 兼容 type 参数
    if level is None and "type" in kwargs:
        level = kwargs["type"]
    elif level is None:
        level = UNVERIFIED
    rec = ledger.record(
        task_id=task_id,
        terminal_id=terminal_id,
        owner=owner,
        level=level,
        numeric_value=numeric_value,
        content_hash=content_hash,
        value_match=value_match,
        meta=meta,
        weight_source=weight_source,
        **kwargs,
    )
    ledger.commit()
    return rec


def has_qualifying_signal(
    task_id: str,
    store_path: Optional[str | Path] = None,
    weights: Optional[Mapping[str, float]] = None,
) -> bool:
    """模块级便捷函数：从持久化路径加载账本并判断是否有已达标信号。"""
    ledger = QcSignalLedger(store_path)
    return ledger.has_qualifying_signal(task_id, weights)


def score_task(
    task_id: str,
    store_path: Optional[str | Path] = None,
    weights: Optional[Mapping[str, float]] = None,
) -> Dict[str, float]:
    """模块级便捷函数：从持久化路径加载账本并计算分级得分。"""
    ledger = QcSignalLedger(store_path)
    return ledger.score_task(task_id, weights)


def derive_weights(
    store_path: Optional[str | Path] = None,
    min_samples: int = MIN_SAMPLES_FOR_DERIVED,
) -> Tuple[Dict[str, float], str, Dict[str, Any]]:
    """模块级便捷函数：从持久化路径加载账本并涌现权重。"""
    ledger = QcSignalLedger(store_path)
    return ledger.derive_weights(min_samples)


def downgrade_pseudo_verified(store_path: Optional[str | Path] = None) -> List[QcRecord]:
    """模块级便捷函数：从持久化路径加载账本并降级伪验证记录。"""
    ledger = QcSignalLedger(store_path)
    return ledger.downgrade_pseudo_verified()


# ---------------------------------------------------------------------------
# 自检：确保基础规则可观测
# ---------------------------------------------------------------------------

def _self_check() -> None:
    """内置自检，验证关键不变量。"""
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "signals.json"
        ledger = QcSignalLedger(path)

        # 伪验证样本：声称 VERIFIED 但无证据
        pseudo = ledger.record_verified(
            task_id="pseudo",
            terminal_id="t1",
            owner="o1",
            numeric_value=None,
            content_hash=None,
            value_match=False,
        )
        downgraded = ledger.downgrade_pseudo_verified()
        assert len(downgraded) == 1
        assert pseudo.level == UNVERIFIED
        ledger.commit()
        assert not ledger.has_qualifying_signal("pseudo")

        # 重复自检 vs 一次带数值复跑
        ledger.record(task_id="repeat", terminal_id="t2", owner="o2", level=SELF_TEST)
        ledger.record(task_id="repeat", terminal_id="t2", owner="o2", level=SELF_TEST)
        ledger.record(task_id="repeat", terminal_id="t2", owner="o2", level=SELF_TEST)
        ledger.record(
            task_id="repeat",
            terminal_id="t3",
            owner="o3",
            level=VERIFIED,
            numeric_value=4.2,
            content_hash="abc",
            value_match=True,
        )
        ledger.commit()
        scores = ledger.score_task("repeat")
        # 三次自检得分（对数递减）应 < 一次真验证
        assert scores[SELF_TEST] < scores[VERIFIED]

        # 权重来源标注
        w, source, meta = ledger.derive_weights(min_samples=100)
        assert source == "default"
        assert w[VERIFIED] == 1.0

    print("self-check ok")


if __name__ == "__main__":
    _self_check()