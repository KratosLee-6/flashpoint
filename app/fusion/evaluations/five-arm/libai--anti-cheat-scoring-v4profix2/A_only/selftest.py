#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test for the qc-signal-ledger package.

Imports and exercises every public function in qc_signal_ledger.py using
synthetic data. Prints one [CHECK] line per assertion; exits 0 only when all
checks pass.
"""

from __future__ import annotations

import io
import sys
from contextlib import redirect_stderr, redirect_stdout
from typing import List

from qc_signal_ledger import (
    GRADE_INDEPENDENT_REVIEW,
    GRADE_SELF_TEST,
    GRADE_UNVERIFIED,
    QcSignalLedger,
    Signal,
    TaskLedger,
    create_independent_review_signal,
    create_numeric_rerun_signal,
    create_script_signal,
    create_self_test_signal,
    create_unverified_signal,
    grade_rank,
)


def check(name: str, condition: bool, reason: str = "") -> bool:
    """Print a single consistent check line and return the condition."""
    if condition:
        print(f"[CHECK] PASS {name}")
    else:
        suffix = f" - {reason}" if reason else ""
        print(f"[CHECK] FAIL {name}{suffix}")
    return condition


def main() -> int:
    checks: List[bool] = []

    # ------------------------------------------------------------------
    # grade_rank
    # ------------------------------------------------------------------
    checks.append(
        check(
            "grade_rank_basic_order",
            grade_rank("UNVERIFIED") < grade_rank("SELF_TEST")
            and grade_rank("SELF_TEST") < grade_rank("SCRIPT")
            and grade_rank("SCRIPT") < grade_rank("NUMERIC_RERUN")
            and grade_rank("NUMERIC_RERUN") < grade_rank("INDEPENDENT_REVIEW"),
            "grade ranks are not monotonically increasing",
        )
    )
    checks.append(
        check(
            "grade_rank_unknown_lowest",
            grade_rank("totally_made_up") == 0
            and grade_rank("UNVERIFIED") == 0,
            "unknown or UNVERIFIED grade should sit below all real grades",
        )
    )

    # ------------------------------------------------------------------
    # Signal
    # ------------------------------------------------------------------
    s = Signal(
        task_id="t-1",
        actor="self",
        grade=GRADE_SELF_TEST,
        evidence="checked",
        weight=0.2,
        weight_source="derived",
    )
    checks.append(
        check(
            "signal_basic_fields",
            s.grade == GRADE_SELF_TEST
            and s.weight == 0.2
            and s.weight_source == "derived"
            and s.task_id == "t-1",
            "Signal constructor did not store fields correctly",
        )
    )
    d = s.to_dict()
    checks.append(
        check(
            "signal_to_dict",
            isinstance(d, dict) and d.get("grade") == GRADE_SELF_TEST,
            "Signal.to_dict did not produce expected output",
        )
    )

    # ------------------------------------------------------------------
    # TaskLedger
    # ------------------------------------------------------------------
    tl = TaskLedger(task_id="t-1")
    tl.add_signal(
        actor="self",
        grade=GRADE_SELF_TEST,
        evidence="checked",
        weight=0.2,
        weight_source="derived",
    )
    checks.append(
        check(
            "task_ledger_add_and_len",
            len(tl.signals) == 1 and tl.signals[0].grade == GRADE_SELF_TEST,
            "TaskLedger did not accept the signal",
        )
    )
    checks.append(
        check(
            "task_ledger_accumulated_weight",
            tl.compute_score() == 0.2,
            f"TaskLedger compute_score should be 0.2, got {tl.compute_score()}",
        )
    )
    checks.append(
        check(
            "task_ledger_not_passed_with_self_test",
            tl.is_passed() is False,
            "TaskLedger should not pass with only a SELF_TEST signal",
        )
    )
    # Add stronger signal to tip it over threshold
    tl.add_signal(
        actor="human",
        grade=GRADE_INDEPENDENT_REVIEW,
        evidence="external review",
        weight=1.0,
        weight_source="derived",
    )
    checks.append(
        check(
            "task_ledger_passed_after_strong_signal",
            tl.is_passed() is True,
            "TaskLedger should pass after adding strong evidence",
        )
    )
    checks.append(
        check(
            "task_ledger_export_dict",
            isinstance(tl.export(), dict),
            "TaskLedger.export should return a dict",
        )
    )
    checks.append(
        check(
            "task_ledger_empty_export",
            isinstance(TaskLedger(task_id="empty").export(), dict),
            "TaskLedger.export should work for an empty ledger",
        )
    )

    # ------------------------------------------------------------------
    # QcSignalLedger
    # ------------------------------------------------------------------
    ledger = QcSignalLedger()
    ledger.add_signal(
        task_id="t-1",
        actor="self",
        grade=GRADE_SELF_TEST,
        evidence="checked",
        weight=0.2,
        weight_source="derived",
    )
    ledger.add_signal(
        task_id="t-2",
        actor="human",
        grade=GRADE_INDEPENDENT_REVIEW,
        evidence="someone else checked",
        weight=1.0,
        weight_source="default",
    )
    checks.append(
        check(
            "qc_signal_ledger_task_ids",
            set(ledger.all_task_ids()) == {"t-1", "t-2"},
            "QcSignalLedger did not collect both task IDs",
        )
    )
    checks.append(
        check(
            "qc_signal_ledger_pass_per_task",
            ledger.task("t-1").is_passed() is False
            and ledger.task("t-2").is_passed() is True,
            "QcSignalLedger pass status should reflect accumulated weight per task",
        )
    )
    checks.append(
        check(
            "qc_signal_ledger_get_or_create_task",
            ledger.task("t-1") is not None
            and ledger.task("nonexistent").task_id == "nonexistent",
            "task() did not return a TaskLedger for missing task",
        )
    )
    # Edge: pass status for unknown task
    checks.append(
        check(
            "qc_signal_ledger_unknown_task_not_passed",
            ledger.task("no-such-task").is_passed() is False,
            "unknown task should not pass (empty ledger score 0.0)",
        )
    )
    # Edge: export_all with multiple tasks
    exported = ledger.export_all()
    checks.append(
        check(
            "qc_signal_ledger_export_all_multiple",
            isinstance(exported, dict)
            and "tasks" in exported
            and "t-1" in exported["tasks"]
            and "t-2" in exported["tasks"],
            "QcSignalLedger.export_all did not include all tasks",
        )
    )
    # Edge: to_json_all is valid JSON string
    json_str = ledger.to_json_all()
    checks.append(
        check(
            "qc_signal_ledger_to_json_all",
            isinstance(json_str, str) and len(json_str) > 0,
            "QcSignalLedger.to_json_all returned empty string",
        )
    )

    # ------------------------------------------------------------------
    # Factory functions
    # ------------------------------------------------------------------
    sig_self = create_self_test_signal(ledger, "t-3", evidence="自查通过")
    checks.append(
        check(
            "factory_self_test",
            sig_self.grade == GRADE_SELF_TEST
            and sig_self.weight_source == "default"
            and sig_self.evidence != "",
            "create_self_test_signal produced wrong signal",
        )
    )

    sig_unv = create_unverified_signal(ledger, "t-3")
    checks.append(
        check(
            "factory_unverified",
            sig_unv.grade == GRADE_UNVERIFIED
            and sig_unv.effective_weight() == 0.0
            and sig_unv.weight_source == "default",
            "create_unverified_signal should use UNVERIFIED and zero weight",
        )
    )

    sig_script = create_script_signal(ledger, "t-3", evidence="script ran")
    checks.append(
        check(
            "factory_script",
            sig_script.grade == "SCRIPT"
            and sig_script.effective_weight() > 0
            and sig_script.weight_source == "default",
            "create_script_signal produced wrong signal",
        )
    )

    sig_rerun = create_numeric_rerun_signal(
        ledger, "t-3", evidence="rerun with metric", numeric_value=2.1
    )
    checks.append(
        check(
            "factory_numeric_rerun",
            sig_rerun.grade == "NUMERIC_RERUN"
            and sig_rerun.meta.get("numeric_value") == 2.1,
            "create_numeric_rerun_signal produced wrong signal",
        )
    )

    sig_ind = create_independent_review_signal(
        ledger, "t-3", evidence="human accepted"
    )
    checks.append(
        check(
            "factory_independent_review",
            sig_ind.grade == GRADE_INDEPENDENT_REVIEW
            and sig_ind.weight_source == "default",
            "create_independent_review_signal produced wrong signal",
        )
    )

    # ------------------------------------------------------------------
    # CLI dispatch (capture stdout/stderr to avoid noise)
    # ------------------------------------------------------------------
    saved_argv = sys.argv
    try:
        buf_out, buf_err = io.StringIO(), io.StringIO()
        with redirect_stdout(buf_out), redirect_stderr(buf_err):
            sys.argv = ["qc_signal_ledger", "--help"]
            try:
                from qc_signal_ledger import main as ledger_main

                rc = ledger_main(["--help"])
            except SystemExit as e:
                rc = e.code
        checks.append(
            check(
                "cli_help_exits_zero",
                rc == 0,
                f"main(['--help']) exited with {rc}",
            )
        )
    finally:
        sys.argv = saved_argv

    # ------------------------------------------------------------------
    # Final summary
    # ------------------------------------------------------------------
    if all(checks):
        print(f"[CHECK] PASS all_checks ({len(checks)} checks passed)")
        return 0
    else:
        fail_count = sum(1 for c in checks if not c)
        print(
            f"[CHECK] FAIL all_checks - {fail_count} of {len(checks)} checks failed",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())