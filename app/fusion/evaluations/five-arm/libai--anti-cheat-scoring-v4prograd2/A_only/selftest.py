#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Selftest for the QC signal ledger package (qc_signal_ledger).

Imports and actually calls the main public functions of qc_signal_ledger with
small synthetic data.  Prints one line per check and exits 0 only when all
checks pass.
"""

from __future__ import annotations

import io
import json
import math
import sys
import tempfile
from pathlib import Path
from typing import List, Optional, Sequence

# Ensure the parent directory is on sys.path so `qc_signal_ledger` is importable.
_PACKAGE_DIR = Path(__file__).resolve().parent
if str(_PACKAGE_DIR) not in sys.path:
    sys.path.insert(0, str(_PACKAGE_DIR))

import qc_signal_ledger as qsl
from qc_signal_ledger import (
    Evidence,
    LedgerEntry,
    LedgerSnapshot,
    QualityLedger,
    compute_repeat_penalty,
    dump_ledger,
    grade_to_weight,
    is_pass_grade,
    is_pass_snapshot,
    load_ledger,
    make_evidence,
    simulate_self_test_accumulation,
    simulate_single_internal_run_score,
)


PASS = "[CHECK] PASS"
FAIL = "[CHECK] FAIL"


def _check(name: str, ok: bool, fail_reason: str = "") -> bool:
    if ok:
        print(f"{PASS} {name}")
    else:
        suffix = f" - {fail_reason}" if fail_reason else ""
        print(f"{FAIL} {name}{suffix}")
    return ok


def _fmt(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def test_make_evidence_and_fields() -> bool:
    """Make a few Evidence objects and verify their fields round-trip."""
    ok = True
    ev1 = make_evidence(
        task_id="t1",
        item_key="connective-density",
        grade="SELF_TEST",
        score=0.2,
        detail="原文有 4 处连接词，已降为 1 处。",
        source_kind="self",
    )
    ok &= _check("make_evidence/fields", ev1.task_id == "t1" and ev1.item_key == "connective-density" and ev1.grade == "SELF_TEST" and abs(ev1.score - 0.2) < 1e-9 and ev1.detail.endswith("已降为 1 处。") and ev1.source_kind == "self")
    return ok


def test_ledger_entry_snapshot_and_serialization() -> bool:
    """Add entries to a QualityLedger, get a snapshot, and JSON round-trip."""
    ledger = QualityLedger()
    ev = make_evidence(
        task_id="t2",
        item_key="fact-anchor",
        grade="INTERNAL_RUN",
        score=1.0,
        value=2.0,
        raw_score=2.0,
        detail="两处事实锚点",
        source_kind="internal",
        source_name="detect.py",
        produced_by="independent_rechecker",
    )
    ledger.record(ev)

    snap = ledger.snapshot("t2")
    ok = _check("ledger/snapshot", snap.overall_score > 0 and snap.max_grade == "INTERNAL_RUN" and len(snap.entries) == 1)

    dump_path = Path(tempfile.gettempdir()) / "qc_self_check_ledger.json"
    try:
        dump_ledger(ledger, dump_path)
        loaded = load_ledger(dump_path)
        snap_loaded = loaded.snapshot("t2")
        ok &= _check("ledger/dump_load_roundtrip", snap_loaded.overall_score == snap.overall_score and snap_loaded.max_grade == snap.max_grade and len(snap_loaded.entries) == len(snap.entries))
    except Exception as exc:  # pragma: no cover - defensive
        ok &= _check("ledger/dump_load_roundtrip", False, f"{exc}")
    finally:
        dump_path.unlink(missing_ok=True)
    return ok


def test_grade_mapping_and_defaults() -> bool:
    """grade_to_weight works for known grades and the default weight is used for unknown grades."""
    ok = True
    default_w = grade_to_weight("unknown_grade")
    ok &= _check("grade_to_weight/default", default_w is not None and isinstance(default_w, float))
    internal_run_w = grade_to_weight("INTERNAL_RUN")
    ok &= _check("grade_to_weight/internal_run", internal_run_w > 0)
    custom = {"INTERNAL_RUN": 0.75, "EXTERNAL_CROSS": 0.9}
    ok &= _check("grade_to_weight/custom", abs(grade_to_weight("INTERNAL_RUN", custom) - 0.75) < 1e-9 and abs(grade_to_weight("EXTERNAL_CROSS", custom) - 0.9) < 1e-9)
    return ok


def test_repeat_penalty() -> bool:
    """Repeated identical self-tests should produce monotonically non-increasing weights."""
    weight0 = compute_repeat_penalty("SELF_TEST", 1)
    weight1 = compute_repeat_penalty("SELF_TEST", 2)
    weight2 = compute_repeat_penalty("SELF_TEST", 3)
    return _check("repeat_penalty/non_increasing", weight1 <= weight0 and weight2 <= weight1, f"w1={weight1}, w2={weight2}, w0={weight0}")


def test_grade_helpers() -> bool:
    """is_pass_grade and is_pass_snapshot behave consistently."""
    ok = True
    ok &= _check("is_pass_grade/internal_run", is_pass_grade("INTERNAL_RUN") is True)
    ok &= _check("is_pass_grade/self_test", is_pass_grade("SELF_TEST") is False)
    ledger = QualityLedger()
    ledger.record(make_evidence(
        task_id="t3",
        item_key="connective-density",
        grade="INTERNAL_RUN",
        score=0.8,
        value=2.0,
        detail="通过",
        source_kind="internal",
    ))
    snap = ledger.snapshot("t3")
    ok &= _check("is_pass_snapshot/internal_run_snapshot", is_pass_snapshot(snap) is True)
    ledger2 = QualityLedger()
    ledger2.record(make_evidence(
        task_id="t4",
        item_key="ending",
        grade="SELF_TEST",
        score=0.4,
        detail="未通过数值复跑",
        source_kind="self",
    ))
    snaplow = ledger2.snapshot("t4")
    ok &= _check("is_pass_snapshot/self_test_snapshot", is_pass_snapshot(snaplow) is False)
    return ok


def test_simulations() -> bool:
    """Both simulation helpers return finite results."""
    ok = True
    single = simulate_single_internal_run_score()
    ok &= _check("simulate_single_internal_run_score/finite", isinstance(single, float) and math.isfinite(single), f"got {single}")

    total = simulate_self_test_accumulation(5)
    ok &= _check("simulate_self_test_accumulation/finite", isinstance(total, float) and math.isfinite(total), f"got {total}")
    return ok


def run_selftest() -> int:
    """Run all checks and return process exit code."""
    all_ok = True
    all_ok &= test_make_evidence_and_fields()
    all_ok &= test_ledger_entry_snapshot_and_serialization()
    all_ok &= test_grade_mapping_and_defaults()
    all_ok &= test_repeat_penalty()
    all_ok &= test_grade_helpers()
    all_ok &= test_simulations()
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(run_selftest())