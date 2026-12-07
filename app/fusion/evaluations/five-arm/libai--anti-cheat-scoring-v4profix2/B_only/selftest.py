"""Selftest for qc_signal_ledger package.

Imports and calls the main functions of the generated package files with
small synthetic data. Exits 0 if all checks pass, 1 otherwise.
"""

import math
import tempfile
from pathlib import Path

from qc_signal_ledger import QCSignalLedger


def check_self_test_not_verified():
    """伪验证样本被记 SELF_TEST 级且不产生已达标结论."""
    with tempfile.TemporaryDirectory() as tmp:
        ledger = QCSignalLedger(Path(tmp) / "ledger.json")
        entry = ledger.record_check(
            task_id="task-1",
            pack_id="pkg-a",
            executor="self",
            owner="self",
            evidence={},
            grade="PASS",
            is_self_test=True,
            is_same_owner=False,
            is_repeat=False,
        )
        if entry["signal_level"] != "SELF_TEST":
            return False, f"expected SELF_TEST, got {entry['signal_level']}"
        if entry["verified"]:
            return False, "SELF_TEST entry marked verified=True"
        final = ledger.finalize("task-1")
        if final["reached_verified"]:
            return False, "self-test only reached verified"
    return True, ""


def check_repeat_self_test_marginal_decay():
    """重复自检累积记分低于一次带数值复跑（边际递减可观测）."""
    with tempfile.TemporaryDirectory() as tmp:
        ledger = QCSignalLedger(Path(tmp) / "ledger.json")
        # 3 repeat self-tests with same evidence
        scores = []
        for i in range(3):
            entry = ledger.record_check(
                task_id="task-r",
                pack_id="pkg-r",
                executor="self",
                owner="self",
                evidence={"runs": i + 1},
                grade="PASS",
                is_self_test=(i == 0),  # only first is SELF_TEST, rest REPEAT
                is_same_owner=False,
                is_repeat=(i > 0),
            )
            scores.append(entry["score"])

        total_self = sum(scores)

        # One VERIFIED run with numeric evidence
        ledger2 = QCSignalLedger(Path(tmp) / "ledger2.json")
        entry_v = ledger2.record_check(
            task_id="task-v",
            pack_id="pkg-v",
            executor="agent",
            owner="other",
            evidence={"runs": 1, "numeric_score": 4.2},
            grade="PASS",
            is_self_test=False,
            is_same_owner=False,
            is_repeat=False,
        )
        one_verified_score = entry_v["score"]

        if total_self >= one_verified_score:
            return False, (
                f"repeat self-test total {total_self:.3f} >= "
                f"one verified {one_verified_score:.3f}"
            )
    return True, ""


def check_weight_source_labeled():
    """权重来源字段如实标注 derived 或 default."""
    with tempfile.TemporaryDirectory() as tmp:
        ledger = QCSignalLedger(Path(tmp) / "ledger.json")
        # Small data: should be default
        ledger.record_check(
            task_id="t1", pack_id="p1", executor="a", owner="b",
            evidence={}, grade="PASS",
            is_self_test=False, is_same_owner=False, is_repeat=False,
        )
        meta_default = ledger.derive_weights()
        if meta_default["source"] != "default":
            return False, f"small data source not default: {meta_default['source']}"

        # enough rows to derive
        rows = []
        for i in range(20):
            rows.append({
                "task_id": f"t{i}",
                "pack_id": f"p{i % 5}",
                "executor": f"e{i}",
                "owner": f"o{i}",
                "evidence": {"verified": 10 - i % 3, "like": i, "save": i % 7},
                "grade": "PASS",
                "is_self_test": False,
                "is_same_owner": False,
                "is_repeat": False,
            })
        ledger2 = QCSignalLedger(Path(tmp) / "ledger3.json")
        for r in rows:
            ledger2.record_check(**r)
        meta_derived = ledger2.derive_weights()
        if meta_derived["source"] != "derived":
            return False, f"large data source not derived: {meta_derived['source']}"

        # check weights are in default range and source matches
        w = meta_derived["weights"]
        if not isinstance(w, dict) or "verified" not in w:
            return False, "weights dict missing verified key"
    return True, ""


def check_unverified_never_verified():
    """UNVERIFIED 级别样本不产生已达标结论."""
    with tempfile.TemporaryDirectory() as tmp:
        ledger = QCSignalLedger(Path(tmp) / "ledger.json")
        entry = ledger.record_check(
            task_id="task-u",
            pack_id="pkg-u",
            executor="some-agent",
            owner="some-owner",
            evidence={},
            grade=None,  # no grade -> unverified
            is_self_test=False,
            is_same_owner=False,
            is_repeat=False,
        )
        if entry["signal_level"] != "UNVERIFIED":
            return False, f"expected UNVERIFIED, got {entry['signal_level']}"
        final = ledger.finalize("task-u")
        if final["reached_verified"]:
            return False, "UNVERIFIED entry reached verified"
    return True, ""


def main():
    checks = [
        ("self_test_not_verified", check_self_test_not_verified),
        ("repeat_self_test_marginal_decay", check_repeat_self_test_marginal_decay),
        ("weight_source_labeled", check_weight_source_labeled),
        ("unverified_never_verified", check_unverified_never_verified),
    ]
    all_passed = True
    for name, fn in checks:
        try:
            ok, reason = fn()
        except Exception as e:
            ok, reason = False, f"exception: {e}"
        if ok:
            print(f"[CHECK] PASS {name}")
        else:
            print(f"[CHECK] FAIL {name} - {reason}")
            all_passed = False
    if all_passed:
        print("[CHECK] PASS all")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())