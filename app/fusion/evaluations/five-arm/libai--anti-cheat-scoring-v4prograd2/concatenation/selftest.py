#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Self-test for the QC Signal Ledger package.

Runs real code paths from qc_signal_ledger.py using small synthetic data.
Exits 0 when all checks pass, 1 otherwise. Prints one line per check.
"""

import copy
import json
import math
import sys
import tempfile
from pathlib import Path


PASS_LINE = "[CHECK] PASS {}"
FAIL_LINE = "[CHECK] FAIL {} - {}"


def _failures(reasons):
    """Accumulate failures and return a readable summary."""
    if not reasons:
        return ""
    return "; ".join(reasons)


def main() -> int:
    """Run all checks and return the process exit code."""
    # Import the module under test. It lives beside this file.
    try:
        import qc_signal_ledger as qsl
    except Exception as exc:  # pragma: no cover - import failure is terminal
        print(FAIL_LINE.format("import qc_signal_ledger", repr(exc)))
        return 1

    failures: list[str] = []

    # ---------------------------------------------------------------- check 1
    # default_weights returns normalized weights with expected keys.
    try:
        w = qsl.default_weights()
        expected_keys = {"verified", "rerun", "self_test", "same_owner",
                         "repeat", "unverified"}
        if not expected_keys.issubset(w.keys()):
            failures.append("default_weights missing keys: {}"
                            .format(expected_keys - set(w.keys())))
        else:
            total = sum(w[k] for k in expected_keys)
            if not math.isclose(total, 1.0, rel_tol=1e-9):
                failures.append("default_weights sum not 1.0: {:.12f}"
                                .format(total))
    except Exception as exc:
        failures.append("default_weights raised: {!r}".format(exc))

    if failures:
        print(FAIL_LINE.format("default_weights normalization",
                               _failures(failures)))
        print(FAIL_LINE.format("remaining checks skipped",
                               "early dependency failure"))
        return 1
    print(PASS_LINE.format("default_weights normalization"))

    # ---------------------------------------------------------------- check 2
    # saturating performs log1p, saturating_capped respects cap.
    try:
        if not math.isclose(qsl.saturating(9.0), math.log1p(9.0)):
            failures.append("saturating(9.0) mismatch")
        if qsl.saturating(-1) != float("-inf"):
            failures.append("saturating(-1) should be -inf")
        if not math.isclose(qsl.saturating_capped(100.0, 2.0), 2.0):
            failures.append("saturating_capped cap not enforced")
        if not math.isclose(qsl.saturating_capped(1.0, 2.0),
                            math.log1p(1.0)):
            failures.append("saturating_capped below cap mismatch")
    except Exception as exc:
        failures.append("saturating helpers raised: {!r}".format(exc))

    if failures:
        print(FAIL_LINE.format("saturating helpers", _failures(failures)))
        print(FAIL_LINE.format("remaining checks skipped",
                               "early dependency failure"))
        return 1
    print(PASS_LINE.format("saturating helpers"))

    # ---------------------------------------------------------------- check 3
    # Evidence validation rejects empty / bad grades but allows valid grades.
    try:
        ev = qsl.Evidence(grade="SELF_TEST", source="unit-test",
                          detail="self-reported")
        if ev.grade != "SELF_TEST":
            failures.append("valid Evidence grade not preserved")
    except Exception as exc:
        failures.append("valid Evidence should not raise: {!r}".format(exc))

    try:
        qsl.Evidence(grade="NOT_A_GRADE", source="unit-test", detail="x")
        failures.append("invalid grade accepted")
    except qsl.InvalidGradeError:
        pass
    except Exception as exc:
        failures.append("invalid grade raised wrong exception: {!r}"
                        .format(exc))

    if failures:
        print(FAIL_LINE.format("evidence grade validation",
                               _failures(failures)))
        print(FAIL_LINE.format("remaining checks skipped",
                               "early dependency failure"))
        return 1
    print(PASS_LINE.format("evidence grade validation"))

    # ---------------------------------------------------------------- check 4
    # TaskLedger rejects duplicate evidence (same fingerprint).
    try:
        ledger = qsl.TaskLedger(task_id="t-1")
        ledger.add_evidence(qsl.Evidence(grade="UNVERIFIED",
                                        source="self",
                                        detail="bare checkbox"))
        ledger.add_evidence(qsl.Evidence(grade="UNVERIFIED",
                                        source="self",
                                        detail="bare checkbox"))
        failures.append("duplicate evidence accepted")
    except qsl.DuplicateEvidenceError:
        pass
    except Exception as exc:
        failures.append("duplicate evidence raised wrong exception: {!r}"
                        .format(exc))

    if failures:
        print(FAIL_LINE.format("duplicate evidence rejection",
                               _failures(failures)))
        print(FAIL_LINE.format("remaining checks skipped",
                               "early dependency failure"))
        return 1
    print(PASS_LINE.format("duplicate evidence rejection"))

    # ---------------------------------------------------------------- check 5
    # Pseudo-validation sample stays UNVERIFIED / SELF_TEST and never reaches
    # an accepted conclusion (Grade PASSED threshold respects evidence).
    try:
        ledger = qsl.TaskLedger(task_id="t-2")
        ledger.add_evidence(qsl.Evidence(grade="SELF_TEST", source="self",
                                         detail="self check"))
        res = ledger.quality_result(qsl.default_weights())
        # The result must not be accepted.
        if getattr(res, "accepted", True):
            failures.append("SELF_TEST-only result accepted")
        if getattr(res, "grade", None) != "UNVERIFIED":
            failures.append("SELF_TEST-only result grade != UNVERIFIED: {!r}"
                            .format(getattr(res, "grade", None)))
    except Exception as exc:
        failures.append("pseudo-validation check raised: {!r}".format(exc))

    if failures:
        print(FAIL_LINE.format("pseudo-validation downgrade",
                               _failures(failures)))
        print(FAIL_LINE.format("remaining checks skipped",
                               "early dependency failure"))
        return 1
    print(PASS_LINE.format("pseudo-validation downgrade"))

    # ---------------------------------------------------------------- check 6
    # Repeated self-tests have diminishing cumulative scores; a single
    # numeric rerun (VERIFIED) scores strictly higher than many self-tests.
    try:
        weights = qsl.default_weights()
        ledger_self = qsl.TaskLedger(task_id="t-3")
        for i in range(8):
            ledger_self.add_evidence(qsl.Evidence(
                grade="SELF_TEST", source="self",
                detail="self check #{}".format(i)))
        self_score = ledger_self.score(weights)

        ledger_rerun = qsl.TaskLedger(task_id="t-4")
        ledger_rerun.add_evidence(qsl.Evidence(
            grade="VERIFIED", source="rerun",
            detail="numeric value 3.2"))
        rerun_score = ledger_rerun.score(weights)

        if not (rerun_score > self_score):
            failures.append("rerun score {:.6f} not > self score {:.6f}"
                            .format(rerun_score, self_score))

        # Check diminishing marginal contribution of repeated self-tests.
        trial_scores = []
        trial_ledger = qsl.TaskLedger(task_id="t-diminishing")
        for i in range(4):
            trial_ledger.add_evidence(qsl.Evidence(
                grade="SELF_TEST", source="self",
                detail="check #{}".format(i)))
            trial_scores.append(trial_ledger.score(weights))
        deltas = [trial_scores[k] - trial_scores[k - 1]
                  for k in range(1, len(trial_scores))]
        if (deltas and deltas[0] > 0 and
                any(deltas[j + 1] > deltas[j]
                    for j in range(len(deltas) - 1))):
            failures.append("self-test marginal contribution not diminishing "
                            "({})".format(deltas))
    except Exception as exc:
        failures.append("score comparison raised: {!r}".format(exc))

    if failures:
        print(FAIL_LINE.format("self-test vs numeric rerun scoring",
                               _failures(failures)))
        print(FAIL_LINE.format("remaining checks skipped",
                               "early dependency failure"))
        return 1
    print(PASS_LINE.format("self-test vs numeric rerun scoring"))

    # ---------------------------------------------------------------- check 7
    # derive_weights marks its source field honestly as derived or default.
    # With too little data it must return default, not pretend derivation.
    try:
        rows_small = [
            {"verified": 1, "like": 0, "save": 0},
        ]
        w_small, source_small, _ = qsl.derive_weights(rows_small)
        if source_small != "default":
            failures.append("small sample source not 'default': {!r}"
                            .format(source_small))
        for key in ("verified", "like", "save", "comment", "share"):
            if key not in w_small:
                failures.append("small sample weights missing key {}".format(
                    key))
                break

        rows_rich = [
            {"verified": 8, "like": 200, "save": 30, "comment": 10,
             "share": 5},
            {"verified": 10, "like": 5, "save": 90, "comment": 4,
             "share": 2},
            {"verified": 3, "like": 50, "save": 70, "comment": 0,
             "share": 9},
            {"verified": 12, "like": 300, "save": 15, "comment": 8,
             "share": 6},
            {"verified": 5, "like": 25, "save": 60, "comment": 1,
             "share": 0},
        ]
        w_rich, source_rich, meta_rich = qsl.derive_weights(rows_rich)
        if source_rich not in ("derived", "default"):
            failures.append("rich sample source invalid: {!r}".format(
                source_rich))
        for key in ("verified", "like", "save", "comment", "share"):
            if key not in w_rich:
                failures.append("rich sample weights missing key {}".format(
                    key))
                break
    except Exception as exc:
        failures.append("derive_weights raised: {!r}".format(exc))

    if failures:
        print(FAIL_LINE.format("derive_weights source labeling",
                               _failures(failures)))
        print(FAIL_LINE.format("remaining checks skipped",
                               "early dependency failure"))
        return 1
    print(PASS_LINE.format("derive_weights source labeling"))

    # ---------------------------------------------------------------- check 8
    # QCSignalLedger full pipeline: pseudo-validation evidence stays
    # UNVERIFIED, ledger persistence + inspection work end-to-end.
    try:
        with tempfile.TemporaryDirectory() as tmp:
            book = qsl.QCSignalLedger(Path(tmp) / "signals.json")
            pack_key = "pack-demo"
            book.record_evidence(
                pack_id=pack_key,
                terminal_id="term-1",
                owner="owner-1",
                grade="SELF_TEST",
                source="self",
                detail="no numeric rerun",
            )
            result = book.inspect(pack_key)
            if result.get("grade") != "UNVERIFIED":
                failures.append("QCSignalLedger SELF_TEST grade not "
                                "UNVERIFIED: {!r}".format(result.get("grade")))
            if result.get("accepted", True):
                failures.append("QCSignalLedger SELF_TEST accepted")

            book.record_evidence(
                pack_id=pack_key,
                terminal_id="term-2",
                owner="owner-2",
                grade="VERIFIED",
                source="rerun",
                detail="numeric value 5.1",
            )
            result2 = book.inspect(pack_key)
            if result2.get("grade") != "VERIFIED":
                failures.append("QCSignalLedger VERIFIED grade not "
                                "VERIFIED: {!r}".format(result2.get("grade")))

            # Persistence round-trip.
            book2 = qsl.QCSignalLedger(Path(tmp) / "signals.json")
            if not book2.inspect(pack_key):
                failures.append("QCSignalLedger persistence lost data")
    except Exception as exc:
        failures.append("QCSignalLedger pipeline raised: {!r}".format(exc))

    if failures:
        print(FAIL_LINE.format("QCSignalLedger pipeline", _failures(failures)))
        print(FAIL_LINE.format("remaining checks skipped",
                               "early dependency failure"))
        return 1
    print(PASS_LINE.format("QCSignalLedger pipeline"))

    # ---------------------------------------------------------------- check 9
    # JSON serialization round-trip for LedgerEntry preserves fields.
    try:
        entry = qsl.LedgerEntry(
            task_id="t-json",
            evidence=[
                qsl.Evidence(grade="VERIFIED", source="rerun",
                             detail="value 2.2"),
                qsl.Evidence(grade="SELF_TEST", source="self",
                             detail="extra check"),
            ],
        )
        as_dict = qsl.entry_to_json(entry)
        restored = qsl.entry_from_json(as_dict)
        if restored.task_id != entry.task_id:
            failures.append("round-trip task_id drift")
        if len(restored.evidence) != len(entry.evidence):
            failures.append("round-trip evidence count drift")
        if restored.evidence[0].grade != "VERIFIED":
            failures.append("round-trip evidence grade drift")
    except Exception as exc:
        failures.append("entry JSON round-trip raised: {!r}".format(exc))

    if failures:
        print(FAIL_LINE.format("entry JSON round-trip", _failures(failures)))
        print(FAIL_LINE.format("remaining checks skipped",
                               "early dependency failure"))
        return 1
    print(PASS_LINE.format("entry JSON round-trip"))

    # ---------------------------------------------------------------- check 10
    # ensure_resource_files writes the two documentation artifacts.
    try:
        with tempfile.TemporaryDirectory() as tmp:
            created = qsl.ensure_resource_files(tmp)
            expected_names = {
                "delivery_report_template.md",
                "grade_mapping.md",
            }
            written_names = {Path(p).name for p in created}
            if not expected_names.issubset(written_names):
                failures.append("missing resources: {}".format(
                    expected_names - written_names))
            for name in expected_names:
                p = Path(tmp) / name
                if not p.exists() or p.stat().st_size == 0:
                    failures.append("resource {} empty or missing".format(name))
                    break
    except Exception as exc:
        failures.append("ensure_resource_files raised: {!r}".format(exc))

    if failures:
        print(FAIL_LINE.format("resource file generation",
                               _failures(failures)))
        print(FAIL_LINE.format("remaining checks skipped",
                               "early dependency failure"))
        return 1
    print(PASS_LINE.format("resource file generation"))

    # ---------------------------------------------------------------- check 11
    # render_delivery_report produces a complete report even for
    # rejected/pseudo-validated results, without pretending acceptance.
    try:
        result = qsl.QualityResult(
            grade="UNVERIFIED",
            accepted=False,
            score=0.0,
            scores_by_grade={"SELF_TEST": 0.0},
            task_id="t-report",
        )
        report = qsl.render_delivery_report(result)
        if "UNVERIFIED" not in report:
            failures.append("report missing grade")
        if report.strip() == "":
            failures.append("report empty")
    except Exception as exc:
        failures.append("render_delivery_report raised: {!r}".format(exc))

    if failures:
        print(FAIL_LINE.format("delivery report rendering",
                               _failures(failures)))
        print(FAIL_LINE.format("remaining checks skipped",
                               "early dependency failure"))
        return 1
    print(PASS_LINE.format("delivery report rendering"))

    # ---------------------------------------------------------------- all done
    if failures:
        print(FAIL_LINE.format("final result", _failures(failures)))
        return 1
    print("[CHECK] PASS all checks")
    return 0


if __name__ == "__main__":
    sys.exit(main())