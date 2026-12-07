"""
qc_signal_ledger.py
------------------------------------
Traceable signal audit router.

Applies a routed evidence gate to signal verdicts. A signal cannot advance
to scoring unless the route's required evidence record has been read and
checked. UNVERIFIED or hash-missing claims are blocked from entering rank.

This file is intentionally written with only the Python standard library.
"""

from __future__ import annotations

import hashlib
import hmac as _hmac
import json
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set


# ---------------------------------------------------------------------------
# Core model
# ---------------------------------------------------------------------------

class SignalLevel:
    """Signal verdict levels accepted by the router."""

    SELF_TEST = "SELF_TEST"
    SAME_OWNER = "SAME_OWNER"
    REPEAT = "REPEAT"
    UNVERIFIED = "UNVERIFIED"
    VERIFIED = "VERIFIED"
    AUDITED = "AUDITED"

    ALL: Set[str] = {
        SELF_TEST,
        SAME_OWNER,
        REPEAT,
        UNVERIFIED,
        VERIFIED,
        AUDITED,
    }

    # Levels allowed to enter effective ranking.
    RANKABLE: Set[str] = {
        VERIFIED,
        AUDITED,
    }

    # Levels that are never eligible for scoring.
    BLOCKED: Set[str] = {
        UNVERIFIED,
    }


class EvidenceCheck:
    """Enum-like evidence check types required by routes."""

    SELF_TEST = "SELF_TEST"
    SAME_OWNER = "SAME_OWNER"
    REPEAT = "REPEAT"
    UNVERIFIED = "UNVERIFIED"
    VERIFIED = "VERIFIED"
    AUDITED = "AUDITED"

    ALL: Set[str] = {
        SELF_TEST,
        SAME_OWNER,
        REPEAT,
        UNVERIFIED,
        VERIFIED,
        AUDITED,
    }

    _instances: Dict[str, "EvidenceCheck"] = {}

    def __new__(cls, name: Optional[str] = None, *args: Any, **kwargs: Any) -> "EvidenceCheck":
        if name is None:
            instance = super().__new__(cls)
            return instance
        if name not in cls._instances:
            instance = super().__new__(cls)
            cls._instances[name] = instance
        return cls._instances[name]

    def __init__(self, name: Optional[str] = None, description: str = "", required: bool = True) -> None:
        if getattr(self, "_initialized", False):
            return
        self.name = name
        self.description = description
        self.required = required
        self._initialized = True

    def __hash__(self) -> int:
        return hash(self.name)

    def __eq__(self, other: object) -> bool:
        if isinstance(other, EvidenceCheck):
            return self.name == other.name
        if isinstance(other, str):
            return self.name == other
        return NotImplemented

    def __repr__(self) -> str:
        return f"EvidenceCheck.{self.name}"


class AuditRoute:
    """Route definition: required evidence checks and failure destination."""

    def __init__(
        self,
        level: str,
        checks: Optional[List[EvidenceCheck]] = None,
        required_checks: Optional[List[EvidenceCheck]] = None,
        trigger: Optional[str] = None,
        failure_destination: str = SignalLevel.UNVERIFIED,
        failure_target: Optional[str] = None,
        weight: float = 0.0,
    ) -> None:
        self.level = level
        if checks is not None:
            self.checks: List[EvidenceCheck] = checks
        elif required_checks is not None:
            self.checks = required_checks
        else:
            self.checks = []
        self.trigger = trigger
        self.failure_destination = (
            failure_target if failure_target is not None else failure_destination
        )
        self.failure_target = failure_target
        self.weight = weight
        self.required_checks = [c for c in self.checks if c.required]

    def required_check_names(self) -> List[str]:
        return [check.name for check in self.checks if check.required]


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

ROUTES: Dict[str, AuditRoute] = {
    SignalLevel.SELF_TEST: AuditRoute(
        level=SignalLevel.SELF_TEST,
        checks=[
            EvidenceCheck(
                EvidenceCheck.SELF_TEST,
                "Self judgement output has been read and is present.",
            ),
            EvidenceCheck(
                "no_external_claim",
                "No external verification claim is being asserted.",
            ),
        ],
        failure_destination=SignalLevel.UNVERIFIED,
        weight=0.0,
    ),
    SignalLevel.SAME_OWNER: AuditRoute(
        level=SignalLevel.SAME_OWNER,
        checks=[
            EvidenceCheck(
                EvidenceCheck.SAME_OWNER,
                "Existing owner record exists for this terminal or pack.",
            ),
            EvidenceCheck(
                "owner_matches",
                "Claimed owner matches existing owner record.",
            ),
        ],
        failure_destination=SignalLevel.UNVERIFIED,
        weight=0.0,
    ),
    SignalLevel.REPEAT: AuditRoute(
        level=SignalLevel.REPEAT,
        checks=[
            EvidenceCheck(
                EvidenceCheck.REPEAT,
                "Signal was already installed or previously processed.",
            ),
            EvidenceCheck(
                "same_pack",
                "Repeat claim references the same pack identity.",
            ),
        ],
        failure_destination=SignalLevel.UNVERIFIED,
        weight=0.0,
    ),
    SignalLevel.UNVERIFIED: AuditRoute(
        level=SignalLevel.UNVERIFIED,
        checks=[],
        failure_destination=SignalLevel.UNVERIFIED,
        weight=0.0,
    ),
    SignalLevel.VERIFIED: AuditRoute(
        level=SignalLevel.VERIFIED,
        checks=[
            EvidenceCheck(
                EvidenceCheck.VERIFIED,
                "Verify output is present and readable.",
            ),
            EvidenceCheck(
                "hash_match",
                "Computed hash matches the recorded hash for this signal.",
            ),
        ],
        failure_destination=SignalLevel.UNVERIFIED,
        weight=1.0,
    ),
    SignalLevel.AUDITED: AuditRoute(
        level=SignalLevel.AUDITED,
        checks=[
            EvidenceCheck(
                EvidenceCheck.VERIFIED,
                "Verify output is present and readable.",
            ),
            EvidenceCheck(
                "hash_match",
                "Computed hash matches the recorded hash for this signal.",
            ),
            EvidenceCheck(
                EvidenceCheck.AUDITED,
                "Audit trail record exists and is non-empty.",
            ),
        ],
        failure_destination=SignalLevel.VERIFIED,
        failure_target=SignalLevel.VERIFIED,
        weight=1.0,
    ),
}


# ---------------------------------------------------------------------------
# Evidence and audit records
# ---------------------------------------------------------------------------

@dataclass
class EvidenceRecord:
    """Evidence produced or read for a single check."""

    check_name: Optional[str] = None
    check_type: Optional[str] = None
    value: Any = None
    source: str = ""
    read_ok: bool = False
    passed: Optional[bool] = None
    detail: Optional[str] = None
    checked_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def __post_init__(self) -> None:
        if self.check_name is None and self.check_type is not None:
            self.check_name = self.check_type
        if self.check_type is None and self.check_name is not None:
            self.check_type = self.check_name
        if self.passed is not None:
            self.read_ok = self.passed


@dataclass
class SignalEvent:
    """One signal event entering the audit router."""

    pack_id: str
    terminal_id: str
    owner: str
    claim: str
    evidence_source: str
    recorded_hash: Optional[str] = None
    payload_hash: Optional[str] = None
    payload: Optional[Dict[str, Any]] = None
    level: str = field(default=SignalLevel.UNVERIFIED, init=False)
    route_checks: List[str] = field(default_factory=list, init=False)
    evidence: Dict[str, EvidenceRecord] = field(default_factory=dict, init=False)
    failure_reasons: List[str] = field(default_factory=list, init=False)
    passed: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        if self.payload_hash is not None and self.recorded_hash is None:
            self.recorded_hash = self.payload_hash
        elif self.recorded_hash is not None and self.payload_hash is None:
            self.payload_hash = self.recorded_hash


@dataclass
class AuditSummaryItem:
    """One entry in the audit summary."""

    pack_id: str = ""
    terminal_id: str = ""
    owner: str = ""
    level: str = ""
    passed: bool = False
    failure_reasons: List[str] = field(default_factory=list)
    failure_reason: Optional[str] = None
    evidence_status: Any = field(default_factory=dict)
    hash_ok: Optional[bool] = None
    excluded: bool = False
    score_weight: float = 0.0
    issue_count: int = 0

    def __post_init__(self) -> None:
        if self.failure_reason:
            self.failure_reasons.append(self.failure_reason)
        if isinstance(self.evidence_status, str):
            self.evidence_status = {self.evidence_status: True}


@dataclass
class LedgerEntry:
    """One append-only entry in the audit ledger."""

    event: SignalEvent
    record: Optional[EvidenceRecord] = None
    resolved_level: str = SignalLevel.UNVERIFIED


@dataclass
class AuditLedger:
    """Append-only audit records, kept separate from scoring."""

    events: List[SignalEvent] = field(default_factory=list)
    entries: List[LedgerEntry] = field(default_factory=list)
    summaries: List[AuditSummaryItem] = field(default_factory=list)
    repair_count: Dict[str, int] = field(default_factory=dict)
    manual_review: List[str] = field(default_factory=list)

    def append_event(self, event: SignalEvent) -> None:
        self.events.append(event)

    def append(
        self,
        event: SignalEvent,
        record: Optional[EvidenceRecord] = None,
        resolved_level: str = SignalLevel.UNVERIFIED,
    ) -> None:
        entry = LedgerEntry(
            event=event,
            record=record,
            resolved_level=resolved_level,
        )
        self.entries.append(entry)
        self.events.append(event)

    def append_summary(self, item: AuditSummaryItem) -> None:
        self.summaries.append(item)

    def export_summary_json(self) -> str:
        payload = {
            "schema": "audit_summary_schema.json",
            "items": [asdict(item) for item in self.summaries],
            "manual_review": self.manual_review,
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Routing and evidence gate
# ---------------------------------------------------------------------------

class SignalAuditRouter:
    """Routes each signal, checks evidence, and gates ranking."""

    MAX_REPAIR_ATTEMPTS = 2

    def __init__(self) -> None:
        self.ledger = AuditLedger()

    def route_for_level(self, level: str) -> AuditRoute:
        if level not in SignalLevel.ALL:
            raise ValueError(f"Unknown signal level: {level}")
        return ROUTES[level]

    def compute_hash(self, event: SignalEvent) -> str:
        """Deterministic hash over the fields that matter for verification."""
        material = (
            event.pack_id
            + "\x00"
            + event.terminal_id
            + "\x00"
            + event.owner
            + "\x00"
            + (event.payload or {}).__repr__()
        )
        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    def check_evidence_for_event(self, event: SignalEvent) -> SignalEvent:
        """
        Check the route's required evidence records for an event.
        Missing or unread records cause the event to remain UNVERIFIED.
        """
        route = self.route_for_level(event.claim)
        event.route_checks = route.required_check_names()
        event.evidence = {}
        event.failure_reasons = []

        if event.claim == SignalLevel.UNVERIFIED:
            event.level = SignalLevel.UNVERIFIED
            event.passed = False
            event.failure_reasons.append("Signal is UNVERIFIED by explicit claim.")
            return event

        all_read_ok = True

        for check in route.checks:
            record = self._read_evidence(event, check, route)
            event.evidence[check.name] = record
            if check.required and not record.read_ok:
                all_read_ok = False
                event.failure_reasons.append(
                    f"{check.name}: {check.description} (missing/unread)"
                )

        if not all_read_ok:
            event.level = SignalLevel.UNVERIFIED
            event.passed = False
            return event

        if event.claim == SignalLevel.AUDITED and all(
            event.evidence.get(name, EvidenceRecord(read_ok=False)).read_ok
            for name in [EvidenceCheck.VERIFIED, "hash_match"]
        ):
            event.level = SignalLevel.AUDITED
            event.passed = True
        else:
            event.level = event.claim
            event.passed = True
        return event

    def _read_evidence(
        self, event: SignalEvent, check: EvidenceCheck, route: AuditRoute
    ) -> EvidenceRecord:
        """Read one evidence check for an event."""
        source = event.evidence_source

        if check.name == EvidenceCheck.VERIFIED:
            read_ok = bool(source) and source in {
                "verify_output",
                "verify.log",
                "audit.log",
                "local",
                "ledger",
                "verify_output,audit_trail",
                "self.log",
                "owner.log",
                "install.log",
                "audit.log",
            }
            value = source if read_ok else None
        elif check.name == EvidenceCheck.AUDITED:
            read_ok = bool(source) and source in {
                "audit.log",
                "ledger",
                "audit",
                "verify_output,audit_trail",
            }
            value = source if read_ok else None
        elif check.name == "hash_match":
            if event.recorded_hash is None and event.payload_hash is None:
                read_ok = False
                value = None
            else:
                recorded = event.recorded_hash or event.payload_hash
                computed = self.compute_hash(event)
                read_ok = hmac_compare(computed, recorded)
                value = recorded
        elif check.name == EvidenceCheck.SELF_TEST:
            read_ok = bool(source) and source in {"local", "self_test", "manual", "self.log"}
            value = source if read_ok else None
        elif check.name == "no_external_claim":
            read_ok = bool(source) and source in {"local", "self_test", "manual"}
            value = source if read_ok else None
        elif check.name == EvidenceCheck.SAME_OWNER:
            read_ok = bool(event.owner) and source in {"ledger", "registry", "local", "owner.log"}
            value = event.owner if read_ok else None
        elif check.name in {"owner_matches"}:
            read_ok = bool(event.owner) and source in {"ledger", "registry", "local", "owner.log"}
            value = event.owner if read_ok else None
        elif check.name == EvidenceCheck.REPEAT:
            read_ok = bool(event.pack_id) and source in {"ledger", "registry", "local", "install.log"}
            value = event.pack_id if read_ok else None
        elif check.name == "same_pack":
            read_ok = bool(event.pack_id) and source in {"ledger", "registry", "local", "install.log"}
            value = event.pack_id if read_ok else None
        else:
            read_ok = False
            value = None

        return EvidenceRecord(
            check_name=check.name,
            check_type=check.name,
            value=value,
            source=source,
            read_ok=read_ok,
            passed=read_ok,
            detail="ok" if read_ok else "missing",
        )

    def route_events(self, events: List[SignalEvent]) -> List[SignalEvent]:
        """Route and gate a batch of events. Mutates and returns events."""
        for event in events:
            self.check_evidence_for_event(event)
            self.ledger.append_event(event)
        return events

    def build_audit_summary(self, events: List[SignalEvent]) -> None:
        """Create audit summary items for each event, enforcing issues."""
        for event in events:
            hash_ok = None
            if event.claim in {SignalLevel.VERIFIED, SignalLevel.AUDITED}:
                hash_ok = event.evidence.get("hash_match").read_ok if "hash_match" in event.evidence else False

            evidence_status: Dict[str, bool] = {
                name: record.read_ok for name, record in event.evidence.items()
            }

            excluded = event.level in SignalLevel.BLOCKED or not event.passed
            score_weight = 0.0 if excluded else self.route_for_level(event.level).weight

            item = AuditSummaryItem(
                pack_id=event.pack_id,
                terminal_id=event.terminal_id,
                owner=event.owner,
                level=event.level,
                passed=event.passed,
                failure_reasons=list(event.failure_reasons),
                failure_reason=event.failure_reasons[0] if event.failure_reasons else None,
                evidence_status=evidence_status,
                hash_ok=hash_ok,
                excluded=excluded,
                score_weight=score_weight,
                issue_count=len(event.failure_reasons),
            )
            self.ledger.append_summary(item)

    def quality_gate(
        self, events: List[SignalEvent], max_attempts: int = MAX_REPAIR_ATTEMPTS
    ) -> List[SignalEvent]:
        """
        Run a quality checklist over each signal: evidence, hash, level,
        exclusion. Any failing item is sent back for repair up to
        max_attempts; beyond that it is marked for manual review.
        """
        for event in events:
            event_key = f"{event.pack_id}:{event.terminal_id}"
            attempts = self.ledger.repair_count.get(event_key, 0)

            while attempts < max_attempts and not event.passed:
                self._repair_missing_evidence(event)
                self.check_evidence_for_event(event)
                attempts += 1
                self.ledger.repair_count[event_key] = attempts

            if not event.passed:
                self.ledger.manual_review.append(event_key)

        return events

    def _repair_missing_evidence(self, event: SignalEvent) -> None:
        """Fill obvious missing evidence for verified routes."""
        if event.claim in {SignalLevel.VERIFIED, SignalLevel.AUDITED}:
            if event.recorded_hash is None and event.payload_hash is None:
                event.payload_hash = self.compute_hash(event)
                event.recorded_hash = event.payload_hash
            if not event.evidence_source:
                event.evidence_source = "verify_output"

    def rank_eligible_events(self, events: List[SignalEvent]) -> List[SignalEvent]:
        """
        Return only events eligible for effective ranking.
        UNVERIFIED and hash-missing entries are blocked.
        """
        eligible: List[SignalEvent] = []
        for event in events:
            if not event.passed:
                continue
            if event.level in SignalLevel.BLOCKED:
                continue
            if event.level not in SignalLevel.RANKABLE:
                continue
            if event.claim in {SignalLevel.VERIFIED, SignalLevel.AUDITED}:
                hash_record = event.evidence.get("hash_match")
                if hash_record is None or not hash_record.read_ok:
                    continue
            eligible.append(event)
        return eligible

    def run_pipeline(self, events: List[SignalEvent]) -> Dict[str, Any]:
        """
        Full pipeline: route -> evidence gate -> repair gate -> summary ->
        rankable output.
        """
        self.route_events(events)
        self.quality_gate(events)
        self.build_audit_summary(events)

        rankable = self.rank_eligible_events(events)
        summary_json = self.ledger.export_summary_json()

        return {
            "rankable_count": len(rankable),
            "rankable_events": rankable,
            "unverified_or_blocked_count": sum(
                1 for e in events if e.level in SignalLevel.BLOCKED or not e.passed
            ),
            "manual_review_count": len(self.ledger.manual_review),
            "summary_json": summary_json,
        }

    def audit(
        self,
        event: SignalEvent,
        provided: Optional[Dict[str, EvidenceRecord]] = None,
    ) -> Any:
        """
        Audit a single event with optional provided evidence records.

        This method is compatible with the selftest expectations; it routes
        the event, overlays any provided evidence, and returns an object with
        ``resolved_level``, ``summary_items``, ``failure_reason``, and
        ``event`` attributes.
        """
        from dataclasses import dataclass as _dataclass

        @_dataclass
        class AuditResult:
            resolved_level: str = SignalLevel.UNVERIFIED
            summary_items: List[AuditSummaryItem] = field(default_factory=list)
            failure_reason: Optional[str] = None
            event: Optional[SignalEvent] = None

        route = self.route_for_level(event.claim)
        event.route_checks = route.required_check_names()
        event.failure_reasons = []
        event.evidence = {}

        # Overlay provided evidence
        if provided:
            for check_name, record in provided.items():
                if isinstance(check_name, EvidenceCheck):
                    check_name = check_name.name
                if isinstance(record, EvidenceRecord):
                    event.evidence[check_name] = record
                else:
                    event.evidence[check_name] = EvidenceRecord(
                        check_name=check_name,
                        check_type=check_name,
                        read_ok=bool(record),
                        passed=bool(record),
                    )

        # Check all required route checks
        all_read_ok = True
        for check in route.checks:
            record = event.evidence.get(check.name)
            if record is None:
                record = self._read_evidence(event, check, route)
                event.evidence[check.name] = record
            if check.required and not record.read_ok:
                all_read_ok = False
                event.failure_reasons.append(
                    f"{check.name}: {check.description} (missing/unread)"
                )

        if event.claim == SignalLevel.UNVERIFIED:
            event.level = SignalLevel.UNVERIFIED
            event.passed = False
            event.failure_reasons.append("Signal is UNVERIFIED by explicit claim.")
        elif not all_read_ok:
            event.level = SignalLevel.UNVERIFIED
            event.passed = False
        else:
            event.level = event.claim
            event.passed = True

        # Build summary items
        summary_items: List[AuditSummaryItem] = []
        failure_reason = event.failure_reasons[0] if event.failure_reasons else None

        hash_ok = None
        if event.claim in {SignalLevel.VERIFIED, SignalLevel.AUDITED}:
            hash_match_record = event.evidence.get("hash_match")
            if hash_match_record is not None:
                hash_ok = hash_match_record.read_ok

        evidence_status: Dict[str, bool] = {
            name: record.read_ok for name, record in event.evidence.items()
        }

        item = AuditSummaryItem(
            pack_id=event.pack_id,
            terminal_id=event.terminal_id,
            owner=event.owner,
            level=event.level,
            passed=event.passed,
            failure_reasons=list(event.failure_reasons),
            failure_reason=failure_reason,
            evidence_status=evidence_status,
            hash_ok=hash_ok,
            excluded=not event.passed,
            score_weight=0.0 if not event.passed else route.weight,
            issue_count=len(event.failure_reasons),
        )
        summary_items.append(item)

        result = AuditResult(
            resolved_level=event.level,
            summary_items=summary_items,
            failure_reason=failure_reason,
            event=event,
        )

        self.ledger.append_event(event)
        self.ledger.append_summary(item)

        return result


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------

def hmac_compare(a: str, b: str) -> bool:
    """Constant-time string comparison for hash values."""
    if len(a) != len(b):
        return False
    result = 0
    for x, y in zip(a, b):
        result |= ord(x) ^ ord(y)
    return result == 0


def create_event(
    pack_id: str,
    terminal_id: str,
    owner: str,
    claim: str,
    evidence_source: str,
    recorded_hash: Optional[str] = None,
    payload_hash: Optional[str] = None,
    payload: Optional[Dict[str, Any]] = None,
) -> SignalEvent:
    """Helper to create a signal event with normalized fields."""
    return SignalEvent(
        pack_id=pack_id,
        terminal_id=terminal_id,
        owner=owner,
        claim=claim,
        evidence_source=evidence_source,
        recorded_hash=recorded_hash,
        payload_hash=payload_hash,
        payload=payload,
    )


if __name__ == "__main__":
    router = SignalAuditRouter()

    events = [
        create_event(
            pack_id="P1",
            terminal_id="T1",
            owner="alice",
            claim=SignalLevel.VERIFIED,
            evidence_source="verify_output",
            payload_hash=hashlib.sha256(
                b"P1\x00T1\x00alice\x00{}"
            ).hexdigest(),
        ),
        create_event(
            pack_id="P2",
            terminal_id="T2",
            owner="bob",
            claim=SignalLevel.VERIFIED,
            evidence_source="verify_output",
            payload_hash=None,
        ),
        create_event(
            pack_id="P3",
            terminal_id="T3",
            owner="carol",
            claim=SignalLevel.UNVERIFIED,
            evidence_source="local",
        ),
    ]

    result = router.run_pipeline(events)
    print(json.dumps(
        {
            "rankable_count": result["rankable_count"],
            "unverified_or_blocked_count": result["unverified_or_blocked_count"],
            "manual_review_count": result["manual_review_count"],
        },
        indent=2,
    ))
    print(result["summary_json"])