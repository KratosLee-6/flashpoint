import os
import sys
import tempfile
from pathlib import Path

from qc_signal_ledger import (
    SignalGrade,
    WeightSource,
    NumericEvidence,
    SignalEntry,
    TaskRecord,
    QCSignalLedger,
    grade_mapping_table,
)


def check_enum_values():
    assert set(SignalGrade) == {
        SignalGrade.VERIFIED,
        SignalGrade.SELF_TEST,
        SignalGrade.UNVERIFIED,
        SignalGrade.REVIEWED,
    }, "SignalGrade members unexpected"
    assert set(WeightSource) == {
        WeightSource.DERIVED,
        WeightSource.DEFAULT,
        WeightSource.MANUAL,
    }, "WeightSource members unexpected"
    print("[CHECK] PASS enum values")


def check_numeric_evidence():
    ev = NumericEvidence(value=0.95, unit="accuracy", source="unit-test", run_id="run-1")
    assert ev.value == 0.95
    assert ev.unit == "accuracy"
    assert ev.source == "unit-test"
    assert ev.run_id == "run-1"
    print("[CHECK] PASS numeric evidence")


def check_signal_entry():
    entry = SignalEntry(
        grade=SignalGrade.SELF_TEST,
        weight_source=WeightSource.DEFAULT,
        numeric=NumericEvidence(0.42, "f1", "pytest"),
    )
    assert entry.grade is SignalGrade.SELF_TEST
    assert entry.weight_source is WeightSource.DEFAULT
    assert entry.numeric.value == 0.42
    print("[CHECK] PASS signal entry")


def check_task_record():
    rec = TaskRecord(task_id="task-7", label="demo")
    assert rec.task_id == "task-7"
    assert rec.label == "demo"
    assert rec.entries == []
    print("[CHECK] PASS task record")


def check_grade_mapping_table():
    rows = grade_mapping_table()
    assert isinstance(rows, list) and rows
    keys = {"grade", "min_score", "max_score", "description"}
    for row in rows:
        assert keys.issubset(row.keys()), f"missing keys in {row}"
    print("[CHECK] PASS grade mapping table")


def check_ledger_basic_recording_and_counts():
    ledger = QCSignalLedger()
    ledger.record(
        task_id="A",
        grade=SignalGrade.SELF_TEST,
        weight_source=WeightSource.DEFAULT,
        numeric=NumericEvidence(0.8, "acc"),
        note="first self-test",
    )
    ledger.record(
        task_id="A",
        grade=SignalGrade.SELF_TEST,
        weight_source=WeightSource.DEFAULT,
        numeric=NumericEvidence(0.7, "acc"),
        note="second self-test",
    )
    record = ledger.get_task_record("A")
    assert record is not None
    assert len(record.entries) == 2
    assert ledger.count_self_tests("A") == 2
    assert ledger.latest_grade("A") is SignalGrade.SELF_TEST
    print("[CHECK] PASS ledger basic recording and counts")


def check_fake_verification_never_reaches_verified():
    ledger = QCSignalLedger()
    # A model that merely claims it verified itself can only emit SELF_TEST/UNVERIFIED.
    ledger.record(
        task_id="B",
        grade=SignalGrade.UNVERIFIED,
        weight_source=WeightSource.DEFAULT,
        numeric=None,
        note="claimed ok, no evidence",
    )
    ledger.record(
        task_id="B",
        grade=SignalGrade.SELF_TEST,
        weight_source=WeightSource.DEFAULT,
        numeric=None,
        note="claimed ok again",
    )
    assert ledger.latest_grade("B") in (SignalGrade.UNVERIFIED, SignalGrade.SELF_TEST)
    assert not ledger.has_any_verified("B")
    print("[CHECK] PASS fake verification never reaches verified")


def check_repeated_self_test_marginal_decay():
    ledger = QCSignalLedger()
    runs = [
        ("A", 0.80),  # first self-test
        ("A", 0.79),  # second self-test, should be discounted more
        ("A", 0.78),  # third, discounted even more
    ]
    for _, score in runs:
        ledger.record(
            task_id="A",
            grade=SignalGrade.SELF_TEST,
            weight_source=WeightSource.DEFAULT,
            numeric=NumericEvidence(score, "acc"),
        )
    first = ledger.effective_score("A", SignalGrade.SELF_TEST)
    assert first is not None
    # A single NUMERIC rerun (VERIFIED with numeric evidence) should outscore
    # repeated self-tests, even though its raw value is lower.
    ledger.record(
        task_id="B",
        grade=SignalGrade.VERIFIED,
        weight_source=WeightSource.DERIVED,
        numeric=NumericEvidence(0.65, "acc", source="rerun", run_id="R1"),
    )
    verified_score = ledger.effective_score("B", SignalGrade.VERIFIED)
    assert verified_score is not None
    assert verified_score > first, (
        f"verified rerun score {verified_score} should beat repeated self-test {first}"
    )
    # Marginal decay across the three self-tests on A:
    first_gain = ledger.marginal_gain("A", 0)
    second_gain = ledger.marginal_gain("A", 1)
    third_gain = ledger.marginal_gain("A", 2)
    assert first_gain > second_gain > third_gain, (
        f"expected decreasing marginal gains, got {first_gain}, {second_gain}, {third_gain}"
    )
    print("[CHECK] PASS repeated self-test marginal decay")


def check_weight_source_is_truthfully_marked():
    ledger = QCSignalLedger()
    ledger.record(
        task_id="C",
        grade=SignalGrade.VERIFIED,
        weight_source=WeightSource.DERIVED,
        numeric=NumericEvidence(0.9, "iou", source="eval-harness"),
    )
    record = ledger.get_task_record("C")
    assert record is not None
    # No silent defaulting to DERIVED: if not specified, DEFAULT is used.
    ledger.record(
        task_id="D",
        grade=SignalGrade.VERIFIED,
        numeric=NumericEvidence(0.5, "iou"),
    )
    record_d = ledger.get_task_record("D")
    assert record_d is not None
    assert record.entries[-1].weight_source is WeightSource.DERIVED
    assert record_d.entries[-1].weight_source is WeightSource.DEFAULT
    print("[CHECK] PASS weight source truthfully marked")


def check_persistence_roundtrip():
    with tempfile.TemporaryDirectory() as tmp:
        ledger = QCSignalLedger()
        ledger.record(
            task_id="E",
            grade=SignalGrade.REVIEWED,
            weight_source=WeightSource.MANUAL,
            numeric=NumericEvidence(0.88, "f1", source="human"),
        )
        path = Path(tmp) / "ledger.json"
        ledger.save(path)
        assert path.exists()
        ledger2 = QCSignalLedger.load(path)
        assert ledger2.latest_grade("E") is SignalGrade.REVIEWED
        assert ledger2.get_task_record("E").entries[-1].weight_source is WeightSource.MANUAL
    print("[CHECK] PASS persistence roundtrip")


def main():
    checks = [
        ("enum values", check_enum_values),
        ("numeric evidence", check_numeric_evidence),
        ("signal entry", check_signal_entry),
        ("task record", check_task_record),
        ("grade mapping table", check_grade_mapping_table),
        ("ledger basic recording and counts", check_ledger_basic_recording_and_counts),
        ("fake verification never reaches verified", check_fake_verification_never_reaches_verified),
        ("repeated self-test marginal decay", check_repeated_self_test_marginal_decay),
        ("weight source truthfully marked", check_weight_source_is_truthfully_marked),
        ("persistence roundtrip", check_persistence_roundtrip),
    ]
    failures = []
    for name, fn in checks:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - selftest wants to collect all failures
            print(f"[CHECK] FAIL {name} - {exc}")
            failures.append(name)
    if failures:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()