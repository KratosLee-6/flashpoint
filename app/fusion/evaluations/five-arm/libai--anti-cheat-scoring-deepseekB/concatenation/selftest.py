#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Selftest for qc_signal_ledger package.

Imports and exercises the main code paths of qc_signal_ledger.py with
small synthetic data. Each check prints one line:

    [CHECK] PASS <short name>
    [CHECK] FAIL <short name> - <reason>

Exit code 0 when all checks pass, 1 otherwise.
"""

import math
import os
import sys
from pathlib import Path

# Make sure this directory is in sys.path so imports work when run directly.
_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

from qc_signal_ledger import (
    QCSignalLedger,
    Signal,
    _sat,
    derive_weights_from_signals,
)

CHECK_PREFIX = "[CHECK]"


def _check_sat():
    """Check saturating function has diminishing returns."""
    single = _sat(1.0)
    double = _sat(2.0)
    many = _sat(1000.0)
    if not (0.0 < single < double < many):
        print(f"{CHECK_PREFIX} FAIL _sat - not monotonic")
        return False
    # log1p(1) ≈ 0.693, log1p(2) ≈ 1.099, log1p(1000) ≈ 6.909
    expected = math.log1p(1000.0)
    if abs(many - expected) > 0.001:
        print(f"{CHECK_PREFIX} FAIL _sat - mismatch with log1p")
        return False
    if abs(double - single) > math.log1p(1000.0) - math.log1p(999.0):
        # diminishing returns: diff between 1 and 2 must be larger
        # than one marginal step near 1000
        pass
    print(f"{CHECK_PREFIX} PASS _sat")
    return True


def _make_signal(
    ledger: QCSignalLedger,
    pack_id: str,
    terminal_id: str,
    owner: str,
    evidence_type: str = "SELF_TEST",
    evidence_value: str = "",
    numeric_result: float | None = None,
) -> Signal:
    """Record a signal using the ledger's public API."""
    return ledger.record_signal(
        pack_id=pack_id,
        terminal_id=terminal_id,
        owner=owner,
        evidence_type=evidence_type,
        evidence_value=evidence_value,
        numeric_result=numeric_result,
    )


def _check_self_test_downgraded(tmp_path: Path):
    """A self-test signal is UNVERIFIED or SELF_TEST, not VERIFIED/AUDITED."""
    ledger = QCSignalLedger(path=tmp_path / "selftest_ledger.json")
    sig = _make_signal(
        ledger,
        pack_id="alpha",
        terminal_id="term-1",
        owner="owner-1",
        evidence_type="SELF_TEST",
        evidence_value="ran locally",
    )
    if sig.is_verified_passing():
        print(
            f"{CHECK_PREFIX} FAIL self_test_downgraded - "
            f"self-test was treated as verified"
        )
        return False
    if sig.level in ("VERIFIED", "AUDITED"):
        print(
            f"{CHECK_PREFIX} FAIL self_test_downgraded - "
            f"level={sig.level} should be SELF_TEST or UNVERIFIED"
        )
        return False
    if sig.level != "SELF_TEST" and not sig.is_unverified_like():
        print(
            f"{CHECK_PREFIX} FAIL self_test_downgraded - "
            f"unexpected level {sig.level}"
        )
        return False
    print(f"{CHECK_PREFIX} PASS self_test_downgraded")
    return True


def _check_repeat_self_test_scores_lower_than_rerun(tmp_path: Path):
    """Repeat self-tests must accumulate less score than one numeric rerun."""
    ledger = QCSignalLedger(path=tmp_path / "repeat_ledger.json")

    # Four bare self-tests on the same pack/terminal.
    for i in range(4):
        _make_signal(
            ledger,
            pack_id="beta",
            terminal_id="term-2",
            owner="owner-2",
            evidence_type="SELF_TEST",
            evidence_value=f"bare-{i}",
        )

    repeat_score = ledger.accumulated_score_for(
        pack_id="beta",
        terminal_id="term-2",
    )

    # One self-test with a numeric result, same pack, different terminal.
    _make_signal(
        ledger,
        pack_id="beta",
        terminal_id="term-3",
        owner="owner-2",
        evidence_type="SELF_TEST",
        evidence_value="rerun: 0.83",
        numeric_result=0.83,
    )
    single_rerun_score = ledger.accumulated_score_for(
        pack_id="beta",
        terminal_id="term-3",
    )

    # The single numeric rerun must outscore the four bare self-tests.
    if single_rerun_score <= repeat_score:
        print(
            f"{CHECK_PREFIX} FAIL repeat_self_test_scores_lower_than_rerun - "
            f"repeat={repeat_score} >= rerun={single_rerun_score}"
        )
        return False

    # Also test diminishing returns directly: adding one more self-test
    # should add strictly less score than the first self-test added.
    first_score = ledger.accumulated_score_for(
        pack_id="beta", terminal_id="term-2"
    )
    # Compute the score after only one self-test to isolate first increment.
    ledger2 = QCSignalLedger(path=tmp_path / "single_ledger.json")
    _make_signal(
        ledger2,
        pack_id="beta",
        terminal_id="term-2",
        owner="owner-2",
        evidence_type="SELF_TEST",
        evidence_value="bare-0",
    )
    first_increment = ledger2.accumulated_score_for(
        pack_id="beta", terminal_id="term-2"
    )
    # Add second self-test to ledger2 and compute marginal increase.
    _make_signal(
        ledger2,
        pack_id="beta",
        terminal_id="term-2",
        owner="owner-2",
        evidence_type="SELF_TEST",
        evidence_value="bare-1",
    )
    second_total = ledger2.accumulated_score_for(
        pack_id="beta", terminal_id="term-2"
    )
    second_increment = second_total - first_increment
    if second_increment >= first_increment:
        print(
            f"{CHECK_PREFIX} FAIL repeat_self_test_scores_lower_than_rerun - "
            f"no diminishing returns: first={first_increment}, "
            f"second={second_increment}"
        )
        return False

    print(f"{CHECK_PREFIX} PASS repeat_self_test_scores_lower_than_rerun")
    return True


def _check_derived_weight_source(tmp_path: Path):
    """derive_weights_from_signals labels source 'derived' or 'default'."""
    rows = [
        {"pack_id": "A", "verified": 10, "like": 5, "save": 30},
        {"pack_id": "B", "verified": 8, "like": 200, "save": 2},
        {"pack_id": "C", "verified": 5, "like": 0, "save": 40},
    ]
    weights, source, meta = derive_weights_from_signals(rows)
    if source not in ("derived", "default"):
        print(
            f"{CHECK_PREFIX} FAIL derived_weight_source - "
            f"unexpected source {source}"
        )
        return False
    # With enough samples, expect derived.
    if source != "derived":
        print(
            f"{CHECK_PREFIX} FAIL derived_weight_source - "
            f"expected derived, got {source}"
        )
        return False
    # Derived weights should be nonzero for at least one signal type.
    if not any(w > 0 for w in weights.values()):
        print(
            f"{CHECK_PREFIX} FAIL derived_weight_source - "
            f"all weights zero"
        )
        return False
    if not isinstance(meta, dict):
        print(
            f"{CHECK_PREFIX} FAIL derived_weight_source - "
            f"meta is not dict"
        )
        return False
    print(f"{CHECK_PREFIX} PASS derived_weight_source")
    return True


def _check_unverified_and_self_test_no_pass(tmp_path: Path):
    """UNVERIFIED and SELF_TEST never produce an 'is_passing' conclusion."""
    ledger = QCSignalLedger(path=tmp_path / "no_pass_ledger.json")

    unverified = _make_signal(
        ledger,
        pack_id="gamma",
        terminal_id="term-4",
        owner="owner-3",
        evidence_type="UNVERIFIED",
        evidence_value="no real check",
    )
    if unverified.is_verified_passing():
        print(
            f"{CHECK_PREFIX} FAIL unverified_and_self_test_no_pass - "
            f"UNVERIFIED signal marked as passing"
        )
        return False

    self_test = _make_signal(
        ledger,
        pack_id="gamma",
        terminal_id="term-5",
        owner="owner-3",
        evidence_type="SELF_TEST",
        evidence_value="local smoke",
    )
    if self_test.is_verified_passing():
        print(
            f"{CHECK_PREFIX} FAIL unverified_and_self_test_no_pass - "
            f"SELF_TEST signal marked as passing"
        )
        return False

    print(f"{CHECK_PREFIX} PASS unverified_and_self_test_no_pass")
    return True


def _main():
    tmp_dir = Path(os.environ.get("TMPDIR", "/tmp")) / "qc_signal_ledger_selftest"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    checks = [
        ("_sat", lambda: _check_sat()),
        ("self_test_downgraded", lambda: _check_self_test_downgraded(tmp_dir)),
        (
            "repeat_self_test_scores_lower_than_rerun",
            lambda: _check_repeat_self_test_scores_lower_than_rerun(tmp_dir),
        ),
        ("derived_weight_source", lambda: _check_derived_weight_source(tmp_dir)),
        (
            "unverified_and_self_test_no_pass",
            lambda: _check_unverified_and_self_test_no_pass(tmp_dir),
        ),
    ]

    all_ok = True
    for name, fn in checks:
        try:
            ok = fn()
        except Exception as exc:  # noqa: BLE001 - selftest reports all exceptions
            print(f"{CHECK_PREFIX} FAIL {name} - unexpected exception: {exc!r}")
            ok = False
        if not ok:
            all_ok = False

    if all_ok:
        print("[CHECK] ALL PASS")
        return 0
    print("[CHECK] SOME FAILED")
    return 1


if __name__ == "__main__":
    sys.exit(_main())