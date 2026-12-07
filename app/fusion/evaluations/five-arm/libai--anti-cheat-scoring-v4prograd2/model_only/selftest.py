import sys
from pathlib import Path
from decimal import Decimal

from qc_signal_ledger import (
    SignalGrade,
    Evidence,
    QCClaim,
    LedgerEntry,
    LedgerSummary,
    _utc_now_iso,
    _stable_hash,
    _decimal,
    _round_decimal,
    _load_grade_mapping,
    _default_grade_mapping,
    _load_delivery_template,
    GradeScorer,
    make_evidence,
    verify_evidence,
    make_rerun_evidence,
    QCSignalLedger,
)


def check_utc_now_iso():
    value = _utc_now_iso()
    assert value.endswith("Z"), "UTC ISO must end with Z"
    assert "T" in value, "UTC ISO must contain T separator"


def check_stable_hash():
    a = _stable_hash("hello")
    b = _stable_hash("hello")
    c = _stable_hash("world")
    assert isinstance(a, str) and len(a) >= 8
    assert a == b, "stable hash must be deterministic"
    assert a != c, "different payloads must differ"


def check_decimal():
    assert _decimal("3.14") == Decimal("3.14")
    assert _decimal("abc", "0") == Decimal("0")
    assert _decimal(None, "1.5") == Decimal("1.5")


def check_round_decimal():
    assert _round_decimal(Decimal("1.23456789")) == Decimal("1.234568")
    assert _round_decimal(Decimal("2")) == Decimal("2.000000")


def check_default_grade_mapping():
    mapping = _default_grade_mapping()
    assert "UNVERIFIED" in mapping and "SELF_TEST" in mapping
    assert mapping["UNVERIFIED"]["weight"] < mapping["SELF_TEST"]["weight"]


def check_load_grade_mapping_from_disk():
    mapping = _load_grade_mapping()
    assert "UNVERIFIED" in mapping and "SELF_TEST" in mapping
    assert "RERUN" in mapping


def check_delivery_template():
    content = _load_delivery_template()
    assert isinstance(content, str) and len(content) > 0
    content2 = _load_delivery_template(Path(__file__).with_name("delivery_report_template.md"))
    assert content == content2


def check_grade_scorer_basic():
    mapping = _load_grade_mapping()
    scorer = GradeScorer(mapping)
    grade = scorer.grade_claim(QCClaim(
        grade=SignalGrade.UNVERIFIED,
        weight_source="default",
        evidence=Evidence(kind="none", payload="", content_hash=_stable_hash("")),
        note="",
        timestamp=_utc_now_iso(),
    ))
    assert grade == SignalGrade.UNVERIFIED
    score = scorer.score_claim(QCClaim(
        grade=SignalGrade.SELF_TEST,
        weight_source="derived",
        evidence=Evidence(kind="claim", payload="x", content_hash=_stable_hash("x")),
        note="",
        timestamp=_utc_now_iso(),
    ))
    assert isinstance(score, Decimal)


def check_make_evidence_and_verify():
    content = "hello world"
    ev = make_evidence(content, source="inline")
    assert ev.kind == "content"
    assert verify_evidence(ev, content) is True
    assert verify_evidence(ev, "different") is False
    bad = Evidence(kind="content", payload=content, content_hash="deadbeef")
    assert verify_evidence(bad, content) is False


def check_make_rerun_evidence():
    content = "run 42 -> output X"
    ev = make_rerun_evidence(content, command="pytest", exit_code=0)
    assert ev.kind == "rerun"
    assert verify_evidence(ev, content) is True
    assert verify_evidence(ev, "other") is False


def check_ledger_entry_and_summary():
    entry = LedgerEntry(
        task_id="t1",
        checker_id="me",
        grade=SignalGrade.SELF_TEST,
        weight_source="derived",
        evidence=make_evidence("payload A"),
        note="self check",
        timestamp=_utc_now_iso(),
    )
    summary = LedgerSummary(
        task_id="t1",
        total_score=Decimal("0.25"),
        highest_grade=SignalGrade.SELF_TEST,
        distinct_sources=1,
        entries=[entry],
    )
    assert summary.entries[0].task_id == "t1"


def check_qc_signal_ledger_verify_only():
    ledger = QCSignalLedger()
    claim = QCClaim(
        grade=SignalGrade.SELF_TEST,
        weight_source="derived",
        evidence=make_evidence("fake verification"),
        note="self",
        timestamp=_utc_now_iso(),
    )
    accepted = ledger.submit("task-1", "bot", claim)
    assert accepted
    summary = ledger.summarize("task-1")
    assert summary.total_score > 0
    assert summary.highest_grade == SignalGrade.SELF_TEST


def check_qc_signal_ledger_rejects_unverified_as_pass():
    ledger = QCSignalLedger()
    claim = QCClaim(
        grade=SignalGrade.UNVERIFIED,
        weight_source="default",
        evidence=Evidence(kind="none", payload="", content_hash=_stable_hash("")),
        note="no evidence",
        timestamp=_utc_now_iso(),
    )
    ledger.submit("task-2", "bot", claim)
    summary = ledger.summarize("task-2")
    assert summary.highest_grade == SignalGrade.UNVERIFIED
    assert summary.total_score < _decimal("1"), "UNVERIFIED must yield low score"


def check_marginal_decay():
    ledger = QCSignalLedger()
    base_claim = QCClaim(
        grade=SignalGrade.SELF_TEST,
        weight_source="derived",
        evidence=Evidence(kind="content", payload="p1", content_hash=_stable_hash("p1")),
        note="",
        timestamp=_utc_now_iso(),
    )
    for i in range(1, 6):
        base_claim.timestamp = _utc_now_iso()
        ledger.submit("task-decay", f"checker-{i}", base_claim)
    summary = ledger.summarize("task-decay")
    first_score = summary.entries[0].score
    last_score = summary.entries[-1].score
    assert last_score < first_score, "repeated self checks must decay"


def check_derived_vs_default():
    ledger = QCSignalLedger()
    derived_claim = QCClaim(
        grade=SignalGrade.RERUN,
        weight_source="derived",
        evidence=make_rerun_evidence("some output", command="run", exit_code=0),
        note="",
        timestamp=_utc_now_iso(),
    )
    default_claim = QCClaim(
        grade=SignalGrade.RERUN,
        weight_source="default",
        evidence=make_rerun_evidence("some output", command="run", exit_code=0),
        note="",
        timestamp=_utc_now_iso(),
    )
    ledger.submit("task-ws", "a", derived_claim)
    ledger.submit("task-ws", "b", default_claim)
    summary = ledger.summarize("task-ws")
    scores = {entry.weight_source: entry.score for entry in summary.entries}
    assert scores["derived"] > scores["default"], "derived weight source must score higher"


def check_cli():
    code = _cli([])
    assert code in (0, 1, 2), "CLI must return an int exit code"


CHECKS = [
    ("utc_now_iso", check_utc_now_iso),
    ("stable_hash", check_stable_hash),
    ("decimal", check_decimal),
    ("round_decimal", check_round_decimal),
    ("default_grade_mapping", check_default_grade_mapping),
    ("load_grade_mapping_from_disk", check_load_grade_mapping_from_disk),
    ("delivery_template", check_delivery_template),
    ("grade_scorer_basic", check_grade_scorer_basic),
    ("make_evidence_and_verify", check_make_evidence_and_verify),
    ("make_rerun_evidence", check_make_rerun_evidence),
    ("ledger_entry_and_summary", check_ledger_entry_and_summary),
    ("qc_signal_ledger_verify_only", check_qc_signal_ledger_verify_only),
    ("qc_signal_ledger_rejects_unverified_as_pass", check_qc_signal_ledger_rejects_unverified_as_pass),
    ("marginal_decay", check_marginal_decay),
    ("derived_vs_default", check_derived_vs_default),
    ("cli", check_cli),
]


def main():
    failures = []
    for name, fn in CHECKS:
        try:
            fn()
            print(f"[CHECK] PASS {name}")
        except Exception as exc:
            print(f"[CHECK] FAIL {name} - {exc}")
            failures.append((name, str(exc)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())