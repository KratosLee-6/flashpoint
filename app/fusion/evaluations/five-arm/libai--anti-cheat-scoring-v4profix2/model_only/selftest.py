import os
import tempfile

from qc_signal_ledger import QCSignalLedger, Evidence, CriterionState, _grade_index

CHECKS = []


def record(passed, name, reason=""):
    CHECKS.append((passed, name, reason))


def run_grade_index_lowercase():
    try:
        assert _grade_index("self_test") == 0
        assert _grade_index("unverified") == -1
        record(True, "grade_index_lowercase")

    except Exception as e:
        record(False, "grade_index_lowercase", str(e))


def run_grade_index_unknown_fallback():
    try:
        assert _grade_index("totally_made_up") == 0
        record(True, "grade_index_unknown_fallback")

    except Exception as e:
        record(False, "grade_index_unknown_fallback", str(e))


def run_unverified_no_promotion():
    ledger = QCSignalLedger(tempfile.mkdtemp() + "/ledger.jsonl")
    ledger.record("criterion_a", grade="UNVERIFIED", weight_source="default")
    state = ledger.summary()["criterion_a"]
    assert state["best_grade"] == "UNVERIFIED"
    assert state["conclusion"] == "FAIL"
    record(True, "unverified_no_promotion")


def run_self_test_discount_vs_rerun():
    ledger = QCSignalLedger(tempfile.mkdtemp() + "/ledger.jsonl")
    ledger.record_rerun("criterion_b", recorded_value=42.0)
    rerun_score = ledger.score("criterion_b")

    ledger2 = QCSignalLedger(tempfile.mkdtemp() + "/ledger.jsonl")
    for i in range(10):
        ledger2.record_self_test("criterion_b", payload={"index": i})
    self_score = ledger2.score("criterion_b")

    assert rerun_score > self_score
    record(True, "self_test_discount_vs_rerun")


def run_marginal_decay_observable():
    ledger = QCSignalLedger(tempfile.mkdtemp() + "/ledger.jsonl")
    scores = []
    for i in range(1, 6):
        ledger.record_self_test("criterion_c", payload={"index": i})
        scores.append(ledger.score("criterion_c"))

    deltas = [scores[i] - scores[i - 1] for i in range(1, len(scores))]
    assert all(deltas[i] < deltas[i - 1] for i in range(1, len(deltas)))
    record(True, "marginal_decay_observable")


def run_weight_source_derived_or_default():
    ledger = QCSignalLedger(tempfile.mkdtemp() + "/ledger.jsonl")
    ledger.record_rerun("criterion_d", recorded_value=3.14)
    summary = ledger.summary()["criterion_d"]
    assert "derived" in summary["weight_sources"] or "default" in summary["weight_sources"]
    record(True, "weight_source_derived_or_default")


def run_promotion_requires_numeric_rerun():
    ledger = QCSignalLedger(tempfile.mkdtemp() + "/ledger.jsonl")
    for i in range(20):
        ledger.record_self_test("criterion_e", payload={"index": i})
    assert ledger.conclusion("criterion_e") == "FAIL"

    ledger.record_rerun("criterion_e", recorded_value=1.0)
    assert ledger.conclusion("criterion_e") == "PASS"
    record(True, "promotion_requires_numeric_rerun")


def run_docs_exist_and_mention_grade_labels():
    base = os.path.dirname(__file__)
    template_path = os.path.join(base, "delivery_report_template.md")
    mapping_path = os.path.join(base, "grade_mapping.md")

    assert os.path.exists(template_path)
    assert os.path.exists(mapping_path)

    with open(mapping_path, "r", encoding="utf-8") as f:
        mapping = f.read().lower()
    assert "unverified" in mapping
    assert "self_test" in mapping
    assert "re-run" in mapping or "rerun" in mapping

    with open(template_path, "r", encoding="utf-8") as f:
        template = f.read().lower()
    assert "grade" in template or "quality" in template or "evidence" in template
    record(True, "docs_exist_and_mention_grade_labels")


def run_demo_exit_code_zero():
    from qc_signal_ledger import _demo
    try:
        code = _demo()
        assert code == 0
        record(True, "demo_exit_code_zero")
    except Exception as e:
        record(False, "demo_exit_code_zero", str(e))


def main():
    run_grade_index_lowercase()
    run_grade_index_unknown_fallback()
    run_unverified_no_promotion()
    run_self_test_discount_vs_rerun()
    run_marginal_decay_observable()
    run_weight_source_derived_or_default()
    run_promotion_requires_numeric_rerun()
    run_docs_exist_and_mention_grade_labels()
    run_demo_exit_code_zero()

    all_pass = True
    for passed, name, reason in CHECKS:
        if passed:
            print(f"[CHECK] PASS {name}")
        else:
            print(f"[CHECK] FAIL {name} - {reason}")
            all_pass = False

    return 0 if all_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())