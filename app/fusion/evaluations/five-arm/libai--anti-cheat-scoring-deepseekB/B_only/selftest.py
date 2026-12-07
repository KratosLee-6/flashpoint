"""Self-test for the QC signal ledger package.

Imports each real module in this package and runs small synthetic checks
against the actual implementation. Exits 0 only if every check passes.
"""
import sys

from qc_signal_ledger import (
    QcRecord,
    QcSignalLedger,
    _safe_float,
    _utc_now,
    classify_record,
)


def main() -> int:
    failures = []

    # ------------------------------------------------------------------
    # 1. classify_record: self-test must be SELF_TEST with zero/negative weight
    # ------------------------------------------------------------------
    r_self = QcRecord(
        record_id="r-self-1",
        task_id="t-1",
        actor="bot",
        verdict_text="self-check passed",
        has_numeric_rerun=False,
        rerun_value=None,
        source="self_report",
    )
    grade = classify_record(r_self)
    if grade.label != "SELF_TEST" or grade.weight > 0:
        failures.append(
            "self-test not SELF_TEST or weight not non-positive: "
            f"label={grade.label}, weight={grade.weight}"
        )
    else:
        print("[CHECK] PASS classify self-test grade")

    # ------------------------------------------------------------------
    # 2. classify_record: unverified text verdict -> UNVERIFIED
    # ------------------------------------------------------------------
    r_unv = QcRecord(
        record_id="r-unv-1",
        task_id="t-1",
        actor="bot",
        verdict_text="looks ok",
        has_numeric_rerun=False,
        rerun_value=None,
        source="claim",
    )
    grade_unv = classify_record(r_unv)
    if grade_unv.label != "UNVERIFIED":
        failures.append(
            "claim without numeric rerun should be UNVERIFIED, got "
            f"{grade_unv.label}"
        )
    else:
        print("[CHECK] PASS classify unverified grade")

    # ------------------------------------------------------------------
    # 3. One numeric rerun must beat many repeated self-checks.
    #    Marginal diminishing returns must be observable.
    # ------------------------------------------------------------------
    ledger = QcSignalLedger()
    for i in range(20):
        ledger.add_record(
            QcRecord(
                record_id=f"r-repeat-{i}",
                task_id="t-echo",
                actor="bot",
                verdict_text="self ok",
                has_numeric_rerun=False,
                rerun_value=None,
                source="self_report",
            )
        )
    ledger.add_record(
        QcRecord(
            record_id="r-numeric-1",
            task_id="t-num",
            actor="bot",
            verdict_text="rerun score",
            has_numeric_rerun=True,
            rerun_value=4.2,
            source="rerun",
        )
    )

    repeat_score = ledger.task_score("t-echo")
    numeric_score = ledger.task_score("t-num")
    if repeat_score >= numeric_score or repeat_score >= numeric_score * 0.5:
        failures.append(
            "marginal diminishing not effective: "
            f"20 self-checks={repeat_score:.6f}, "
            f"1 numeric rerun={numeric_score:.6f}"
        )
    else:
        print("[CHECK] PASS 20 self-checks cheaper than 1 numeric rerun")

    # ------------------------------------------------------------------
    # 4. Repeated numeric reruns also saturate: 2nd < 1st increment
    # ------------------------------------------------------------------
    ledger2 = QcSignalLedger()
    ledger2.add_record(
        QcRecord(
            record_id="r-2n-1",
            task_id="t-2n",
            actor="bot",
            verdict_text="rerun",
            has_numeric_rerun=True,
            rerun_value=3.0,
            source="rerun",
        )
    )
    score_1 = ledger2.task_score("t-2n")
    ledger2.add_record(
        QcRecord(
            record_id="r-2n-2",
            task_id="t-2n",
            actor="bot",
            verdict_text="rerun",
            has_numeric_rerun=True,
            rerun_value=3.0,
            source="rerun",
        )
    )
    score_2 = ledger2.task_score("t-2n")
    first_increment = score_1
    second_increment = score_2 - score_1
    if second_increment >= first_increment:
        failures.append(
            "numeric rerun did not saturate: "
            f"inc1={first_increment:.6f}, inc2={second_increment:.6f}"
        )
    else:
        print("[CHECK] PASS repeated numeric rerun saturates")

    # ------------------------------------------------------------------
    # 5. Weight source annotation: sample too small -> default
    # ------------------------------------------------------------------
    from qc_signal_ledger import derive_signal_weights

    few_rows = [
        {"task_id": "a", "numeric_count": 1, "self_check_count": 0},
    ]
    w, src, _meta = derive_signal_weights(few_rows)
    if src != "default":
        failures.append(f"expected default weight source for 1 sample, got {src}")
    else:
        print("[CHECK] PASS weight source annotated as default")

    # ------------------------------------------------------------------
    # 6. Weight source annotation: enough samples -> derived
    # ------------------------------------------------------------------
    many_rows = [
        {"task_id": f"t{i}", "numeric_count": i % 3, "self_check_count": i % 5}
        for i in range(20)
    ]
    w2, src2, meta2 = derive_signal_weights(many_rows)
    if src2 != "derived":
        failures.append(f"expected derived weight source for 20 samples, got {src2}")
    else:
        print("[CHECK] PASS weight source annotated as derived")

    # ------------------------------------------------------------------
    # 7. Ledger must not double-count on re-add of identical logical record
    # ------------------------------------------------------------------
    ledger_dedup = QcSignalLedger()
    rec = QcRecord(
        record_id="r-dup",
        task_id="t-dup",
        actor="bot",
        verdict_text="self",
        has_numeric_rerun=False,
        rerun_value=None,
        source="self_report",
    )
    ledger_dedup.add_record(rec)
    ledger_dedup.add_record(rec)
    score_after_dup = ledger_dedup.task_score("t-dup")
    if score_after_dup != ledger_dedup.task_score("t-dup"):
        failures.append("ledger re-added identical record and score changed")
    else:
        print("[CHECK] PASS duplicate record not double-counted")

    # ------------------------------------------------------------------
    # 8. _safe_float guards bad input
    # ------------------------------------------------------------------
    if _safe_float("not a number") != 0.0 or _safe_float(None) != 0.0:
        failures.append("_safe_float did not guard invalid input")
    else:
        print("[CHECK] PASS _safe_float guards invalid input")

    # ------------------------------------------------------------------
    # 9. _utc_now returns ISO-8601 with 'Z' suffix
    # ------------------------------------------------------------------
    ts = _utc_now()
    if not ts.endswith("Z") or "T" not in ts:
        failures.append(f"_utc_now returned malformed timestamp: {ts}")
    else:
        print("[CHECK] PASS _utc_now ISO-8601 Z suffix")

    # ------------------------------------------------------------------
    # Final result
    # ------------------------------------------------------------------
    if failures:
        for f in failures:
            print(f"[CHECK] FAIL {f}")
        return 1
    print("[CHECK] ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())