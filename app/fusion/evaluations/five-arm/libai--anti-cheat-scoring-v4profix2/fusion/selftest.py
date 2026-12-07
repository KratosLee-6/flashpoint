import sys
from pathlib import Path
from typing import Optional, Sequence

from qc_signal_ledger import (
    AuditRoute,
    CheckFailure,
    EvidenceRecord,
    EvidenceStatus,
    SignalEvent,
    ScoredSignal,
    append_audit_entry,
    audit_summary,
    load_audit_ledger,
    mandatory_records,
    process_events,
    rank_scored,
    render_summary,
    route_and_check,
    route_for_event,
    score_event,
    score_for_route,
    sha256_hex,
)


def check_sha256_deterministic() -> bool:
    return sha256_hex("abc") == sha256_hex("abc") and sha256_hex("abc") != sha256_hex("abd")


def check_route_mapping() -> bool:
    verified = SignalEvent(
        pack_id="p1",
        terminal_id="t1",
        owner="alice",
        claim="VERIFIED",
        evidence_source="verify:ok",
        raw_score="90",
    )
    unverified = SignalEvent(
        pack_id="p2",
        terminal_id="t2",
        owner="bob",
        claim="UNVERIFIED",
        evidence_source=None,
        raw_score=None,
    )
    return route_for_event(verified) == AuditRoute.VERIFIED and route_for_event(unverified) == AuditRoute.UNVERIFIED


def check_mandatory_records_complete() -> bool:
    routes = list(AuditRoute)
    for r in routes:
        recs = mandatory_records(r)
        if not isinstance(recs, tuple) or any(not isinstance(x, str) for x in recs):
            return False
    return True


def check_unverified_blocked_from_scoring() -> bool:
    ev = SignalEvent(
        pack_id="p3",
        terminal_id="t3",
        owner="carol",
        claim="UNVERIFIED",
        evidence_source=None,
        raw_score=None,
    )
    return score_event(ev) is None


def check_verified_with_hash_scores() -> bool:
    evidence = "verified terminal signature data"
    ev = SignalEvent(
        pack_id="p4",
        terminal_id="t4",
        owner="dave",
        claim="VERIFIED",
        evidence_source=evidence,
        raw_score=None,
    )
    scored = score_event(ev)
    if scored is None:
        return False
    expected_hash = sha256_hex(evidence)
    return scored.evidence_hash == expected_hash and scored.score >= 0


def check_hash_missing_does_not_score() -> bool:
    ev = SignalEvent(
        pack_id="p5",
        terminal_id="t5",
        owner="erin",
        claim="VERIFIED",
        evidence_source="",
        raw_score=None,
    )
    return score_event(ev) is None


def check_process_events_appends_and_scores() -> bool:
    events = [
        SignalEvent(
            pack_id="p6",
            terminal_id="t6",
            owner="frank",
            claim="VERIFIED",
            evidence_source="ev6",
            raw_score=None,
        ),
        SignalEvent(
            pack_id="p7",
            terminal_id="t7",
            owner="grace",
            claim="UNVERIFIED",
            evidence_source=None,
            raw_score=None,
        ),
    ]
    scored, summary = process_events(events)
    if len(scored) != 1 or scored[0].pack_id != "p6":
        return False
    return summary["unverified_count"] == 1 and summary["total_events"] == 2


def check_rank_scored_sorts_descending() -> bool:
    scored_list = [
        ScoredSignal(
            pack_id="low",
            terminal_id="t",
            owner="o",
            route=AuditRoute.VERIFIED,
            evidence_status=EvidenceStatus.CHECKED,
            evidence_hash=sha256_hex("low"),
            score=1,
            failures=(),
        ),
        ScoredSignal(
            pack_id="high",
            terminal_id="t",
            owner="o",
            route=AuditRoute.AUDITED,
            evidence_status=EvidenceStatus.CHECKED,
            evidence_hash=sha256_hex("high"),
            score=10,
            failures=(),
        ),
    ]
    ranked = rank_scored(scored_list)
    return ranked[0].pack_id == "high" and ranked[1].pack_id == "low"


def check_audit_summary_fields() -> bool:
    summary = audit_summary([])
    required = {
        "total_events",
        "scored_count",
        "unverified_count",
        "audit_route_counts",
        "failures",
        "signals",
    }
    return required.issubset(summary.keys())


def check_render_summary_contains_numbers() -> bool:
    summary = audit_summary([])
    rendered = render_summary(summary)
    return "0" in rendered and "UNVERIFIED" in rendered


def check_ledger_save_load_roundtrip(tmp_path: Path) -> bool:
    ledger_path = tmp_path / "ledger.json"
    ev = SignalEvent(
        pack_id="p8",
        terminal_id="t8",
        owner="heidi",
        claim="VERIFIED",
        evidence_source="ev8",
        raw_score=None,
    )
    routed = route_and_check(ev)
    append_audit_entry(
        ledger_path,
        event=ev,
        route=routed.route,
        evidence_status=routed.evidence_status,
        failures=routed.failures,
        score_hint=score_for_route(routed.route) if routed.evidence_status == EvidenceStatus.CHECKED else None,
    )
    ledger = load_audit_ledger(ledger_path)
    return len(ledger.entries) == 1 and ledger.entries[0]["pack_id"] == "p8"


def check_route_and_check_verified_ok() -> bool:
    ev = SignalEvent(
        pack_id="p9",
        terminal_id="t9",
        owner="ivan",
        claim="VERIFIED",
        evidence_source="verified source",
        raw_score=None,
    )
    routed = route_and_check(ev)
    return (
        routed.route == AuditRoute.VERIFIED
        and routed.evidence_status == EvidenceStatus.CHECKED
        and len(routed.failures) == 0
    )


def check_route_and_check_unverified_fails() -> bool:
    ev = SignalEvent(
        pack_id="p10",
        terminal_id="t10",
        owner="judy",
        claim="UNVERIFIED",
        evidence_source=None,
        raw_score=None,
    )
    routed = route_and_check(ev)
    return (
        routed.route == AuditRoute.UNVERIFIED
        and routed.evidence_status == EvidenceStatus.MISSING
        and CheckFailure.MISSING_EVIDENCE in routed.failures
    )


def main() -> int:
    checks = [
        ("sha256 deterministic", lambda: check_sha256_deterministic()),
        ("route mapping verified/unverified", lambda: check_route_mapping()),
        ("mandatory records all routes", lambda: check_mandatory_records_complete()),
        ("unverified blocked from scoring", lambda: check_unverified_blocked_from_scoring()),
        ("verified with hash scores", lambda: check_verified_with_hash_scores()),
        ("hash missing does not score", lambda: check_hash_missing_does_not_score()),
        ("process events appends and scores", lambda: check_process_events_appends_and_scores()),
        ("rank scored sorts descending", lambda: check_rank_scored_sorts_descending()),
        ("audit summary required fields", lambda: check_audit_summary_fields()),
        ("render summary contains numbers", lambda: check_render_summary_contains_numbers()),
    ]

    tmp_path = Path(__file__).parent / "tmp_selftest_ledger"
    tmp_path.mkdir(exist_ok=True)
    checks.append(("ledger save/load roundtrip", lambda: check_ledger_save_load_roundtrip(tmp_path)))
    checks.append(("route_and_check verified ok", lambda: check_route_and_check_verified_ok()))
    checks.append(("route_and_check unverified fails", lambda: check_route_and_check_unverified_fails()))

    all_passed = True
    for name, fn in checks:
        try:
            result = fn()
        except Exception as exc:  # noqa: BLE001
            result = False
            reason = f"exception: {exc}"
        else:
            reason = "check returned False"
        if result:
            print(f"[CHECK] PASS {name}")
        else:
            all_passed = False
            print(f"[CHECK] FAIL {name} - {reason}")

    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())