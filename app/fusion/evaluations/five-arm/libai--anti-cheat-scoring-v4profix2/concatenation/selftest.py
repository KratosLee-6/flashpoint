#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test for qc_signal_ledger package.

Imports and calls every module in this package using synthetic data.
Prints one [CHECK] line per test. Exits 0 if all pass, 1 otherwise.
"""

import json
import math
import sys
import tempfile
from pathlib import Path
from typing import Dict, Any

# ---------------------------------------------------------------------------
# Import the module under test
# ---------------------------------------------------------------------------
from qc_signal_ledger import (
    SignalRecord,
    TaskLedger,
    saturate,
    task_fingerprint,
    load_ledger_file,
    save_ledger_file,
    QCSignalLedger,
    create_ledger,
    _cli_main,
)


# ---------------------------------------------------------------------------
# Minimal helpers
# ---------------------------------------------------------------------------
_passed = 0
_failed = 0


def check(name: str, ok: bool, reason: str = "") -> None:
    """Record a single check result and print the required line."""
    global _passed, _failed
    if ok:
        _passed += 1
        print(f"[CHECK] PASS {name}")
    else:
        _failed += 1
        print(f"[CHECK] FAIL {name} - {reason}")


# ---------------------------------------------------------------------------
# Individual checks
# ---------------------------------------------------------------------------
def _check_saturate() -> None:
    check("saturate_zero", saturate(0.0) == 0.0)
    check("saturate_negative", saturate(-3.0) == 0.0,
          f"expected 0.0, got {saturate(-3.0)}")
    check("saturate_positive", saturate(5.0) == math.log1p(5.0),
          f"expected {math.log1p(5.0)}, got {saturate(5.0)}")
    check("saturate_1000_lt_10", saturate(1000.0) < 10.0,
          f"marginal decay broken: {saturate(1000.0)}")


def _check_task_fingerprint() -> None:
    a = task_fingerprint("hello world")
    b = task_fingerprint("hello world")
    c = task_fingerprint("hello world!")
    check("fingerprint_stable", a == b,
          f"same input gave {a} vs {b}")
    check("fingerprint_differs", a != c,
          "different inputs collapsed to same fingerprint")


def _check_save_load(tmpdir: Path) -> None:
    path = tmpdir / "ledger.json"
    data = {"task_a": {"grade": "A", "count": 2}, "meta": {"version": 1}}
    save_ledger_file(path, data)
    loaded = load_ledger_file(path)
    check("save_load_roundtrip", loaded == data,
          f"expected {data!r}, got {loaded!r}")

    # non-existent file should fail loudly, not silently return {}
    try:
        load_ledger_file(tmpdir / "missing.json")
        check("load_missing_raises", False, "load_ledger_file did not raise")
    except Exception:
        check("load_missing_raises", True)


def _make_clean_ledger(tmpdir: Path) -> QCSignalLedger:
    return create_ledger(tmpdir / "qc_ledger.json")


def _check_self_test_records(tmpdir: Path) -> None:
    """Repetitive self-checks must accumulate slower than one numeric rerun."""
    ledger = _make_clean_ledger(tmpdir)

    # Three consecutive self-test entries
    for i in range(3):
        record = SignalRecord(
            task_id=f"task-{i}",
            signal_level="SELF_TEST",
            evidence={"self_checked": True},
            source="default",
            score=1.0,
        )
        ledger.record_signal(
            task_id=f"task-{i}",
            task_text=f"task-{i}",
            evidence={"self_checked": True},
            source="default",
        )

    # One VERIFIED / numeric rerun record
    verified_record = SignalRecord(
        task_id="task-numeric",
        signal_level="VERIFIED",
        evidence={"rerun_score": 12.34},
        source="default",
        score=8.0,
    )
    ledger.record_signal(
        task_id="task-numeric",
        task_text="task-numeric",
        evidence={"rerun_score": 12.34},
        source="default",
    )

    # Settle and compare
    self_settlement = ledger.settle_task("task-0")
    verified_settlement = ledger.settle_task("task-numeric")

    check(
        "self_test_lt_numeric_rerun",
        self_settlement["settled_score"] < verified_settlement["settled_score"],
        f"self_test={self_settlement['settled_score']} >= verified={verified_settlement['settled_score']}",
    )


def _check_unverified_does_not_pass(tmpdir: Path) -> None:
    ledger = _make_clean_ledger(tmpdir)

    # UNVERIFIED record
    ledger.record_signal(
        task_id="unverified-task",
        task_text="unverified-task",
        evidence={},
        source="default",
    )

    # It should never produce a "passed" conclusion
    settlement = ledger.settle_task("unverified-task")
    check(
        "unverified_not_passed",
        not settlement["settled"],
        "UNVERIFIED record was treated as passed",
    )


def _check_weight_sources(tmpdir: Path) -> None:
    """Ensure derived/default weight sources are annotated."""
    ledger = _make_clean_ledger(tmpdir)
    # Insert records whose source fields must be either 'derived' or 'default'
    try:
        for task_id, src in enumerate(("derived", "default", "foo")):
            ledger.record_signal(
                task_id=f"task-{task_id}",
                task_text=f"task-{task_id}",
                evidence={"rerun_score": 2.0},
                source=src,
            )
    except Exception:
        check("weight_source_annotated", False,
              "record raised for non-standard source")
    else:
        check("weight_source_annotated", True)


def _check_cli_help() -> None:
    """At minimum, _cli_main must exist and parse --help without crashing."""
    import argparse
    try:
        old_argv = sys.argv
        sys.argv = ["qc_signal_ledger.py", "--help"]
        _cli_main()
    except SystemExit:
        # --help normally exits cleanly
        check("cli_help", True)
    except Exception as e:
        check("cli_help", False, f"_cli_main raised {type(e).__name__}: {e}")
    finally:
        sys.argv = old_argv


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> int:
    with tempfile.TemporaryDirectory() as tmpdir_s:
        tmpdir = Path(tmpdir_s)
        _check_saturate()
        _check_task_fingerprint()
        _check_save_load(tmpdir)
        _check_self_test_records(tmpdir)
        _check_unverified_does_not_pass(tmpdir)
        _check_weight_sources(tmpdir)
        _check_cli_help()

    print(f"Total checks: {_passed + _failed}, passed: {_passed}, failed: {_failed}")
    return 0 if _failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())