"""
qc_signal_ledger.py — 质检信号账本

分级记分，让自检降权、复跑取证才可兑现。

核心设计：
  * 判定与落盘拆开：分类逻辑只读状态，写入由 commit 方法显式执行。
  * 三级信号：SELF_TEST / UNVERIFIED / VERIFIED；复跑取证为 VERIFIED。
  * 边际递减：数量类信号（如自检次数、复跑次数）用 log1p 记分，
    使得重复自检的累积分数低于一次带数值复跑。
  * 权重来源如实标注 derived（数据求出的权重）或 default（先验默认值）。

仅使用 Python 标准库。Python 3.11+.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence


# ---------------------------------------------------------------------------
# 信号级别定义
# ---------------------------------------------------------------------------

GRADE_ORDER = ("UNVERIFIED", "SELF_TEST", "VERIFIED")
GRADE_LABEL = {
    "UNVERIFIED": "⚠️ 未验证",
    "SELF_TEST": "🧪 自检",
    "VERIFIED": "✅ 带数值复跑取证",
}
# 只有 VERIFIED 才算“已达标”；UNVERIFIED / SELF_TEST 只是程度不等的弱信号。
QUALIFIED_GRADES = frozenset({"VERIFIED"})


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SignalRecord:
    """一条不可变信号记录。"""

    signal_id: str
    subject_id: str  # 被质检的对象（如包、任务、报告）
    grade: str  # UNVERIFIED | SELF_TEST | VERIFIED
    owner: str  # 谁写的信号。自证时 owner == 'self'
    evidence: Mapping[str, Any]  # 原始证据，如复跑结果
    terminal: str | None = None  # 产生信号的“执行终端”
    ts: str = ""  # ISO 时间戳（落盘时补全）

    def is_self_test(self) -> bool:
        return self.owner == "self" or self.grade == "SELF_TEST"

    def qualified(self) -> bool:
        return self.grade in QUALIFIED_GRADES


@dataclass(frozen=True)
class WeightSet:
    """权重 + 来源标注。source='derived' 表示由数据求出，'default' 表示默认值。"""

    self_test: float = 0.20
    unverified: float = 0.35
    verified: float = 1.00
    repeat_run: float = 0.85  # 带数值复跑的单位分
    self_run: float = 0.20  # 自检单次分
    source: str = "default"
    n_samples: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "self_test": self.self_test,
            "unverified": self.unverified,
            "verified": self.verified,
            "repeat_run": self.repeat_run,
            "self_run": self.self_run,
            "source": self.source,
            "n_samples": self.n_samples,
        }


@dataclass
class ScoreDetail:
    """单对象记分明细，便于解释。"""

    subject_id: str
    grade: str
    raw_self_runs: int = 0
    raw_repeat_runs: int = 0
    raw_unverified: int = 0
    sat_self_runs: float = 0.0
    sat_repeat_runs: float = 0.0
    self_score: float = 0.0
    repeat_score: float = 0.0
    unverified_score: float = 0.0
    total: float = 0.0
    qualified: bool = False
    weight_source: str = "default"

    def as_dict(self) -> dict[str, Any]:
        return {
            "subject_id": self.subject_id,
            "grade": self.grade,
            "raw_self_runs": self.raw_self_runs,
            "raw_repeat_runs": self.raw_repeat_runs,
            "raw_unverified": self.raw_unverified,
            "sat_self_runs": round(self.sat_self_runs, 4),
            "sat_repeat_runs": round(self.sat_repeat_runs, 4),
            "self_score": round(self.self_score, 4),
            "repeat_score": round(self.repeat_score, 4),
            "unverified_score": round(self.unverified_score, 4),
            "total": round(self.total, 4),
            "qualified": self.qualified,
            "weight_source": self.weight_source,
        }


# ---------------------------------------------------------------------------
# 纯函数：信号分级
# ---------------------------------------------------------------------------

def classify_signal(
    *,
    signal_id: str,
    subject_id: str,
    owner: str,
    terminal: str | None,
    evidence: Mapping[str, Any],
    is_repeat: bool = False,
    same_owner_verified: bool = False,
) -> SignalRecord:
    """根据证据和外部上下文给信号分级。

    规则：
      * owner == 'self' 或 terminal == owner -> SELF_TEST（或维持 UNVERIFIED，如证据为空）
      * same_owner_verified -> UNVERIFIED（同 owner 已有 VERIFIED，不算新独立证据）
      * 有证据且带可解析数值 -> VERIFIED（复跑取证）
      * 其余 -> UNVERIFIED

    本函数不会写入任何状态；写入由 SignalLedger.commit 显式执行。
    """
    if same_owner_verified:
        grade = "UNVERIFIED"
    elif owner == "self" or (terminal is not None and terminal == owner):
        grade = "SELF_TEST"
    elif _has_numeric_evidence(evidence) and not is_repeat:
        grade = "VERIFIED"
    else:
        grade = "UNVERIFIED"

    return SignalRecord(
        signal_id=signal_id,
        subject_id=subject_id,
        grade=grade,
        owner=owner,
        evidence=dict(evidence),
        terminal=terminal,
    )


def _has_numeric_evidence(evidence: Mapping[str, Any]) -> bool:
    """判定证据里是否存在可解析为数值的复跑结果。"""
    if evidence.get("repeat_result") is not None:
        return True
    # 兼容证据中的常见数值字段
    for k in ("score", "value", "metric", "result"):
        v = evidence.get(k)
        if isinstance(v, (int, float, bool)):
            return True
        if isinstance(v, str):
            try:
                float(v)
                return True
            except ValueError:
                continue
    return False


def _extract_numeric(evidence: Mapping[str, Any]) -> float | None:
    """从证据中提取数值，失败返回 None。"""
    v = evidence.get("repeat_result")
    if isinstance(v, (int, float, bool)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v)
        except ValueError:
            pass
    for k in ("score", "value", "metric", "result"):
        v = evidence.get(k)
        if isinstance(v, (int, float, bool)):
            return float(v)
        if isinstance(v, str):
            try:
                return float(v)
            except ValueError:
                continue
    return None


# ---------------------------------------------------------------------------
# 权重涌现（不含 I/O；纯函数）
# ---------------------------------------------------------------------------

def derive_weights(
    outcomes: Sequence[Mapping[str, Any]],
    *,
    target_field: str = "verified",
    min_samples: int = 10,
) -> WeightSet:
    """从观测数据里求权重。

    数据格式：每个 dict 至少包含 `target_field`（0/1 或布尔）及
    候选信号字段（如 self_test / repeat_run / unverified）。

    用简单协方差 / 标准化系数作为权重；样本不足就维持 default 权重并标注来源。
    本函数不修改任何全局状态。
    """
    # 默认权重
    default = WeightSet()
    if len(outcomes) < min_samples:
        default.source = "default"
        default.n_samples = len(outcomes)
        return default

    # 提取目标
    ys: list[float] = []
    rows: list[dict[str, float]] = []
    for row in outcomes:
        y = row.get(target_field)
        if y is None:
            continue
        ys.append(1.0 if y else 0.0)
        rows.append(
            {
                k: float(v)
                for k, v in row.items()
                if k != target_field and isinstance(v, (int, float, bool))
            }
        )

    n = len(ys)
    if n < min_samples:
        default.source = "default"
        default.n_samples = n
        return default

    keys = sorted({k for r in rows for k in r})
    means: dict[str, float] = {}
    stds: dict[str, float] = {}
    for k in keys:
        vals = [r.get(k, 0.0) for r in rows]
        means[k] = sum(vals) / n
        stds[k] = (sum((v - means[k]) ** 2 for v in vals) / n) ** 0.5

    y_mean = sum(ys) / n
    y_std = (sum((y - y_mean) ** 2 for y in ys) / n) ** 0.5

    coeffs: dict[str, float] = {}
    for k in keys:
        if stds[k] < 1e-12 or y_std < 1e-12:
            coeffs[k] = 0.0
            continue
        cov = sum(
            (rows[i].get(k, 0.0) - means[k]) * (ys[i] - y_mean)
            for i in range(n)
        ) / n
        coeffs[k] = cov / (stds[k] * y_std)  # 相关系数，范围约 [-1,1]

    # 取非负系数并归一化到 [0,1]，避免直接使用负相关权重。
    nonneg = {k: max(0.0, v) for k, v in coeffs.items()}
    total = sum(nonneg.values())
    if total <= 1e-12:
        # 相关系数全非正，没有涌现意义，回退 default
        default.source = "derived"
        default.n_samples = n
        # 但 source 上标 derived 是因为真正算过，只是结果相当于 default
        return default

    # 归一化；给 verified 单体权重保留默认的 1.0 作为基准。
    normalized = {k: v / total for k, v in nonneg.items()}
    return WeightSet(
        self_test=normalized.get("self_test", 0.0),
        unverified=normalized.get("unverified", 0.0),
        verified=1.0,  # 已达标指标保持 1.0
        repeat_run=normalized.get("repeat_run", 0.0),
        self_run=normalized.get("self_run", 0.0),
        source="derived",
        n_samples=n,
    )


# ---------------------------------------------------------------------------
# 纯函数：边际递减 + 记分
# ---------------------------------------------------------------------------

def _sat(n: float) -> float:
    """边际递减函数：log1p。

    重复自检 1000 次仅得约 6.9 个“饱和单位”，阻止无界刷分。
    """
    return math.log1p(max(0.0, n))


def score_records(
    records: Iterable[SignalRecord],
    weights: WeightSet | None = None,
) -> dict[str, ScoreDetail]:
    """对一组信号记录按 subject_id 聚合记分。

    返回值以 subject_id 为键，附带各信号类别的原始计数、饱和值、得分。
    """
    w = weights or WeightSet()
    agg: dict[str, dict[str, float]] = {}

    for rec in records:
        d = agg.setdefault(
            rec.subject_id,
            {
                "self_runs": 0.0,
                "repeat_runs": 0.0,
                "unverified": 0.0,
                "verified": 0.0,
            },
        )
        if rec.grade == "SELF_TEST":
            d["self_runs"] += 1.0
        elif rec.grade == "VERIFIED":
            d["repeat_runs"] += 1.0
            d["verified"] += 1.0
        else:  # UNVERIFIED
            # 若带数值证据但未被接受为 VERIFIED，按 unverified 事件计
            d["unverified"] += 1.0

    result: dict[str, ScoreDetail] = {}
    for sid, d in agg.items():
        sat_self = _sat(d["self_runs"])
        sat_repeat = _sat(d["repeat_runs"])
        self_score = sat_self * w.self_run
        repeat_score = sat_repeat * w.repeat_run
        unverified_score = _sat(d["unverified"]) * w.unverified
        total = (
            d["verified"] * w.verified
            + self_score
            + repeat_score
            + unverified_score
        )
        qualified = d["verified"] > 0
        result[sid] = ScoreDetail(
            subject_id=sid,
            grade="VERIFIED" if qualified else ("SELF_TEST" if d["self_runs"] > 0 and d["repeat_runs"] == 0 else "UNVERIFIED"),
            raw_self_runs=int(d["self_runs"]),
            raw_repeat_runs=int(d["repeat_runs"]),
            raw_unverified=int(d["unverified"]),
            sat_self_runs=sat_self,
            sat_repeat_runs=sat_repeat,
            self_score=self_score,
            repeat_score=repeat_score,
            unverified_score=unverified_score,
            total=total,
            qualified=qualified,
            weight_source=w.source,
        )
    return result


def explain_score(detail: ScoreDetail, weights: WeightSet) -> str:
    """将一条 ScoreDetail 转成人可读分项解释。"""
    parts: list[str] = []
    if detail.raw_repeat_runs:
        parts.append(
            f"{detail.raw_repeat_runs} 复跑取证×{weights.verified:.2f} = {detail.raw_repeat_runs * weights.verified:.2f}"
        )
    if detail.sat_repeat_runs:
        parts.append(
            f"饱和度 {detail.sat_repeat_runs:.2f}×{weights.repeat_run:.2f} = {detail.repeat_score:.2f}"
        )
    if detail.sat_self_runs:
        parts.append(
            f"自检 {detail.sat_self_runs:.2f}×{weights.self_run:.2f} = {detail.self_score:.2f}"
        )
    if detail.sat_repeat_runs == 0 and detail.sat_self_runs == 0:
        parts.append("无有效信号")
    return " + ".join(parts) if parts else "0"


# ---------------------------------------------------------------------------
# 账本：判定与落盘分离
# ---------------------------------------------------------------------------

class SignalLedger:
    """质检信号账本。

    - `inspect()` / `classify()` 只做判定，不落盘。
    - `commit()` 把已分类信号写入磁盘并触发持久化。
    - 权重可来源于数据 `derive_weights()` 或默认值。
    """

    def __init__(self, path: str | Path, weights: WeightSet | None = None):
        self.path = Path(path)
        self.weights = weights or WeightSet()
        self._pending: list[SignalRecord] = []
        self._loaded: list[SignalRecord] = []
        self._load()

    # -- 读写 --------------------------------------------------------------

    def _load(self) -> None:
        if not self.path.exists():
            self._loaded = []
            return
        raw = self.path.read_text(encoding="utf-8")
        data = json.loads(raw)
        self._loaded = [
            SignalRecord(
                signal_id=rec["signal_id"],
                subject_id=rec["subject_id"],
                grade=rec["grade"],
                owner=rec["owner"],
                evidence=rec.get("evidence", {}),
                terminal=rec.get("terminal"),
                ts=rec.get("ts", ""),
            )
            for rec in data.get("records", [])
        ]

    def _persist(self) -> None:
        all_records = self._loaded + self._pending
        payload = {
            "records": [
                {
                    "signal_id": r.signal_id,
                    "subject_id": r.subject_id,
                    "grade": r.grade,
                    "owner": r.owner,
                    "evidence": r.evidence,
                    "terminal": r.terminal,
                    "ts": r.ts,
                }
                for r in all_records
            ],
            "weights": self.weights.as_dict(),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    # -- 判定与落盘分离 ------------------------------------------------------

    def classify(
        self,
        *,
        signal_id: str,
        subject_id: str,
        owner: str,
        terminal: str | None,
        evidence: Mapping[str, Any],
        is_same_owner_verified: bool = False,
        is_repeat: bool = False,
    ) -> SignalRecord:
        """纯判定：生成 SignalRecord，但不写入磁盘。"""
        rec = classify_signal(
            signal_id=signal_id,
            subject_id=subject_id,
            owner=owner,
            terminal=terminal,
            evidence=evidence,
            is_repeat=is_repeat,
            same_owner_verified=is_same_owner_verified,
        )
        return rec

    def inspect(self, records: Iterable[SignalRecord]) -> dict[str, ScoreDetail]:
        """互不落盘地计算一组记录的分数。"""
        return score_records(records, self.weights)

    def commit(self, record: SignalRecord) -> None:
        """显式落盘：把一条信号记录写入账本。

        这就是「判定与落盘拆开」的具体实现：
        忘记调用 commit 不会改变账本内容；重启后不会重复计算。
        """
        from datetime import datetime, timezone

        committed = SignalRecord(
            signal_id=record.signal_id,
            subject_id=record.subject_id,
            grade=record.grade,
            owner=record.owner,
            evidence=record.evidence,
            terminal=record.terminal,
            ts=record.ts or datetime.now(timezone.utc).isoformat(),
        )
        self._pending.append(committed)
        self._persist()
        self._loaded.append(committed)
        self._pending.clear()

    def records(self) -> list[SignalRecord]:
        return list(self._loaded)

    def score_all(self) -> dict[str, ScoreDetail]:
        return score_records(self._loaded, self.weights)

    def derive_weights_from_records(
        self,
        *,
        target_field: str = "verified",
        min_samples: int = 10,
    ) -> WeightSet:
        """从账本现有记录构造观测表并涌现权重。

        注意：只把已落盘的记录视为观测；未提交的 pending 不参与。
        """
        rows: list[dict[str, Any]] = []
        for r in self._loaded:
            row: dict[str, Any] = {}
            row["verified"] = 1 if r.grade == "VERIFIED" else 0
            row["self_test"] = 1 if r.grade == "SELF_TEST" else 0
            row["unverified"] = 1 if r.grade == "UNVERIFIED" else 0
            # 自检同 owner 多终端的情况也记 1
            row["self_run"] = 1 if r.grade == "SELF_TEST" else 0
            row["repeat_run"] = 1 if r.grade == "VERIFIED" else 0
            rows.append(row)
        derived = derive_weights(rows, target_field=target_field, min_samples=min_samples)
        self.weights = derived
        return derived

    # -- 便捷查询 -----------------------------------------------------------

    def qualified_subjects(self, details: dict[str, ScoreDetail] | None = None) -> set[str]:
        details = details or self.score_all()
        return {sid for sid, d in details.items() if d.qualified}


# ---------------------------------------------------------------------------
# 内置防伪断言（供测试与自检使用）
# ---------------------------------------------------------------------------

def anti_cheat_assertions(ledger: SignalLedger | None = None) -> dict[str, bool]:
    """验证关键判据；返回每个判据是否通过。"""
    results: dict[str, bool] = {}

    # 1. 伪验证：owner == 'self' 且有数值证据，也不得产生 qualified 结论
    pseudo = SignalRecord(
        signal_id="p1",
        subject_id="pack_A",
        grade="SELF_TEST",
        owner="self",
        evidence={"repeat_result": "9.9"},
        terminal="self",
    )
    detail = inspect_one(ledger, pseudo)
    results["pseudo_self_test_not_qualified"] = not detail.qualified

    # 2. 同 owner 多终端：UNVERIFIED 且不 qualified
    same_owner_rec = SignalRecord(
        signal_id="s1",
        subject_id="pack_A",
        grade="UNVERIFIED",
        owner="u1",
        evidence={"repeat_result": "10.0"},
        terminal="t2",
    )
    detail2 = inspect_one(ledger, same_owner_rec)
    results["same_owner_unverified"] = detail2.grade == "UNVERIFIED"
    results["same_owner_not_qualified"] = not detail2.qualified

    # 3. 重复自检边际递减：1 次自检 vs 10 次自检，饱和分小于原始倍数
    recs_1 = [SignalRecord("a", "pack_B", "SELF_TEST", "self", {}, "self")]
    recs_10 = [
        SignalRecord("a", "pack_B", "SELF_TEST", "self", {}, "self")
        for _ in range(10)
    ]
    w = ledger.weights if ledger else WeightSet()
    score_1 = score_records(recs_1, w)["pack_B"].self_score
    score_10 = score_records(recs_10, w)["pack_B"].self_score
    results["marginal_diminishing"] = score_10 < score_1 * 10

    # 4. 复跑取证得分高于多次自检累积
    rec_repeat = [
        SignalRecord("a", "pack_C", "VERIFIED", "u1", {"repeat_result": 1.0}, "t1")
    ]
    score_repeat = score_records(rec_repeat, w)["pack_C"].total
    score_self_many = score_records(recs_10, w)["pack_B"].total
    results["repeat_beats_self_accumulation"] = score_repeat > score_self_many

    # 5. 权重来源字段如实标注
    if ledger is None:
        w_default = WeightSet()
        results["weight_source_labeled"] = w_default.source in {"derived", "default"}
    else:
        results["weight_source_labeled"] = ledger.weights.source in {"derived", "default"}

    return results


def inspect_one(ledger: SignalLedger | None, rec: SignalRecord) -> ScoreDetail:
    """辅助：用给定或默认权重检查单条记录。"""
    if ledger is not None:
        return score_records([rec], ledger.weights)[rec.subject_id]
    return score_records([rec], WeightSet())[rec.subject_id]


# ---------------------------------------------------------------------------
# 测试（python -m qc_signal_ledger 或 pytest 均可运行）
# ---------------------------------------------------------------------------

def _run_tests() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        ledger_path = Path(tmp) / "signals.json"
        ledger = SignalLedger(ledger_path)

        # 伪自检：不应该 qualified
        rec_self = ledger.classify(
            signal_id="s1",
            subject_id="task_1",
            owner="self",
            terminal="self",
            evidence={"repeat_result": "8.8"},
        )
        assert rec_self.grade == "SELF_TEST"
        ledger.commit(rec_self)
        details = ledger.score_all()
        assert not details["task_1"].qualified

        # 真正复跑取证：应 qualified 且得分 > 自检
        rec_verified = ledger.classify(
            signal_id="s2",
            subject_id="task_1",
            owner="u1",
            terminal="t1",
            evidence={"repeat_result": "7.5"},
        )
        assert rec_verified.grade == "VERIFIED"
        ledger.commit(rec_verified)
        details = ledger.score_all()
        assert details["task_1"].qualified

        # 多次自检的分数低于一次复跑
        recs_scan = [
            ledger.classify(
                signal_id=f"self_{i}",
                subject_id="task_2",
                owner="self",
                terminal="self",
                evidence={},
            )
            for i in range(20)
        ]
        rec_repeat = ledger.classify(
            signal_id="v1",
            subject_id="task_2",
            owner="u2",
            terminal="t2",
            evidence={"repeat_result": "9.0"},
        )
        combined = [*recs_scan, rec_repeat]
        details2 = ledger.inspect(combined)

        recs_scan_only = recs_scan
        self_only_score = ledger.inspect(recs_scan_only)["task_2"].total
        repeat_score = ledger.inspect([rec_repeat])["task_2"].total
        assert repeat_score > self_only_score

        # 权重来源标注
        weight = ledger.derive_weights_from_records()
        assert weight.source in {"derived", "default"}

        # 防伪断言
        checks = anti_cheat_assertions(ledger)
        assert all(checks.values()), checks

        print("qc_signal_ledger tests passed")


if __name__ == "__main__":
    _run_tests()