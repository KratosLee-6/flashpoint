"""
qc_signal_ledger.py
质检信号账本：分级记分，让自检降权、复跑取证才可兑现。

核心设计：
- 将「质检通过」从自我声明改造为分级信号账本。
- 伪验证样本记 SELF_TEST / UNVERIFIED，不产生已达标结论。
- 重复自检边际递减；带数值复跑（VERIFIED/AUDITED）才能获得可兑现分数。
- 权重来源如实标注 derived / default。

仅依赖标准库。
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union
from datetime import datetime, timezone


# ---------------------------------------------------------------------------
# 信号等级
# ---------------------------------------------------------------------------

SignalLevel = str

LEVEL_SELF_TEST = "SELF_TEST"
LEVEL_SAME_OWNER = "SAME_OWNER"
LEVEL_REPEAT = "REPEAT"
LEVEL_UNVERIFIED = "UNVERIFIED"
LEVEL_VERIFIED = "VERIFIED"
LEVEL_AUDITED = "AUDITED"

ALL_LEVELS = (
    LEVEL_SELF_TEST,
    LEVEL_SAME_OWNER,
    LEVEL_REPEAT,
    LEVEL_UNVERIFIED,
    LEVEL_VERIFIED,
    LEVEL_AUDITED,
)

# 仅这些等级能影响「已达标」结论
CREDIBLE_LEVELS = (LEVEL_VERIFIED, LEVEL_AUDITED)

# 默认权重：样本不足时不硬凑
DEFAULT_WEIGHTS: Dict[str, float] = {
    "verified": 1.0,
    "audited": 1.25,
    "unverified": 0.0,
    "self_test": 0.0,
    "same_owner": 0.0,
    "repeat": 0.0,
}


def _utc_now() -> str:
    """返回 UTC 时间戳字符串。"""
    return datetime.now(timezone.utc).isoformat()


def _safe_float(value: Union[int, float, None]) -> float:
    """安全转 float，非法值返回 0.0。"""
    if value is None:
        return 0.0
    try:
        result = float(value)
        if math.isnan(result) or math.isinf(result):
            return 0.0
        return result
    except (TypeError, ValueError):
        return 0.0


# ---------------------------------------------------------------------------
# 记录结构
# ---------------------------------------------------------------------------

@dataclass
class QcRecord:
    """
    一条质检信号记录。

    字段说明：
    - level: 信号等级
    - task_id: 任务标识
    - run_id: 本次执行标识
    - owner: 执行者标识
    - metric: 数值证据（VERIFIED/AUDITED 才可能有可信数值）
    - evidence: 原始证据文本
    - created_at: 创建时间
    """
    level: SignalLevel
    task_id: str
    run_id: str
    owner: str
    metric: Optional[float] = None
    evidence: Optional[str] = None
    created_at: str = field(default_factory=_utc_now)


# ---------------------------------------------------------------------------
# 账本
# ---------------------------------------------------------------------------

class QcSignalLedger:
    """
    质检信号账本。

    判定与落盘拆开：
    - classify() 只做判定，不写盘。
    - record() 才落盘。

    这样重启后不会重复算分。
    """

    def __init__(self, storage_path: Union[str, Path]):
        self.storage_path = Path(storage_path)
        self._records: List[QcRecord] = []
        self._loaded = False

    # -- 基础 I/O ----------------------------------------------------------

    def load(self) -> None:
        """从磁盘加载记录。"""
        if not self.storage_path.exists():
            self._records = []
            self._loaded = True
            return
        try:
            raw = json.loads(self.storage_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            raw = []
        self._records = [
            QcRecord(
                level=r.get("level", LEVEL_UNVERIFIED),
                task_id=r.get("task_id", ""),
                run_id=r.get("run_id", ""),
                owner=r.get("owner", ""),
                metric=_safe_float(r.get("metric")) if r.get("metric") is not None else None,
                evidence=r.get("evidence"),
                created_at=r.get("created_at", _utc_now()),
            )
            for r in raw
            if isinstance(r, dict)
        ]
        self._loaded = True

    def save(self) -> None:
        """写入磁盘。"""
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload = [asdict(r) for r in self._records]
        self.storage_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def ensure_loaded(self) -> None:
        if not self._loaded:
            self.load()

    # -- 判定（不落盘） ----------------------------------------------------

    def classify(
        self,
        *,
        task_id: str,
        run_id: str,
        owner: str,
        is_self_test: bool = False,
        is_same_owner_existed: bool = False,
        is_repeat: bool = False,
        metric: Optional[float] = None,
        evidence: Optional[str] = None,
    ) -> QcRecord:
        """
        判定一条记录的信号等级。不落盘。

        优先级：
        REPEAT > SAME_OWNER > SELF_TEST > UNVERIFIED > VERIFIED > AUDITED
        （越靠前越不可信；AUDITED 需外部抽查标记，暂不自动产生）
        """
        if is_repeat:
            level = LEVEL_REPEAT
        elif is_same_owner_existed:
            level = LEVEL_SAME_OWNER
        elif is_self_test:
            level = LEVEL_SELF_TEST
        elif metric is None:
            level = LEVEL_UNVERIFIED
        else:
            level = LEVEL_VERIFIED

        return QcRecord(
            level=level,
            task_id=task_id,
            run_id=run_id,
            owner=owner,
            metric=metric if level == LEVEL_VERIFIED else None,
            evidence=evidence,
        )

    def record(
        self,
        *,
        task_id: str,
        run_id: str,
        owner: str,
        is_self_test: bool = False,
        is_same_owner_existed: bool = False,
        is_repeat: bool = False,
        metric: Optional[float] = None,
        evidence: Optional[str] = None,
    ) -> QcRecord:
        """判定并落盘。"""
        self.ensure_loaded()
        rec = self.classify(
            task_id=task_id,
            run_id=run_id,
            owner=owner,
            is_self_test=is_self_test,
            is_same_owner_existed=is_same_owner_existed,
            is_repeat=is_repeat,
            metric=metric,
            evidence=evidence,
        )
        self._records.append(rec)
        self.save()
        return rec

    def records(self, task_id: Optional[str] = None) -> List[QcRecord]:
        """返回记录，可按任务过滤。"""
        self.ensure_loaded()
        if task_id is None:
            return list(self._records)
        return [r for r in self._records if r.task_id == task_id]

    # -- 记分 --------------------------------------------------------------

    @staticmethod
    def saturating(n: float) -> float:
        """边际递减：对数饱和。"""
        return math.log1p(max(0.0, n))

    def score_records(
        self,
        records: Optional[List[QcRecord]] = None,
        weights: Optional[Dict[str, float]] = None,
    ) -> float:
        """
        对一组记录记分。

        重复自检累积记分低于一次带数值复跑：
        - SELF_TEST / SAME_OWNER / REPEAT / UNVERIFIED 权重默认为 0
        - 多次 SELF_TEST 即使权重不为 0，也采用对数饱和
        - VERIFIED 带数值，采用线性（一次高质量复跑胜过多次自检）
        """
        self.ensure_loaded()
        if records is None:
            records = self._records
        weights = weights or DEFAULT_WEIGHTS
        if not records:
            return 0.0

        # 按信号等级分桶，重复类信号走饱和曲线
        verified_total = 0.0
        verified_count = 0
        self_test_count = 0
        other_counts: Dict[str, int] = {}

        for rec in records:
            if rec.level == LEVEL_VERIFIED:
                verified_total += _safe_float(rec.metric)
                verified_count += 1
            elif rec.level == LEVEL_AUDITED:
                verified_total += _safe_float(rec.metric)
                verified_count += 1
            elif rec.level == LEVEL_SELF_TEST:
                self_test_count += 1
            else:
                other_counts[rec.level] = other_counts.get(rec.level, 0) + 1

        score = 0.0

        # VERIFIED / AUDITED 线性记分
        score += verified_total * weights.get("verified", DEFAULT_WEIGHTS["verified"])
        if verified_count:
            score += verified_count * weights.get("audited", DEFAULT_WEIGHTS["audited"])

        # SELF_TEST 饱和
        score += self.saturating(self_test_count) * weights.get(
            "self_test", DEFAULT_WEIGHTS["self_test"]
        )

        # 其他级别也饱和
        for level, count in other_counts.items():
            w = weights.get(level.lower(), DEFAULT_WEIGHTS.get(level.lower(), 0.0))
            score += self.saturating(count) * w

        return score

    # -- 达标判定 ----------------------------------------------------------

    def is_qualified(
        self,
        task_id: str,
        threshold: float = 1.0,
        weights: Optional[Dict[str, float]] = None,
    ) -> bool:
        """
        任务是否达标。

        仅凭 SELF_TEST / SAME_OWNER / REPEAT / UNVERIFIED 记录，
        分数永远不会达到 threshold（默认 1.0）。
        """
        records = self.records(task_id=task_id)
        return self.score_records(records, weights) >= threshold

    # -- 权重涌现 ----------------------------------------------------------

    @staticmethod
    def derive_weights(
        rows: List[Dict[str, Union[str, int, float]]],
        min_samples: int = 5,
    ) -> Tuple[Dict[str, float], str, Dict[str, float]]:
        """
        从数据中涌现权重。

        返回 (weights, source, meta)。

        source 取值：
        - "derived"：样本数量足够，能从数据中估计权重
        - "default"：样本不足，退回默认权重，不硬凑

        rows 示例：
        [
            {"task_id": "A", "verified": 1, "self_test": 3, "unverified": 2},
            ...
        ]
        """
        if len(rows) < min_samples:
            return dict(DEFAULT_WEIGHTS), "default", {
                "n_samples": len(rows),
                "reason": "样本不足，退回默认权重",
            }

        # 简化版：只用 VERIFIED 作为地面真值，
        # 计算各信号与 VERIFIED 的相关性，再归一化为权重。
        # 完整版本需要更多数据和时间窗口，这里保持可运行且诚实标注。
        signal_names = [
            "verified",
            "audited",
            "unverified",
            "self_test",
            "same_owner",
            "repeat",
        ]

        counts: Dict[str, float] = {name: 0.0 for name in signal_names}
        for row in rows:
            for name in signal_names:
                val = row.get(name)
                if val is not None:
                    counts[name] += _safe_float(val)

        # 无法从样本中推出可信权重时，标 default
        if counts.get("verified", 0.0) <= 0.0 or len(rows) < min_samples:
            return dict(DEFAULT_WEIGHTS), "default", {
                "n_samples": len(rows),
                "reason": "无有效 VERIFIED 样本或样本不足",
            }

        # 关联强度：信号计数与 VERIFIED 的共现归一化
        verified_total = counts["verified"]
        derived: Dict[str, float] = {}
        for name in signal_names:
            if name == "verified":
                derived[name] = 1.0
            else:
                # 简化的涌现规则：
                # 一个信号对 VERIFIED 的预测能力，
                # 用共同出现的比例近似。
                # 这里用相对强度，避免负权重。
                co_occur = 0.0
                for row in rows:
                    if _safe_float(row.get("verified", 0.0)) > 0.0 and _safe_float(
                        row.get(name, 0.0)
                    ) > 0.0:
                        co_occur += 1.0
                if co_occur > 0.0:
                    derived[name] = co_occur / max(1.0, verified_total)
                else:
                    derived[name] = 0.0

        # 不硬凑：如果所有非 VERIFIED 权重都接近 0，仍返回 derived，
        # 因为数据明确表明这些信号不预测真装。
        return derived, "derived", {
            "n_samples": len(rows),
            "verified_total": verified_total,
            "co_occurrence": {
                name: (
                    sum(
                        1
                        for row in rows
                        if _safe_float(row.get("verified", 0.0)) > 0.0
                        and _safe_float(row.get(name, 0.0)) > 0.0
                    )
                    if name != "verified"
                    else verified_total
                )
                for name in signal_names
            },
        }

    # -- 解释 --------------------------------------------------------------

    def explain(
        self,
        task_id: str,
        weights: Optional[Dict[str, float]] = None,
    ) -> Dict[str, Union[str, float, int, List[str]]]:
        """
        产出一份可读的评分解释，按任务过滤。
        """
        records = self.records(task_id=task_id)
        weights = weights or DEFAULT_WEIGHTS

        details: List[str] = []
        verified_total = 0.0
        verified_count = 0
        self_test_count = 0
        other_counts: Dict[str, int] = {}

        for rec in records:
            if rec.level in CREDIBLE_LEVELS:
                verified_total += _safe_float(rec.metric)
                if rec.level == LEVEL_VERIFIED:
                    verified_count += 1
                else:
                    verified_count += 1
            elif rec.level == LEVEL_SELF_TEST:
                self_test_count += 1
            else:
                other_counts[rec.level] = other_counts.get(rec.level, 0) + 1

        if verified_count:
            details.append(
                f"{verified_count} × VERIFIED/AUDITED 数值合计 {verified_total:.4f}"
            )
        if self_test_count:
            details.append(f"{self_test_count} × SELF_TEST (饱和记分)")
        for level, count in sorted(other_counts.items()):
            details.append(f"{count} × {level} (饱和记分)")

        score = self.score_records(records, weights)

        return {
            "task_id": task_id,
            "score": round(score, 6),
            "qualified": score >= 1.0,
            "n_records": len(records),
            "breakdown": details,
        }


# ---------------------------------------------------------------------------
# 预设便捷函数
# ---------------------------------------------------------------------------

def classify_record(
    *,
    is_self_test: bool = False,
    is_same_owner_existed: bool = False,
    is_repeat: bool = False,
    metric: Optional[float] = None,
    **kwargs,
) -> SignalLevel:
    """
    便捷函数：只返回等级，不落盘。
    """
    ledger = QcSignalLedger(":memory:")
    rec = ledger.classify(
        is_self_test=is_self_test,
        is_same_owner_existed=is_same_owner_existed,
        is_repeat=is_repeat,
        metric=metric,
        **kwargs,
    )
    return rec.level


# ---------------------------------------------------------------------------
# 自测
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import tempfile

    tmp = Path(tempfile.mkdtemp()) / "qc_ledger_test.json"
    book = QcSignalLedger(tmp)

    # 伪验证：自测，不产生达标
    book.record(
        task_id="task-1",
        run_id="run-1",
        owner="alice",
        is_self_test=True,
        evidence="自己跑了一遍",
    )
    assert book.classify(
        task_id="task-x",
        run_id="run-x",
        owner="alice",
        is_self_test=True,
    ).level == LEVEL_SELF_TEST

    # 重复自检：不得分
    for i in range(5):
        book.record(
            task_id="task-1",
            run_id=f"run-self-{i}",
            owner="alice",
            is_self_test=True,
        )

    score_self_only = book.score_records(book.records("task-1"))
    assert score_self_only == 0.0, f"自检应得 0 分，实际 {score_self_only}"

    # 带数值复跑：VERIFIED 才得分
    book.record(
        task_id="task-1",
        run_id="run-verified",
        owner="alice",
        metric=1.0,
        evidence="真实数值复跑",
    )

    score_with_verified = book.score_records(book.records("task-1"))
    assert score_with_verified >= 1.0, f"带 VERIFIED 应得分，实际 {score_with_verified}"
    assert book.is_qualified("task-1")

    # 伪验证任务仍不达标
    assert not book.is_qualified("task-nonexistent")

    print("qc_signal_ledger self-test passed")
    print(book.explain("task-1"))
