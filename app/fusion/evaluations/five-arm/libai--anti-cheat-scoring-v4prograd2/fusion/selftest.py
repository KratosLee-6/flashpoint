import hashlib
import hmac
import json
import sys
import tempfile
import os

from qc_signal_ledger import (
    SignalLevel,
    EvidenceCheck,
    AuditRoute,
    EvidenceRecord,
    SignalEvent,
    AuditSummaryItem,
    AuditLedger,
    SignalAuditRouter,
    hmac_compare,
    create_event,
)


def make_hmac(key: str, msg: str) -> str:
    return hmac.new(key.encode(), msg.encode(), hashlib.sha256).hexdigest()


def check_signal_level_enum():
    levels = {level.name: level.value for level in SignalLevel}
    assert levels["UNVERIFIED"] is not None
    assert levels["VERIFIED"] is not None
    assert levels["AUDITED"] is not None
    assert SignalLevel.UNVERIFIED != SignalLevel.VERIFIED


def check_evidence_check_enum():
    names = [c.name for c in EvidenceCheck]
    assert "SELF_TEST" in names
    assert "SAME_OWNER" in names
    assert "REPEAT" in names
    assert "UNVERIFIED" in names
    assert "VERIFIED" in names


def check_audit_route_structure():
    route = AuditRoute(
        level=SignalLevel.VERIFIED,
        required_checks=[EvidenceCheck.VERIFIED],
        trigger="verify",
        failure_target=SignalLevel.UNVERIFIED,
    )
    assert route.level == SignalLevel.VERIFIED
    assert EvidenceCheck.VERIFIED in route.required_checks
    assert route.failure_target == SignalLevel.UNVERIFIED


def check_evidence_record_creation():
    record = EvidenceRecord(
        check_type=EvidenceCheck.VERIFIED,
        passed=True,
        detail="hash matches",
    )
    assert record.check_type == EvidenceCheck.VERIFIED
    assert record.passed is True
    assert record.detail == "hash matches"


def check_signal_event_creation():
    event = SignalEvent(
        pack_id="p1",
        terminal_id="t1",
        owner="alice",
        claim=SignalLevel.VERIFIED,
        evidence_source="audit.log",
        payload_hash="abc123",
    )
    assert event.pack_id == "p1"
    assert event.claim == SignalLevel.VERIFIED
    assert event.payload_hash == "abc123"


def check_create_event_helper():
    event = create_event(
        pack_id="pack-1",
        terminal_id="term-9",
        owner="bob",
        claim="UNVERIFIED",
        evidence_source="none",
        payload_hash=None,
    )
    assert event.pack_id == "pack-1"
    assert event.claim == SignalLevel.UNVERIFIED
    assert event.payload_hash is None


def check_hmac_compare():
    key = "secret"
    msg = "signal-data"
    digest = make_hmac(key, msg)
    assert hmac_compare(digest, digest) is True
    other = make_hmac("different", msg)
    assert hmac_compare(digest, other) is False
    assert hmac_compare(digest, "") is False


def check_audit_summary_item():
    item = AuditSummaryItem(
        level=SignalLevel.VERIFIED,
        evidence_status="passed",
        failure_reason=None,
    )
    assert item.level == SignalLevel.VERIFIED
    assert item.evidence_status == "passed"
    assert item.failure_reason is None

    failed = AuditSummaryItem(
        level=SignalLevel.UNVERIFIED,
        evidence_status="missing",
        failure_reason="hash missing",
    )
    assert failed.evidence_status == "missing"
    assert failed.failure_reason == "hash missing"


def check_audit_ledger_append_only():
    ledger = AuditLedger()
    event = create_event(
        pack_id="p-ledger",
        terminal_id="t-ledger",
        owner="carol",
        claim="VERIFIED",
        evidence_source="verify.log",
        payload_hash="hash-ledger",
    )
    record = EvidenceRecord(
        check_type=EvidenceCheck.VERIFIED,
        passed=True,
        detail="hash ok",
    )
    ledger.append(event, record, SignalLevel.VERIFIED)
    assert len(ledger.entries) == 1
    first = ledger.entries[0]
    assert first.event.pack_id == "p-ledger"
    assert first.record.passed is True
    assert first.resolved_level == SignalLevel.VERIFIED


def check_router_verified_passes_with_proper_evidence():
    router = SignalAuditRouter()
    event = create_event(
        pack_id="pack-verified",
        terminal_id="term-verified",
        owner="dave",
        claim="VERIFIED",
        evidence_source="verify.log",
        payload_hash="hash-verified",
    )
    provided = {
        EvidenceCheck.VERIFIED: EvidenceRecord(
            check_type=EvidenceCheck.VERIFIED,
            passed=True,
            detail="hash ok",
        ),
    }
    result = router.audit(event, provided)
    assert result.resolved_level == SignalLevel.VERIFIED
    assert all(item.evidence_status == "passed" for item in result.summary_items)
    assert result.failure_reason is None


def check_router_missing_hash_goes_unverified():
    router = SignalAuditRouter()
    event = create_event(
        pack_id="pack-missing-hash",
        terminal_id="term-missing-hash",
        owner="eve",
        claim="VERIFIED",
        evidence_source="verify.log",
        payload_hash=None,
    )
    provided = {
        EvidenceCheck.VERIFIED: EvidenceRecord(
            check_type=EvidenceCheck.VERIFIED,
            passed=True,
            detail="hash ok but not enough",
        ),
    }
    result = router.audit(event, provided)
    assert result.resolved_level == SignalLevel.UNVERIFIED
    assert result.failure_reason is not None


def check_router_unverified_stays_unverified_without_evidence():
    router = SignalAuditRouter()
    event = create_event(
        pack_id="pack-unverified",
        terminal_id="term-unverified",
        owner="frank",
        claim="UNVERIFIED",
        evidence_source="none",
        payload_hash=None,
    )
    result = router.audit(event, {})
    assert result.resolved_level == SignalLevel.UNVERIFIED
    assert result.failure_reason is not None


def check_router_self_test_requires_self_check():
    router = SignalAuditRouter()
    event = create_event(
        pack_id="pack-self",
        terminal_id="term-self",
        owner="grace",
        claim="SELF_TEST",
        evidence_source="self.log",
        payload_hash="self-hash",
    )
    result = router.audit(event, {})
    assert result.resolved_level == SignalLevel.UNVERIFIED
    assert result.failure_reason is not None

    provided = {
        EvidenceCheck.SELF_TEST: EvidenceRecord(
            check_type=EvidenceCheck.SELF_TEST,
            passed=True,
            detail="self ok",
        ),
    }
    result = router.audit(event, provided)
    assert result.resolved_level == SignalLevel.SELF_TEST


def check_router_same_owner_requires_owner_check():
    router = SignalAuditRouter()
    event = create_event(
        pack_id="pack-owner",
        terminal_id="term-owner",
        owner="heidi",
        claim="SAME_OWNER",
        evidence_source="owner.log",
        payload_hash="owner-hash",
    )
    result = router.audit(event, {})
    assert result.resolved_level == SignalLevel.UNVERIFIED

    provided = {
        EvidenceCheck.SAME_OWNER: EvidenceRecord(
            check_type=EvidenceCheck.SAME_OWNER,
            passed=True,
            detail="owner matches",
        ),
    }
    result = router.audit(event, provided)
    assert result.resolved_level == SignalLevel.SAME_OWNER


def check_router_repeat_requires_installed_check():
    router = SignalAuditRouter()
    event = create_event(
        pack_id="pack-repeat",
        terminal_id="term-repeat",
        owner="ivan",
        claim="REPEAT",
        evidence_source="install.log",
        payload_hash="repeat-hash",
    )
    result = router.audit(event, {})
    assert result.resolved_level == SignalLevel.UNVERIFIED

    provided = {
        EvidenceCheck.REPEAT: EvidenceRecord(
            check_type=EvidenceCheck.REPEAT,
            passed=True,
            detail="installed",
        ),
    }
    result = router.audit(event, provided)
    assert result.resolved_level == SignalLevel.REPEAT


def check_router_audited_requires_verified_and_more():
    router = SignalAuditRouter()
    event = create_event(
        pack_id="pack-audited",
        terminal_id="term-audited",
        owner="judy",
        claim="AUDITED",
        evidence_source="audit.log",
        payload_hash="audited-hash",
    )
    provided = {
        EvidenceCheck.VERIFIED: EvidenceRecord(
            check_type=EvidenceCheck.VERIFIED,
            passed=True,
            detail="verified",
        ),
    }
    result = router.audit(event, provided)
    assert result.resolved_level == SignalLevel.UNVERIFIED

    provided[EvidenceCheck.AUDITED] = EvidenceRecord(
        check_type=EvidenceCheck.AUDITED,
        passed=True,
        detail="audited",
    )
    result = router.audit(event, provided)
    assert result.resolved_level == SignalLevel.AUDITED


def check_router_blocks_unverified_from_scoring():
    router = SignalAuditRouter()
    events = [
        create_event(
            pack_id="valid-1",
            terminal_id="term-valid-1",
            owner="mallory",
            claim="VERIFIED",
            evidence_source="verify.log",
            payload_hash="hash-valid-1",
        ),
        create_event(
            pack_id="hashless-1",
            terminal_id="term-hashless-1",
            owner="nancy",
            claim="VERIFIED",
            evidence_source="verify.log",
            payload_hash=None,
        ),
    ]
    provided = {
        EvidenceCheck.VERIFIED: EvidenceRecord(
            check_type=EvidenceCheck.VERIFIED,
            passed=True,
            detail="hash ok",
        ),
    }
    results = [router.audit(event, provided) for event in events]
    scoreable = [
        r for r in results
        if r.resolved_level != SignalLevel.UNVERIFIED and r.event.payload_hash is not None
    ]
    assert len(scoreable) == 1
    assert scoreable[0].event.pack_id == "valid-1"


def check_ledger_records_multiple_events():
    router = SignalAuditRouter()
    ledger = AuditLedger()
    events = [
        create_event(
            pack_id="multi-1",
            terminal_id="term-multi-1",
            owner="oscar",
            claim="VERIFIED",
            evidence_source="verify.log",
            payload_hash="hash-multi-1",
        ),
        create_event(
            pack_id="multi-2",
            terminal_id="term-multi-2",
            owner="peggy",
            claim="VERIFIED",
            evidence_source="verify.log",
            payload_hash="hash-multi-2",
        ),
    ]
    provided = {
        EvidenceCheck.VERIFIED: EvidenceRecord(
            check_type=EvidenceCheck.VERIFIED,
            passed=True,
            detail="hash ok",
        ),
    }
    for event in events:
        result = router.audit(event, provided)
        ledger.append(event, provided[EvidenceCheck.VERIFIED], result.resolved_level)
    assert len(ledger.entries) == 2
    assert all(entry.resolved_level == SignalLevel.VERIFIED for entry in ledger.entries)


def check_summary_items_preserve_failure_reason():
    router = SignalAuditRouter()
    event = create_event(
        pack_id="fail-reason",
        terminal_id="term-fail",
        owner="quentin",
        claim="VERIFIED",
        evidence_source="verify.log",
        payload_hash=None,
    )
    provided = {
        EvidenceCheck.VERIFIED: EvidenceRecord(
            check_type=EvidenceCheck.VERIFIED,
            passed=True,
            detail="hash was checked but event missing hash",
        ),
    }
    result = router.audit(event, provided)
    assert any(item.failure_reason is not None for item in result.summary_items)
    assert result.failure_reason is not None


def run_checks():
    checks = [
        ("signal_level_enum", check_signal_level_enum),
        ("evidence_check_enum", check_evidence_check_enum),
        ("audit_route_structure", check_audit_route_structure),
        ("evidence_record_creation", check_evidence_record_creation),
        ("signal_event_creation", check_signal_event_creation),
        ("create_event_helper", check_create_event_helper),
        ("hmac_compare", check_hmac_compare),
        ("audit_summary_item", check_audit_summary_item),
        ("audit_ledger_append_only", check_audit_ledger_append_only),
        ("router_verified_passes_with_proper_evidence", check_router_verified_passes_with_proper_evidence),
        ("router_missing_hash_goes_unverified", check_router_missing_hash_goes_unverified),
        ("router_unverified_stays_unverified_without_evidence", check_router_unverified_stays_unverified_without_evidence),
        ("router_self_test_requires_self_check", check_router_self_test_requires_self_check),
        ("router_same_owner_requires_owner_check", check_router_same_owner_requires_owner_check),
        ("router_repeat_requires_installed_check", check_router_repeat_requires_installed_check),
        ("router_audited_requires_verified_and_more", check_router_audited_requires_verified_and_more),
        ("router_blocks_unverified_from_scoring", check_router_blocks_unverified_from_scoring),
        ("ledger_records_multiple_events", check_ledger_records_multiple_events),
        ("summary_items_preserve_failure_reason", check_summary_items_preserve_failure_reason),
    ]
    failed = False
    for name, fn in checks:
        try:
            fn()
            print(f"[CHECK] PASS {name}")
        except Exception as exc:
            failed = True
            print(f"[CHECK] FAIL {name} - {exc}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(run_checks())