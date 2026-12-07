#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Self-test for the qc_signal_ledger package.

Exercises real code paths in qc_signal_ledger.py and verifies the
documentation files referenced by the package contract.
"""

import sys
from pathlib import Path

from qc_signal_ledger import (
    EvidenceGrade,
    LedgerState,
    QCSignalLedger,
    Signal,
)


PACKAGE_DIR = Path(__file__).resolve().parent


def _check_docs() -> None:
    """Verify that required marker documents exist and contain required markers."""
    required_files = [
        "delivery_report_template.md",
        "grade_mapping.md",
        "qc_signal_ledger.py",
    ]
    for fname in required_files:
        fpath = PACKAGE_DIR / fname
        if not fpath.exists():
            print(f"[CHECK] FAIL docs - missing file: {fname}")
            sys.exit(1)

    grade_mapping = (PACKAGE_DIR / "grade_mapping.md").read_text(encoding="utf-8")
    for marker in ["UNVERIFIED", "SELF_TEST", "EXTERNAL"]:
        if marker not in grade_mapping:
            print(f"[CHECK] FAIL docs - grade_mapping.md missing marker: {marker}")
            sys.exit(1)

    template = (PACKAGE_DIR / "delivery_report_template.md").read_text(encoding="utf-8")
    if "{{" not in template or "}}" not in template:
        print("[CHECK] FAIL docs - delivery_report_template.md missing placeholders")
        sys.exit(1)

    print("[CHECK] PASS docs")


def _check_default_state() -> None:
    """Fresh ledger must have no entries and state ACTIVE."""
    ledger = QCSignalLedger()
    if ledger.state != LedgerState.ACTIVE:
        print(f"[CHECK] FAIL default_state - state={ledger.state}")
        sys.exit(1)
    if len(ledger.entries) != 0:
        print(f"[CHECK] FAIL default_state - expected 0 entries, got {len(ledger.entries)}")
        sys.exit(1)
    print("[CHECK] PASS default_state")


def _check_signal_creation() -> None:
    """Signal construction stores all fields correctly."""
    sig = Signal(
        task_id="task-001",
        item_id="sentence-3",
        evidence="连接词密度 2.1 次/千字",
        grade=EvidenceGrade.SELF_TEST,
        score=0.5,
        weight_source="default",
    )
    checks = [
        sig.task_id == "task-001",
        sig.item_id == "sentence-3",
        sig.grade == EvidenceGrade.SELF_TEST,
        abs(sig.score - 0.5) < 1e-9,
        sig.weight_source == "default",
    ]
    if not all(checks):
        print(f"[CHECK] FAIL signal_creation - {sig}")
        sys.exit(1)
    print("[CHECK] PASS signal_creation")


def _check_grade_distinction() -> None:
    """UNVERIFIED and SELF_TEST must never be treated as validated."""
    ledger = QCSignalLedger()
    ledger.add_signal(
        Signal(
            task_id="task-002",
            item_id="item-1",
            evidence="主观判断：应该没问题",
            grade=EvidenceGrade.UNVERIFIED,
            score=1.0,
            weight_source="default",
        )
    )
    ledger.add_signal(
        Signal(
            task_id="task-002",
            item_id="item-2",
            evidence="我自己又看了一遍，没问题",
            grade=EvidenceGrade.SELF_TEST,
            score=1.0,
            weight_source="default",
        )
    )
    # Neither of these should produce a validated/accepted conclusion.
    for entry in ledger.entries:
        if entry.signal.grade in (EvidenceGrade.UNVERIFIED, EvidenceGrade.SELF_TEST):
            if entry.state == LedgerState.VALIDATED:
                print(
                    f"[CHECK] FAIL grade_distinction - {entry.signal.grade.value} "
                    "was incorrectly marked VALIDATED"
                )
                sys.exit(1)
    # No CONFIRMED score aggregation should ever be produced solely by these.
    if ledger.aggregate_scores().get("task-002", {}).get("confirmed") is not None:
        print("[CHECK] FAIL grade_distinction - confirmed score derived from fake grades")
        sys.exit(1)
    print("[CHECK] PASS grade_distinction")


def _check_rerun_lower_than_numeric_rerun() -> None:
    """Repeated self-checks must score lower than one numeric rerun."""
    ledger = QCSignalLedger()

    # Three SELF_TEST signals: same item, same evidence, same score.
    for i in range(3):
        ledger.add_signal(
            Signal(
                task_id="task-003",
                item_id="item-1",
                evidence="自检：连接词已清理",
                grade=EvidenceGrade.SELF_TEST,
                score=0.4,
                weight_source="default",
            )
        )

    # One numeric rerun with concrete measurement.
    ledger.add_signal(
        Signal(
            task_id="task-003",
            item_id="item-1",
            evidence="连接词密度 0.8 次/千字（复跑 detect.py）",
            grade=EvidenceGrade.EXTERNAL,
            score=0.9,
            weight_source="derived",
        )
    )

    agg = ledger.aggregate_scores()
    task_scores = agg.get("task-003", {})
    self_test_cumulative = task_scores.get("self_test_cumulative")
    external_score = task_scores.get("external_max")

    if self_test_cumulative is None or external_score is None:
        print(
            f"[CHECK] FAIL rerun_weight - missing scores: "
            f"{task_scores}"
        )
        sys.exit(1)

    # Cumulative self-test score from 3 repeats must be lower than the
    # single external numeric score.
    if self_test_cumulative >= external_score:
        print(
            f"[CHECK] FAIL rerun_weight - self_test_cumulative="
            f"{self_test_cumulative:.3f} >= external={external_score:.3f}"
        )
        sys.exit(1)
    print("[CHECK] PASS rerun_weight")


def _check_weight_source_labeling() -> None:
    """All weight sources must be exactly 'derived' or 'default'."""
    ledger = QCSignalLedger()
    valid_sources = {"derived", "default"}

    # Add a few signals with both valid sources.
    ledger.add_signal(
        Signal(
            task_id="task-004",
            item_id="item-1",
            evidence="数值复跑",
            grade=EvidenceGrade.EXTERNAL,
            score=0.8,
            weight_source="derived",
        )
    )
    ledger.add_signal(
        Signal(
            task_id="task-004",
            item_id="item-2",
            evidence="默认权重复检",
            grade=EvidenceGrade.SELF_TEST,
            score=0.3,
            weight_source="default",
        )
    )

    for entry in ledger.entries:
        if entry.signal.weight_source not in valid_sources:
            print(
                f"[CHECK] FAIL weight_source - invalid source: "
                f"{entry.signal.weight_source}"
            )
            sys.exit(1)
    # Also reject invalid sources at construction time.
    try:
        Signal(
            task_id="task-005",
            item_id="item-1",
            evidence="bad source",
            grade=EvidenceGrade.SELF_TEST,
            score=0.1,
            weight_source="invented",
        )
    except ValueError:
        pass  # expected
    else:
        print("[CHECK] FAIL weight_source - invalid source not rejected")
        sys.exit(1)
    print("[CHECK] PASS weight_source")


def _check_marginal_decay() -> None:
    """Marginal contribution of repeated self-checks must decrease."""
    ledger = QCSignalLedger()
    scores = []
    for i in range(5):
        ledger.add_signal(
            Signal(
                task_id="task-006",
                item_id="item-1",
                evidence=f"第 {i+1} 次自检",
                grade=EvidenceGrade.SELF_TEST,
                score=0.4,
                weight_source="default",
            )
        )
        agg = ledger.aggregate_scores()
        task_agg = agg.get("task-006", {})
        cumulative = task_agg.get("self_test_cumulative", 0)
        scores.append(cumulative)

    # Marginal increases: each new self-check adds less than the previous.
    margins = [scores[0]]
    for i in range(1, len(scores)):
        margins.append(scores[i] - scores[i-1])

    # Check monotonic non-increasing margins (allow exact equality for simplicity).
    for i in range(1, len(margins)):
        if margins[i] > margins[i-1]:
            print(
                f"[CHECK] FAIL marginal_decay - margins not decreasing: "
                f"{margins}"
            )
            sys.exit(1)
    print("[CHECK] PASS marginal_decay")


def _check_baseline_failure() -> None:
    """The old baseline approach (bare self-declaration) must NOT pass validation."""
    ledger = QCSignalLedger()
    # Simulate a naive baseline: a single unchecked checkmark with no evidence.
    ledger.add_signal(
        Signal(
            task_id="task-007",
            item_id="item-1",
            evidence="[x] 已检查",
            grade=EvidenceGrade.UNVERIFIED,
            score=1.0,
            weight_source="default",
        )
    )
    agg = ledger.aggregate_scores()
    task_agg = agg.get("task-007", {})
    if task_agg.get("validated"):
        print("[CHECK] FAIL baseline - bare checkmark was validated")
        sys.exit(1)
    print("[CHECK] PASS baseline")


def _run_all_checks() -> None:
    _check_docs()
    _check_default_state()
    _check_signal_creation()
    _check_grade_distinction()
    _check_rerun_lower_than_numeric_rerun()
    _check_weight_source_labeling()
    _check_marginal_decay()
    _check_baseline_failure()


if __name__ == "__main__":
    try:
        _run_all_checks()
    except Exception as exc:  # noqa: BLE001 - selftest should not crash
        print(f"[CHECK] FAIL unexpected - {type(exc).__name__}: {exc}")
        sys.exit(1)
    sys.exit(0)