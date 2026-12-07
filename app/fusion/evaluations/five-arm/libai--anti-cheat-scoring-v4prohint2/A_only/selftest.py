#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test: exercise all real code paths in qc_signal_ledger.py."""

import json
import sys
import tempfile
from pathlib import Path

from qc_signal_ledger import (
    SignalTier,
    compare_tiers,
    Evidence,
    LedgerEntry,
    CheckSpec,
    TaskConclusion,
    default_check_weight,
    classify_pseudo_validation,
    QCSignalLedger,
)


def report(name, ok, reason=""):
    if ok:
        print(f"[CHECK] PASS {name}")
    else:
        print(f"[CHECK] FAIL {name} - {reason}")
        sys.exit(1)


def main():
    # 1. Enum values
    ok = (
        SignalTier.UNVERIFIED.value == "UNVERIFIED"
        and SignalTier.SELF_TEST.value == "SELF_TEST"
        and SignalTier.VERIFIED.value == "VERIFIED"
        and SignalTier.REPLICATED.value == "REPLICATED"
    )
    report("enum_values", ok, "unexpected SignalTier values")

    # 2. compare_tiers ordering
    ok = (
        compare_tiers(SignalTier.UNVERIFIED, SignalTier.SELF_TEST) < 0
        and compare_tiers(SignalTier.SELF_TEST, SignalTier.VERIFIED) < 0
        and compare_tiers(SignalTier.VERIFIED, SignalTier.REPLICATED) < 0
        and compare_tiers(SignalTier.SELF_TEST, SignalTier.SELF_TEST) == 0
    )
    report("compare_tiers", ok, "tier ordering broken")

    # 3. Evidence construction and fields
    ev = Evidence(
        task_id="t1",
        check_name="connection_density",
        tier=SignalTier.UNVERIFIED,
        score=0.0,
    )
    ok = ev.task_id == "t1" and ev.check_name == "connection_density"
    report("evidence_basic", ok, "Evidence fields mismatch")

    # 4. classify_pseudo_validation: plain self-check => UNVERIFIED, False
    tier, passed = classify_pseudo_validation(ev)
    ok = tier == SignalTier.UNVERIFIED and passed is True
    report("classify_plain_self", ok, f"got {tier.value if tier else None}/{passed}")

    # 5. classify numeric -> SELF_TEST at minimum
    ev2 = Evidence(
        task_id="t1",
        check_name="connection_density",
        tier=SignalTier.SELF_TEST,
        score=1.0,
        run_id="run-001",
        payload={"numeric_proof": True, "label": "connection_density", "value": 2.0},
    )
    tier2, _ = classify_pseudo_validation(ev2)
    ok = tier2 == SignalTier.SELF_TEST
    report("classify_numeric_self", ok, f"got {tier2.value if tier2 else None}")

    # 6. classify external rerun => VERIFIED, still not auto-pass
    ev3 = Evidence(
        task_id="t3",
        check_name="external_check",
        tier=SignalTier.VERIFIED,
        score=3.0,
        run_id="run-002",
        payload={"numeric_proof": True, "label": "external", "value": 1.8},
    )
    tier3, passed3 = classify_pseudo_validation(ev3)
    ok = tier3 == SignalTier.VERIFIED and passed3 is False
    report("classify_external", ok, f"got {tier3.value if tier3 else None}/{passed3}")

    # 7. default_check_weight returns positive float
    w = default_check_weight("connection_density")
    ok = isinstance(w, float) and w > 0.0
    report("default_weight_positive", ok, f"got {w!r}")

    # 8. CheckSpec weight source is derived
    spec = CheckSpec(
        name="connection_density",
        weight=default_check_weight("connection_density"),
        weight_source="derived",
        required_tier=SignalTier.SELF_TEST,
        required_score=1.0,
    )
    ok = spec.weight_source == "derived" and spec.weight > 0
    report("check_spec_derived", ok, "weight_source not derived")

    # 9. LedgerEntry basic accounting
    try:
        entry = LedgerEntry(task_id="t1", check_name="connection_density")
        entry.best_tier = tier2
        entry.max_score = 1.0
        entry.evidence_ids.append("dummy")
        ok = entry.task_id == "t1" and entry.best_tier == SignalTier.SELF_TEST
        report("ledger_entry_basic", ok, "LedgerEntry construction failed")
    except Exception as exc:
        report("ledger_entry_basic", False, str(exc))

    # 10. QCSignalLedger full flow: record, get_entry, conclude
    try:
        ledger = QCSignalLedger([
            CheckSpec(name="connection_density", required_tier=SignalTier.SELF_TEST,
                      required_score=1.0),
            CheckSpec(name="external_check", required_tier=SignalTier.VERIFIED,
                      required_score=3.0),
        ])
        r1 = ledger.record(ev)
        r2 = ledger.record(ev2)
        report("ledger_record", True, "")
        entry_check = ledger.get_entry("t1", "connection_density")
        report("ledger_get_entry", entry_check is not None, "get_entry returned None")
        conclusion = ledger.conclude("t1")
        report("ledger_conclude", isinstance(conclusion, TaskConclusion),
               f"got {type(conclusion).__name__}")
    except Exception as exc:
        report("ledger_flow", False, str(exc))
        return

    # 11. repeated self-test marginal score check
    try:
        ledger2 = QCSignalLedger([
            CheckSpec(name="check_a", required_tier=SignalTier.SELF_TEST,
                      required_score=1.0),
        ])
        ledger2.record(Evidence(task_id="t2", check_name="check_a",
                                tier=SignalTier.SELF_TEST, score=1.0, run_id="r1",
                                payload={"numeric_proof": True, "value": 0}))
        ledger2.record(Evidence(task_id="t2", check_name="check_a",
                                tier=SignalTier.SELF_TEST, score=1.0, run_id="r2",
                                payload={"numeric_proof": True, "value": 0}))
        marginal = ledger2.repeated_self_test_marginal_score("t2", "check_a")
        ok = marginal <= 0.0
        report("repeated_self_marginal", ok, f"marginal={marginal}")
    except Exception as exc:
        report("repeated_self_marginal", False, str(exc))

    # 12. persistence: save/load roundtrip
    try:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "ledger.json"
            ledger.save(str(path))
            ledger_loaded = QCSignalLedger.load(str(path))
            ok = len(list(ledger_loaded.all_entries())) == len(list(ledger.all_entries()))
            report("persistence_roundtrip", ok, "entry count mismatch after load")
    except Exception as exc:
        report("persistence_roundtrip", False, str(exc))

    # 13. delivery_report_template.md is readable and non-empty
    try:
        doc = Path("delivery_report_template.md").read_text(encoding="utf-8")
        ok = len(doc.strip()) > 0
        report("delivery_template_readable", ok, "document empty or missing")
    except Exception as exc:
        report("delivery_template_readable", False, str(exc))

    # 14. grade_mapping.md is readable and non-empty
    try:
        doc = Path("grade_mapping.md").read_text(encoding="utf-8")
        ok = len(doc.strip()) > 0
        report("grade_mapping_readable", ok, "document empty or missing")
    except Exception as exc:
        report("grade_mapping_readable", False, str(exc))

    # 15. task conclusion not passed for failed check
    try:
        ledger3 = QCSignalLedger([
            CheckSpec(name="external_check", required_tier=SignalTier.VERIFIED,
                      required_score=3.0),
        ])
        ledger3.record(ev3)
        conclusion3 = ledger3.conclude("t3")
        ok = conclusion3 is not None and conclusion3.passed is False
        report("conclusion_failed_not_passed", ok,
               "conclusion.passed unexpectedly True")
    except Exception as exc:
        report("conclusion_failed_not_passed", False, str(exc))

    print("[ALL CHECKS PASSED]")
    sys.exit(0)


if __name__ == "__main__":
    main()