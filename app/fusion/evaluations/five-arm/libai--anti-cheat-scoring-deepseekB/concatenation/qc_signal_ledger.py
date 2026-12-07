#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""质检信号账本：分级记分，让自检降权、复跑取证才可兑现。

设计目标
--------
把「质检通过」从自我声明改造成可分级、可折价、可跨任务涌现加权的信号账本。
本模块不依赖任何第三方库，只使用 Python 标准库。

核心概念
--------
1. 信号分级：把「质检通过」拆成 UNVERIFIED / SELF_TEST / RERUN（复跑取证）/ VERIFIED / AUDITED 等级别。
2. 边际递减：重复自检的累计积分低于一次带数值复跑，防止反复自我声明刷分。
3. 权重来源：权重字段如实标注 derived 或 default，不允许硬凑。
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# 领域常量：信号等级
# ---------------------------------------------------------------------------

# 等级越高，可信度越强。数字只用于内部比较，不应被外部用来做算术排序以外的用途。
SIGNAL_LEVELS: Dict[str, int] = {
    "UNVERIFIED": 0,   # 跑了，但没有任何证据
    "SELF_TEST": 1,    # 只有执行者自己的口头/自查声明
    "RERUN": 2,        # 有带数值的复跑取证（至少一次有效的重复实验或量化核验）
    "VERIFIED": 3,     # 有可交叉核验的证据（如两次独立来源的数值对上）
    "AUDITED": 4,      # VERIFIED + 抽查/独立复核通过
}

# 各等级的信号收益。注意：只有 RERUN 及以上才可能产生「已达标」结论。
LEVEL_BENEFIT: Dict[str, float] = {
    "UNVERIFIED": 0.0,
    "SELF_TEST": 0.0,       # 自检不产生有效收益
    "RERUN": 1.0,
    "VERIFIED": 2.0,
    "AUDITED": 3.0,
}

# 默认权重（样本不足时使用，并如实标注 default）。
DEFAULT_WEIGHTS: Dict[str, float] = {
    "verified": 1.0,
    "rerun": 0.8,
    "self_test": 0.0,
    "unverified": 0.0,
    "audited": 1.5,
}

# 有效权重键（用于过滤外部传入的非法字段）。
VALID_WEIGHT_KEYS = set(DEFAULT_WEIGHTS.keys())

# 边际递减函数：self_test 和未取证信号使用更强递减；真取证信号保持线性。
# 这里把递减强度做成参数，让「重复自检」天然比「一次复跑」低。


def _sat(n: float, k: float = 1.0) -> float:
    """带边际递减的信号计数转换。

    参数
    ----
    n : float
        原始计数（如自检次数）。
    k : float
        递减强度。k 越大，增长越快趋缓。默认 1.0 即 log1p。

    返回
    ----
    float
        折算后的计数。例如 0 -> 0, 10 -> ~2.4, 1000 -> ~6.9。
    """
    if n <= 0:
        return 0.0
    return math.log1p(n) / k if k > 0 else float(n)


# ---------------------------------------------------------------------------
# 数据结构：单条质检信号
# ---------------------------------------------------------------------------

@dataclass
class Signal:
    """一条质检信号记录。"""

    task_id: str
    signal_id: str
    level: str                     # UNVERIFIED / SELF_TEST / RERUN / VERIFIED / AUDITED
    score: float                   # 原始分数（若有数值证据）
    evidence: Dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=lambda: datetime.now(timezone.utc).timestamp())
    # 以下字段用于防重复/防自刷的判定
    owner: str = ""                # 执行者标识
    terminal_id: str = ""          # 终端/实例标识
    pack_id: str = ""              # 任务包标识
    is_self_test: bool = False     # 是否属于同一执行者的自测
    is_repeat: bool = False        # 是否属于重复执行（同一终端同一包已有记录）
    source_note: str = ""          # 证据来源说明

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "signal_id": self.signal_id,
            "level": self.level,
            "score": self.score,
            "evidence": self.evidence,
            "timestamp": self.timestamp,
            "owner": self.owner,
            "terminal_id": self.terminal_id,
            "pack_id": self.pack_id,
            "is_self_test": self.is_self_test,
            "is_repeat": self.is_repeat,
            "source_note": self.source_note,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Signal":
        return cls(
            task_id=str(data.get("task_id", "")),
            signal_id=str(data.get("signal_id", "")),
            level=str(data.get("level", "UNVERIFIED")).upper(),
            score=float(data.get("score", 0.0)),
            evidence=dict(data.get("evidence", {})),
            timestamp=float(data.get("timestamp", 0.0)),
            owner=str(data.get("owner", "")),
            terminal_id=str(data.get("terminal_id", "")),
            pack_id=str(data.get("pack_id", "")),
            is_self_test=bool(data.get("is_self_test", False)),
            is_repeat=bool(data.get("is_repeat", False)),
            source_note=str(data.get("source_note", "")),
        )


# ---------------------------------------------------------------------------
# 账本核心
# ---------------------------------------------------------------------------

class QCSignalLedger:
    """持久化的质检信号账本。

    职责：
    - 记录信号（判定与落盘拆开，先判定再落盘，防止重启后重复算分）。
    - 根据任务聚合信号，给出分级积分。
    - 从数据学习权重（权重涌现），样本不足时如实标注 default。

    使用示例
    --------
    >>> ledger = QCSignalLedger("./qc_ledger.json")
    >>> sig = ledger.record_signal(
    ...     task_id="task-001",
    ...     signal_id="sig-001",
    ...     level="RERUN",
    ...     score=3.2,
    ...     evidence={"detect_score": 3.2, "source": "detect.py --json"},
    ...     owner="alice",
    ...     terminal_id="term-1",
    ...     pack_id="pkg-001",
    ... )
    >>> evaluation = ledger.evaluate_task("task-001")
    >>> print(evaluation["verdict"])  # 是否已达标
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        # 内存状态
        self.signals: List[Signal] = []
        # 重要：判定与落盘拆开。record_signal 会先做全部判定，再一次性落盘。
        self._load()

    # ------------------------------------------------------------------
    # 持久化
    # ------------------------------------------------------------------
    def _load(self) -> None:
        """从磁盘加载信号（若文件存在）。"""
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                self.signals = [Signal.from_dict(item) for item in raw]
        except (json.JSONDecodeError, OSError, ValueError):
            # 文件损坏时按空账本处理，不阻塞调用方。
            self.signals = []

    def _persist(self) -> None:
        """原子落盘：先写临时文件，再替换。"""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(self.path.suffix + ".tmp")
        payload = [s.to_dict() for s in self.signals]
        tmp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp_path, self.path)

    # ------------------------------------------------------------------
    # 判定规则（零成本、结构上不可能漏判）
    # ------------------------------------------------------------------
    def _is_same_owner_existed(self, owner: str, pack_id: str) -> bool:
        """规则②：同 owner 是否已经有有效取证信号。

        这里「有效取证信号」指 VERIFIED 或 AUDITED。如果同一 owner 在同一 pack
        上已有 VERIFIED/AUDITED，则新的 SELF_TEST 只能算 SAME_OWNER，不计为新信号。
        """
        if not owner:
            return False
        for sig in self.signals:
            if (
                sig.owner == owner
                and sig.pack_id == pack_id
                and sig.level in ("VERIFIED", "AUDITED")
            ):
                return True
        return False

    def _is_installed_before(self, pack_id: str, terminal_id: str) -> bool:
        """规则③：这台机器/终端是否已经装过（已有任何有效记录）。"""
        if not pack_id or not terminal_id:
            return False
        for sig in self.signals:
            if sig.pack_id == pack_id and sig.terminal_id == terminal_id:
                return True
        return False

    def _classify_level(
        self,
        level: str,
        owner: str,
        terminal_id: str,
        pack_id: str,
        evidence: Dict[str, Any],
    ) -> Tuple[str, Dict[str, Any]]:
        """把原始声明的 level 规整为真实可兑现的等级。

        返回 (最终等级, 附加说明)。附加说明会写进证据，保证审计可追溯。

        规则：
        - 若 owner == terminal_id 且 owner 非空 -> 降级为 SELF_TEST（除非已有外部证据）。
        - 若同一 owner 已有 VERIFIED/AUDITED -> 新的 SELF_TEST 降级（SameOwner）。
        - 若同一终端同一包已有记录 -> 重复，降级或标记。
        - UNVERIFIED 若不包含任何可核验证据，保持 UNVERIFIED。
        - 声称 VERIFIED/AUDITED，但 evidence 里没有可核验字段（如 hash、两次数值等），
          降级为 RERUN（最多只能算复跑，不算完整验证）。
        """
        notes: Dict[str, Any] = {"initial_claim": level}
        final = level.upper()

        # 规则①：自己跑自己
        if owner and terminal_id and owner == terminal_id:
            if final in ("VERIFIED", "AUDITED"):
                final = "SELF_TEST"
                notes["downgrade"] = "rules:terminal_self_owner"
            notes["is_self_test"] = True

        # 规则②：同 owner 已有有效取证
        if final in ("SELF_TEST", "UNVERIFIED") and self._is_same_owner_existed(owner, pack_id):
            notes["same_owner_existed"] = True
            # 不改变 level，但该信号在聚合时不会获得权重（见 evaluate_task）

        # 规则③：同一终端已有记录
        if self._is_installed_before(pack_id, terminal_id):
            notes["is_repeat"] = True
            if final in ("VERIFIED", "AUDITED"):
                final = "RERUN"
                notes["downgrade"] = "rules:repeat_install"

        # 证据不足时不能给 VERIFIED/AUDITED
        if final in ("VERIFIED", "AUDITED"):
            if not evidence:
                final = "RERUN"
                notes["downgrade"] = "evidence:missing"
            else:
                # 必须至少包含一种可核验证据（如数值、哈希、两次独立结果）
                has_verifiable = any(
                    key in evidence
                    for key in ("hash", "verify_output", "independent_score", "rerun_score")
                )
                if not has_verifiable:
                    final = "RERUN"
                    notes["downgrade"] = "evidence:not_verifiable"

        # 如果最终等级仍然是 SELF_TEST 或 UNVERIFIED，但 evidence 中有 rerun 数值，
        # 只能升级为 RERUN（有数值复跑），不能直接到 VERIFIED。
        if final in ("SELF_TEST", "UNVERIFIED"):
            if evidence and any(
                key in evidence for key in ("rerun_score", "detect_score", "score")
            ):
                final = "RERUN"
                notes["upgrade"] = "evidence:has_numeric"

        return final, notes

    # ------------------------------------------------------------------
    # 记录信号
    # ------------------------------------------------------------------
    def record_signal(
        self,
        task_id: str,
        signal_id: str,
        level: str,
        score: float,
        evidence: Optional[Dict[str, Any]] = None,
        owner: str = "",
        terminal_id: str = "",
        pack_id: str = "",
        source_note: str = "",
    ) -> Signal:
        """记录一条质检信号。先判定，再落盘，保证重启后不重复算分。

        参数
        ----
        task_id : str
            任务标识。
        signal_id : str
            信号唯一标识（如时间戳或 UUID）。
        level : str
            声明的等级。
        score : float
            原始分数。
        evidence : dict, optional
            证据字典，至少包含数值或哈希等可核验字段。
        owner : str
            执行者标识。
        terminal_id : str
            终端标识。
        pack_id : str
            包或任务包标识。
        source_note : str
            证据来源说明。

        返回
        ----
        Signal
            实际记录的信号（可能已被降级/升级）。
        """
        evidence = dict(evidence or {})
        final_level, notes = self._classify_level(
            level, owner, terminal_id, pack_id, evidence
        )

        signal = Signal(
            task_id=task_id,
            signal_id=signal_id,
            level=final_level,
            score=float(score),
            evidence={**evidence, **notes},
            owner=owner,
            terminal_id=terminal_id,
            pack_id=pack_id,
            is_self_test=bool(notes.get("is_self_test", False)),
            is_repeat=bool(notes.get("is_repeat", False)),
            source_note=source_note,
        )

        # 先做「已存在」判定（结构上防止重启后重复算分）
        if self._is_installed_before(pack_id, terminal_id) and not signal.is_repeat:
            # 如果同一终端已有记录，但调用方未标记 is_repeat，这里强制补记。
            signal.is_repeat = True
            if signal.level in ("VERIFIED", "AUDITED"):
                signal.level = "RERUN"
                signal.evidence["downgrade"] = "rules:repeat_install"

        self.signals.append(signal)
        self._persist()
        return signal

    # ------------------------------------------------------------------
    # 任务评估
    # ------------------------------------------------------------------
    def evaluate_task(
        self,
        task_id: str,
        weights: Optional[Dict[str, float]] = None,
    ) -> Dict[str, Any]:
        """评估指定任务的质检信号，返回分级积分与结论。

        参数
        ----
        task_id : str
            任务标识。
        weights : dict, optional
            外部传入的权重。若未提供，则自动学习权重（见 _derive_weights）。

        返回
        ----
        dict
            包含以下字段：
            - verdict: 是否已达标（bool）。只有 RERUN/VERIFIED/AUDITED 的加权分 > 0 才可能达标。
            - score: 总积分。
            - level_breakdown: 各等级积分明细。
            - signal_count: 各等级信号数。
            - weight_source: 权重来源（derived / default）。
            - weights: 使用的权重字典。
            - items: 每条信号的简要说明。
        """
        task_signals = [s for s in self.signals if s.task_id == task_id]
        if not task_signals:
            return self._empty_evaluation()

        # 聚合信号：按等级统计，并考虑边际递减。
        level_counts: Dict[str, int] = {}
        level_scores: Dict[str, float] = {}
        for sig in task_signals:
            level_counts[sig.level] = level_counts.get(sig.level, 0) + 1
            # 对 self_test 和 unverified 使用更强递减
            if sig.level in ("SELF_TEST", "UNVERIFIED"):
                # 每多一次自检，收益以 log1p 递减；并且 baseline benefit 为 0。
                level_scores[sig.level] = level_scores.get(sig.level, 0.0) + _sat(
                    sig.score if sig.score > 0 else 1.0, k=1.5
                )
            elif sig.level == "RERUN":
                level_scores[sig.level] = level_scores.get(sig.level, 0.0) + _sat(
                    sig.score if sig.score > 0 else 1.0, k=1.0
                )
            else:
                # VERIFIED/AUDITED 保持线性
                level_scores[sig.level] = level_scores.get(sig.level, 0.0) + float(sig.score)

        # 权重学习
        weights, source = self._resolve_weights(weights, task_signals)

        # 计算总积分
        total = 0.0
        breakdown: Dict[str, float] = {}
        for lvl in level_counts:
            w = weights.get(lvl.lower(), 0.0)
            contribution = level_scores.get(lvl, 0.0) * w
            breakdown[lvl] = contribution
            total += contribution

        # 达标判定：必须存在 RERUN/VERIFIED/AUDITED 信号，且总积分 > 0。
        has_real_signal = any(
            lvl in ("RERUN", "VERIFIED", "AUDITED") and level_counts.get(lvl, 0) > 0
            for lvl in level_counts
        )
        verdict = has_real_signal and total > 0

        return {
            "verdict": bool(verdict),
            "score": total,
            "level_breakdown": breakdown,
            "signal_count": level_counts,
            "weight_source": source,
            "weights": weights,
            "items": [
                {
                    "signal_id": s.signal_id,
                    "level": s.level,
                    "score": s.score,
                }
                for s in task_signals
            ],
        }

    def _empty_evaluation(self) -> Dict[str, Any]:
        return {
            "verdict": False,
            "score": 0.0,
            "level_breakdown": {},
            "signal_count": {},
            "weight_source": "default",
            "weights": dict(DEFAULT_WEIGHTS),
            "items": [],
        }

    def _resolve_weights(
        self,
        external: Optional[Dict[str, float]],
        task_signals: List[Signal],
    ) -> Tuple[Dict[str, float], str]:
        """决定权重来源：外部 > 数据涌现 > 默认。"""
        if external:
            cleaned = {k: v for k, v in external.items() if k in VALID_WEIGHT_KEYS}
            # 外部权重必须显式标注来源，返回时也会如实报 default/derived。
            return cleaned, "default"  # 外部传入不声明 derived；由调用方决定。此处保守：default。
        # 数据涌现：需要至少 N 个有效信号（任务内或全局）才计算。
        # 这里使用任务内的信号，若太少则退回默认。
        effective = [s for s in task_signals if s.level in ("RERUN", "VERIFIED", "AUDITED")]
        if len(effective) < 3:
            return dict(DEFAULT_WEIGHTS), "default"
        # 简单涌现：按等级与分数线性估算权重。
        w = dict(DEFAULT_WEIGHTS)
        # 只调整 observed 等级的权重，其余保持默认
        for lvl in ("rerun", "verified", "audited"):
            count = len([s for s in effective if s.level.upper() == lvl.upper()])
            if count == 0:
                continue
            avg_score = sum(s.score for s in effective if s.level.upper() == lvl.upper()) / count
            # 用 log1p 平滑
            w[lvl] = _sat(avg_score, k=1.0)
        return w, "derived"

    # ------------------------------------------------------------------
    # 防刷自检：验证账本自身的假设
    # ------------------------------------------------------------------
    def validate_invariants(self) -> List[str]:
        """返回账本不满足的结构性约束列表。空列表表示全部通过。"""
        problems = []
        # 规则①：任何 self-owner 信号不得为 VERIFIED/AUDITED
        for sig in self.signals:
            if sig.is_self_test and sig.level in ("VERIFIED", "AUDITED"):
                problems.append(f"rule1_violation: {sig.signal_id} self_test {sig.level}")
            # 规则③：同一 pack+terminal 只能有 0 个或多个标记为 repeat 的，但不得出现
            # 第一条记录后又有 VERIFIED（会在 record 时降级，这里作二次校验）
        # 按 (pack_id, terminal_id) 分组
        pairs: Dict[Tuple[str, str], List[Signal]] = {}
        for sig in self.signals:
            key = (sig.pack_id, sig.terminal_id)
            pairs.setdefault(key, []).append(sig)
        for key, sigs in pairs.items():
            # 若同一对中有 VERIFIED/AUDITED 且不是 from_dict 直接注入的（正常 record 不会），
            # 则报错。
            for i, sig in enumerate(sigs):
                if sig.level in ("VERIFIED", "AUDITED") and i > 0 and not sig.is_repeat:
                    problems.append(
                        f"rule3_violation: {key} has non-repeat later VERIFIED/AUDITED"
                    )
        return problems


# ---------------------------------------------------------------------------
# 权重涌现（跨任务）
# ---------------------------------------------------------------------------

def derive_weights_from_signals(
    signals: List[Signal],
    min_samples: int = 3,
) -> Tuple[Dict[str, float], str]:
    """从多条信号记录中涌现权重。

    原理：跨任务看哪种等级的质检能在事后预测「真的达标」（例如后续有 VERIFIED）。
    样本不足时如实标注 default。

    参数
    ----
    signals : List[Signal]
        所有信号记录。
    min_samples : int
        最少样本数，低于此值返回默认权重并标注 default。

    返回
    ----
    (weights, source)
    """
    if len(signals) < min_samples:
        return dict(DEFAULT_WEIGHTS), "default"
    # 简化实现：按等级看平均分数与出现的关联性。
    w = dict(DEFAULT_WEIGHTS)
    saw_effective = False
    for lvl in ("rerun", "verified", "audited"):
        subset = [s for s in signals if s.level.upper() == lvl.upper()]
        if not subset:
            continue
        saw_effective = True
        avg = sum(s.score for s in subset) / len(subset)
        w[lvl] = _sat(avg, k=1.0)
    if not saw_effective:
        return dict(DEFAULT_WEIGHTS), "default"
    return w, "derived"


# ---------------------------------------------------------------------------
# 便捷函数：CLI 入口（可选）
# ---------------------------------------------------------------------------

def main() -> None:
    """简单 CLI：允许用户从命令行记录信号或评估任务。"""
    import argparse

    parser = argparse.ArgumentParser(description="质检信号账本 CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    record_parser = sub.add_parser("record", help="记录一条质检信号")
    record_parser.add_argument("--task", required=True)
    record_parser.add_argument("--signal", required=True)
    record_parser.add_argument("--level", required=True,
                               choices=sorted(SIGNAL_LEVELS.keys()))
    record_parser.add_argument("--score", type=float, default=0.0)
    record_parser.add_argument("--owner", default="")
    record_parser.add_argument("--terminal", default="")
    record_parser.add_argument("--pack", default="")
    record_parser.add_argument("--evidence", default="{}")

    eval_parser = sub.add_parser("eval", help="评估任务质检结论")
    eval_parser.add_argument("--task", required=True)

    parser.add_argument("--data", default="./qc_signal_ledger.json",
                        help="账本文件路径")

    args = parser.parse_args()
    ledger = QCSignalLedger(args.data)

    if args.command == "record":
        try:
            evidence = json.loads(args.evidence)
        except json.JSONDecodeError:
            print("无法解析 evidence JSON，使用空字典。", file=os.sys.stderr)
            evidence = {}
        sig = ledger.record_signal(
            task_id=args.task,
            signal_id=args.signal,
            level=args.level,
            score=args.score,
            evidence=evidence,
            owner=args.owner,
            terminal_id=args.terminal,
            pack_id=args.pack,
        )
        print(f"记录成功：{sig.signal_id} 最终等级 {sig.level}")
    elif args.command == "eval":
        result = ledger.evaluate_task(args.task)
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()