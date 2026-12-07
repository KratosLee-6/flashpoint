"""Selftest for the QC signal ledger package.

Exercises real code paths from qc_signal_ledger.py using synthetic data.
"""

import math
import sys

from qc_signal_ledger import (
    QcRecord,
    QcSignalLedger,
    classify_signal,
    explain_score,
    is_pass_grade,
    saturate,
)

PASSED = 0
FAILED = 0


def check(name, condition, reason=""):
    global PASSED, FAILED
    if condition:
        print(f"[CHECK] PASS {name}")
        PASSED += 1
    else:
        print(f"[CHECK] FAIL {name} - {reason}")
        FAILED += 1


def test_saturate():
    check("saturate_zero", saturate(0.0) == 0.0)
    check("saturate_one", math.isclose(saturate(1.0), math.log1p(1.0)))
    check("saturate_many_marginal",
          saturate(1) + saturate(1) < saturate(2),
          "repeat saturations should not add linearly")


def test_classify_signal():
    check("classify_self_test",
          classify_signal(is_self_test=True, has_verify=False, same_owner=False, is_repeat=False) == "SELF_TEST")
    check("classify_same_owner",
          classify_signal(is_self_test=False, has_verify=True, same_owner=True, is_repeat=False) == "SAME_OWNER")
    check("classify_repeat",
          classify_signal(is_self_test=False, has_verify=True, same_owner=False, is_repeat=True) == "REPEAT")
    check("classify_unverified",
          classify_signal(is_self_test=False, has_verify=False, same_owner=False, is_repeat=False) == "UNVERIFIED")
    check("classify_verified",
          classify_signal(is_self_test=False, has_verify=True, same_owner=False, is_repeat=False) == "VERIFIED")


def test_is_pass_grade():
    check("pass_verified", is_pass_grade("VERIFIED"))
    check("pass_audited", is_pass_grade("AUDITED"))
    check("fail_unverified", not is_pass_grade("UNVERIFIED"))
    check("fail_self_test", not is_pass_grade("SELF_TEST"))
    check("fail_same_owner", not is_pass_grade("SAME_OWNER"))
    check("fail_repeat", not is_pass_grade("REPEAT"))


def test_record_and_ledger():
    ledger = QcSignalLedger()
    record = QcRecord(
        pack_id="demo-pack",
        terminal_id="terminal-1",
        owner="owner-1",
        grade="UNVERIFIED",
        source="default",
        score=0.3,
    )
    ledger.records.append(record)

    same = QcRecord(
        pack_id="demo-pack",
        terminal_id="terminal-1",
        owner="owner-1",
        grade="UNVERIFIED",
        source="default",
        score=0.3,
    )
    check("record_id_stable",
          ledger.record_id(same) == ledger.record_id(record),
          "same content should yield the same record id")

    different = QcRecord(
        pack_id="demo-pack",
        terminal_id="terminal-1",
        owner="owner-1",
        grade="VERIFIED",
        source="derived",
        score=0.9,
    )
    check("record_id_changes_with_grade",
          ledger.record_id(different) != ledger.record_id(record),
          "changing grade should change the record id")


def test_explain_score():
    parts = explain_score({
        "verified": 2.0,
        "repeat": 0.0,
        "self_test": 1.0,
    })
    check("explain_has_verified", "verified 2.00" in parts)
    check("explain_has_self_test", "self_test 1.00" in parts)
    check("explain_omits_zero_repeat", "repeat" not in parts)


def main():
    test_saturate()
    test_classify_signal()
    test_is_pass_grade()
    test_record_and_ledger()
    test_explain_score()

    print(f"\n{PASSED} passed, {FAILED} failed")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()