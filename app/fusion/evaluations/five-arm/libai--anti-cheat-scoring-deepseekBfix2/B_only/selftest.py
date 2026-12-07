import json
import math
import tempfile
import os
from pathlib import Path

from qc_signal_ledger import (
    SignalRecord,
    WeightSet,
    ScoreDetail,
    classify_signal,
    derive_weights,
    _sat,
    score_records,
    explain_score,
    SignalLedger,
    anti_cheat_assertions,
    inspect_one,
    _has_numeric_evidence,
    _extract_numeric,
)


def _make_record(**overrides):
    data = {
        "signal_id": "sig-001",
        "subject_id": "pkg-a",
        "grade": "VERIFIED",
        "owner": "owner-001",
        "evidence": {"install_ok": True, "hash": "abc"},
        "terminal": "term-001",
    }
    data.update(overrides)
    return SignalRecord(**data)


def check_classify_self_test():
    rec = SignalRecord(
        signal_id="sig-001",
        subject_id="pkg-a",
        grade="SELF_TEST",
        owner="same",
        evidence={},
        terminal="same",
    )
    out = classify_signal(
        signal_id=rec.signal_id,
        subject_id=rec.subject_id,
        owner=rec.owner,
        terminal=rec.terminal,
        evidence=rec.evidence,
    )
    if out.grade != "SELF_TEST":
        raise AssertionError(f"expected SELF_TEST, got {out.grade}")
    print("[CHECK] PASS classify_self_test")


def check_classify_same_owner():
    rec = SignalRecord(
        signal_id="sig-001",
        subject_id="pkg-a",
        grade="VERIFIED",
        owner="owner-001",
        evidence={"install_ok": True, "hash": "abc"},
        terminal="term-002",
    )
    out = classify_signal(
        signal_id=rec.signal_id,
        subject_id=rec.subject_id,
        owner=rec.owner,
        terminal=rec.terminal,
        evidence=rec.evidence,
        same_owner_verified=True,
    )
    if out.grade != "UNVERIFIED":
        raise AssertionError(f"expected UNVERIFIED, got {out.grade}")
    print("[CHECK] PASS classify_same_owner")


def check_classify_repeat():
    rec = SignalRecord(
        signal_id="sig-001",
        subject_id="pkg-a",
        grade="VERIFIED",
        owner="owner-001",
        evidence={"install_ok": True, "hash": "abc"},
        terminal="term-001",
    )
    out = classify_signal(
        signal_id=rec.signal_id,
        subject_id=rec.subject_id,
        owner=rec.owner,
        terminal=rec.terminal,
        evidence=rec.evidence,
        is_repeat=True,
    )
    if out.grade != "UNVERIFIED":
        raise AssertionError(f"expected UNVERIFIED, got {out.grade}")
    print("[CHECK] PASS classify_repeat")


def check_classify_unverified():
    rec = SignalRecord(
        signal_id="sig-001",
        subject_id="pkg-a",
        grade="UNVERIFIED",
        owner="owner-001",
        evidence={},
        terminal="term-001",
    )
    out = classify_signal(
        signal_id=rec.signal_id,
        subject_id=rec.subject_id,
        owner=rec.owner,
        terminal=rec.terminal,
        evidence=rec.evidence,
    )
    if out.grade != "UNVERIFIED":
        raise AssertionError(f"expected UNVERIFIED, got {out.grade}")
    print("[CHECK] PASS classify_unverified")


def check_classify_audited():
    rec = SignalRecord(
        signal_id="sig-001",
        subject_id="pkg-a",
        grade="VERIFIED",
        owner="owner-001",
        evidence={"install_ok": True, "hash": "abc"},
        terminal="term-001",
    )
    out = classify_signal(
        signal_id=rec.signal_id,
        subject_id=rec.subject_id,
        owner=rec.owner,
        terminal=rec.terminal,
        evidence=rec.evidence,
    )
    if out.grade != "VERIFIED":
        raise AssertionError(f"expected VERIFIED, got {out.grade}")
    print("[CHECK] PASS classify_audited")


def check_has_numeric_evidence_true():
    if not _has_numeric_evidence({"score": 4.2}):
        raise AssertionError("expected numeric evidence")
    print("[CHECK] PASS has_numeric_evidence_true")


def check_has_numeric_evidence_false():
    if _has_numeric_evidence({"text": "no number"}):
        raise AssertionError("expected no numeric evidence")
    print("[CHECK] PASS has_numeric_evidence_false")


def check_extract_numeric():
    val = _extract_numeric({"score": "4.2", "other": 1})
    if val != 4.2:
        raise AssertionError(f"expected 4.2, got {val}")
    if _extract_numeric({"text": "x"}) is not None:
        raise AssertionError("expected None")
    print("[CHECK] PASS extract_numeric")


def check_sat_shape():
    if _sat(0) != 0:
        raise AssertionError("sat(0) should be 0")
    if _sat(1000) >= 1000:
        raise AssertionError("sat must be sublinear")
    if _sat(1000) < _sat(999):
        raise AssertionError("sat must be monotonic")
    print("[CHECK] PASS sat_shape")


def check_derive_weights_derived():
    rows = [
        {"verified": 10, "like": 5, "save": 30, "comment": 0, "share": 0},
        {"verified": 8, "like": 200, "save": 2, "comment": 0, "share": 0},
        {"verified": 5, "like": 0, "save": 40, "comment": 0, "share": 0},
        {"verified": 10, "like": 5, "save": 30, "comment": 0, "share": 0},
        {"verified": 8, "like": 200, "save": 2, "comment": 0, "share": 0},
        {"verified": 5, "like": 0, "save": 40, "comment": 0, "share": 0},
        {"verified": 10, "like": 5, "save": 30, "comment": 0, "share": 0},
        {"verified": 8, "like": 200, "save": 2, "comment": 0, "share": 0},
        {"verified": 5, "like": 0, "save": 40, "comment": 0, "share": 0},
        {"verified": 10, "like": 5, "save": 30, "comment": 0, "share": 0},
        {"verified": 8, "like": 200, "save": 2, "comment": 0, "share": 0},
        {"verified": 5, "like": 0, "save": 40, "comment": 0, "share": 0},
    ]
    w = derive_weights(rows)
    if w.source != "derived":
        raise AssertionError(f"expected derived, got {w.source}")
    if not isinstance(w, WeightSet):
        raise AssertionError("expected WeightSet")
    if w.verified <= 0:
        raise AssertionError("verified weight should be positive")
    print("[CHECK] PASS derive_weights_derived")


def check_derive_weights_default():
    rows = [
        {"verified": 0, "like": 0, "save": 0, "comment": 0, "share": 0},
    ]
    w = derive_weights(rows)
    if w.source != "default":
        raise AssertionError(f"expected default, got {w.source}")
    print("[CHECK] PASS derive_weights_default")


def check_score_records_basic():
    recs = [
        SignalRecord(signal_id="s1", subject_id="A", grade="VERIFIED", owner="o1", evidence={"score": 10}),
        SignalRecord(signal_id="s2", subject_id="B", grade="UNVERIFIED", owner="o1", evidence={}),
    ]
    w = WeightSet(verified=1.0, unverified=0.1, repeat_run=0.85, self_run=0.2)
    details = score_records(recs, w)
    if len(details) != 2:
        raise AssertionError(f"expected 2 details, got {len(details)}")
    if details["A"].total <= details["B"].total:
        raise AssertionError("VERIFIED record should outrank UNVERIFIED")
    print("[CHECK] PASS score_records_basic")


def check_explain_score_contains_terms():
    rec = SignalRecord(signal_id="s1", subject_id="A", grade="VERIFIED", owner="o1", evidence={"score": 10})
    w = WeightSet(verified=1.0, unverified=0.1, repeat_run=0.85, self_run=0.2)
    detail = score_records([rec], w)["A"]
    text = explain_score(detail, w)
    if "1 复跑取证" not in text and "复跑取证" not in text:
        raise AssertionError(f"explain missing term: {text}")
    print("[CHECK] PASS explain_score_contains_terms")


def check_ledger_persistence_and_classification():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "signals.json"
        ledger = SignalLedger(path)
        rec = SignalRecord(
            signal_id="s1",
            subject_id="pkg-a",
            grade="SELF_TEST",
            owner="self",
            evidence={},
            terminal="self",
        )
        ledger.commit(rec)
        loaded = SignalLedger(path)
        recs = loaded.records()
        if len(recs) != 1:
            raise AssertionError(f"expected 1 record, got {len(recs)}")
        if recs[0].grade != "SELF_TEST":
            raise AssertionError("grade not persisted")
    print("[CHECK] PASS ledger_persistence_and_classification")


def check_anti_cheat_assertions_default():
    res = anti_cheat_assertions()
    if not res:
        raise AssertionError("expected non-empty result")
    for k, v in res.items():
        if not isinstance(k, str) or not isinstance(v, bool):
            raise AssertionError(f"bad entry {k}={v}")
    print("[CHECK] PASS anti_cheat_assertions_default")


def check_inspect_one_returns_detail():
    rec = SignalRecord(signal_id="s1", subject_id="pkg-a", grade="VERIFIED", owner="o1", evidence={"score": 1})
    detail = inspect_one(None, rec)
    if not isinstance(detail, ScoreDetail):
        raise AssertionError("expected ScoreDetail")
    if detail.grade not in ("VERIFIED", "SELF_TEST", "UNVERIFIED"):
        raise AssertionError(f"unexpected grade {detail.grade}")
    print("[CHECK] PASS inspect_one_returns_detail")


def check_self_test_no_reward():
    rec = SignalRecord(signal_id="s1", subject_id="pkg-a", grade="SELF_TEST", owner="self", evidence={}, terminal="self")
    w = WeightSet(verified=1.0, unverified=0.1, repeat_run=0.85, self_run=0.2)
    detail = score_records([rec], w)["pkg-a"]
    if detail.total > 0:
        raise AssertionError(f"SELF_TEST should score 0, got {detail.total}")
    print("[CHECK] PASS self_test_no_reward")


def check_repeat_score_marginal():
    w = WeightSet(verified=1.0, unverified=0.1, repeat_run=0.85, self_run=0.2)
    base = SignalRecord(signal_id="s1", subject_id="A", grade="VERIFIED", owner="o1", evidence={"score": 20})
    base_detail = score_records([base], w)["A"]

    recs = [base] + [
        SignalRecord(signal_id=f"r{i}", subject_id="A", grade="UNVERIFIED", owner="o1", evidence={"comment": 100})
        for i in range(10)
    ]
    spam_details = score_records(recs, w)
    spam_detail = spam_details["A"]

    if spam_detail.total <= base_detail.total:
        raise AssertionError(
            f"marginal additions should not decrease total ({spam_detail.total} vs {base_detail.total})"
        )
    if spam_detail.total >= base_detail.total * 10:
        raise AssertionError("spam should be sublinear")
    print("[CHECK] PASS repeat_score_marginal")


def main():
    checks = [
        check_classify_self_test,
        check_classify_same_owner,
        check_classify_repeat,
        check_classify_unverified,
        check_classify_audited,
        check_has_numeric_evidence_true,
        check_has_numeric_evidence_false,
        check_extract_numeric,
        check_sat_shape,
        check_derive_weights_derived,
        check_derive_weights_default,
        check_score_records_basic,
        check_explain_score_contains_terms,
        check_ledger_persistence_and_classification,
        check_anti_cheat_assertions_default,
        check_inspect_one_returns_detail,
        check_self_test_no_reward,
        check_repeat_score_marginal,
    ]
    failed = False
    for fn in checks:
        try:
            fn()
        except Exception as e:
            print(f"[CHECK] FAIL {fn.__name__} - {e}")
            failed = True
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()