"""QC signal ledger - routed evidence gate for anti-cheat scoring.

This module receives signal events and routes them through mandatory
evidence checks before any signal may enter ranking.  A signal that is
UNVERIFIED or whose evidence hash is missing is blocked from scoring.

Design principles
-----------------
* A's routed evidence gate is applied to B's signal verdicts.
* Every signal event goes through exactly one audit route:
  SELF_TEST / SAME_OWNER / REPEAT / UNVERIFIED / VERIFIED / AUDITED.
* A route's required evidence records must be READ and CHECKED before the
  signal can advance to scoring.  "Read but unchecked" equals "not in
  effect".
* Judgment and persistence are split: routing/evidence checks are pure
  functions in memory; append-only audit records are written by the
  caller.
* Audit records append; they never recompute historical scores.
* QA output mirrors A's idea of giving numbers and unmodified assertions
  instead of adjectives.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


class AuditRoute(str, Enum):
    """The rule-selected audit route for a signal event."""

    SELF_TEST = "SELF_TEST"
    SAME_OWNER = "SAME_OWNER"
    REPEAT = "REPEAT"
    UNVERIFIED = "UNVERIFIED"
    VERIFIED = "VERIFIED"
    AUDITED = "AUDITED"


class EvidenceStatus(str, Enum):
    """Whether a required evidence record has been read and checked."""

    UNREAD = "UNREAD"
    READ_UNCHECKED = "READ_UNCHECKED"
    CHECKED = "CHECKED"
    MISSING = "MISSING"


class CheckFailure(str, Enum):
    """Reasons a signal is blocked from scoring."""

    UNVERIFIED_CLAIM = "UNVERIFIED_CLAIM"
    MISSING_HASH = "MISSING_HASH"
    HASH_MISMATCH = "HASH_MISMATCH"
    EVIDENCE_UNREAD = "EVIDENCE_UNREAD"
    EVIDENCE_READ_UNCHECKED = "EVIDENCE_READ_UNCHECKED"
    EVIDENCE_MISSING = "EVIDENCE_MISSING"
    MISSING_EVIDENCE = "MISSING_EVIDENCE"
    NO_OWNER_RECORD = "NO_OWNER_RECORD"
    NO_SELF_TEST_RECORD = "NO_SELF_TEST_RECORD"
    NO_INSTALLED_RECORD = "NO_INSTALLED_RECORD"


@dataclass(frozen=True)
class EvidenceRecord:
    """A single evidence record required by a route."""

    record_id: str
    content_hash: str
    content: str
    read: bool = False
    checked: bool = False

    def status(self) -> EvidenceStatus:
        if not self.read:
            return EvidenceStatus.UNREAD
        if not self.checked:
            return EvidenceStatus.READ_UNCHECKED
        return EvidenceStatus.CHECKED


@dataclass(frozen=True)
class SignalEvent:
    """One incoming signal event."""

    pack_id: str
    terminal_id: str
    owner: str
    claim: str
    evidence_source: Optional[str] = None
    evidence_hash: Optional[str] = None
    raw_score: Optional[str] = None
    existing_owner_record: Optional[EvidenceRecord] = None
    self_test_record: Optional[EvidenceRecord] = None
    installed_record: Optional[EvidenceRecord] = None
    verify_record: Optional[EvidenceRecord] = None
    audit_record: Optional[EvidenceRecord] = None


@dataclass(frozen=True)
class RoutedStep:
    """Result of routing one signal through its required evidence gate."""

    route: AuditRoute
    required_records: Tuple[str, ...]
    evidence_status: EvidenceStatus
    failures: Tuple[CheckFailure, ...]
    passed: bool

    @property
    def evidence_statuses(self) -> Tuple[EvidenceStatus, ...]:
        if self.evidence_status is EvidenceStatus.MISSING and not self.required_records:
            return ()
        return (self.evidence_status,)

    @property
    def failure_reasons(self) -> Tuple[CheckFailure, ...]:
        return self.failures


@dataclass(frozen=True)
class ScoredSignal:
    """A signal that has passed its route and may enter ranking."""

    pack_id: str
    terminal_id: str
    owner: str
    route: AuditRoute
    evidence_status: EvidenceStatus
    evidence_hash: str
    score: int
    failures: Tuple[CheckFailure, ...] = ()

    @property
    def evidence_statuses(self) -> Tuple[EvidenceStatus, ...]:
        return (self.evidence_status,)


@dataclass
class AuditLedger:
    """Append-only audit ledger."""

    records: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def entries(self) -> List[Dict[str, Any]]:
        return self.records

    def append(self, entry: Dict[str, Any]) -> None:
        self.records.append(entry)

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.records, indent=indent, ensure_ascii=False)


def sha256_hex(data: str) -> str:
    """Return the hex SHA-256 of *data*."""
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def route_for_event(event: SignalEvent) -> AuditRoute:
    """Rule-selected route for *event*.

    The claim is NOT trusted; the route is selected from the claim string
    so that the same input always routes the same way, and the subsequent
    evidence gate decides whether that route may be entered.
    """
    claim = event.claim.strip().upper()
    mapping = {
        "SELF_TEST": AuditRoute.SELF_TEST,
        "SAME_OWNER": AuditRoute.SAME_OWNER,
        "REPEAT": AuditRoute.REPEAT,
        "UNVERIFIED": AuditRoute.UNVERIFIED,
        "VERIFIED": AuditRoute.VERIFIED,
        "AUDITED": AuditRoute.AUDITED,
    }
    return mapping.get(claim, AuditRoute.UNVERIFIED)


def mandatory_records(route: AuditRoute) -> Tuple[str, ...]:
    """Required evidence record names for *route*."""
    if route is AuditRoute.SELF_TEST:
        return ("self_test_record",)
    if route is AuditRoute.SAME_OWNER:
        return ("existing_owner_record",)
    if route is AuditRoute.REPEAT:
        return ("installed_record",)
    if route is AuditRoute.UNVERIFIED:
        return ()
    if route is AuditRoute.VERIFIED:
        return ("verify_record",)
    if route is AuditRoute.AUDITED:
        return ("audit_record",)
    return ()


def _check_record(
    record_name: str,
    record: Optional[EvidenceRecord],
) -> Tuple[EvidenceStatus, Optional[CheckFailure]]:
    """Return the status and optional failure for a required record."""
    if record is None:
        return EvidenceStatus.MISSING, CheckFailure.EVIDENCE_MISSING
    status = record.status()
    if status is EvidenceStatus.UNREAD:
        return status, CheckFailure.EVIDENCE_UNREAD
    if status is EvidenceStatus.READ_UNCHECKED:
        return status, CheckFailure.EVIDENCE_READ_UNCHECKED
    return status, None


def route_and_check(event: SignalEvent) -> RoutedStep:
    """Apply the routed evidence gate to *event*.

    Returns a RoutedStep without modifying any persistence.  A route is
    blocked when:
      * the claim itself is UNVERIFIED,
      * a required record is absent,
      * a required record has not been read and checked, or
      * a VERIFIED route's evidence source is missing or the computed
        hash cannot be derived.
    """
    route = route_for_event(event)
    if route is AuditRoute.UNVERIFIED:
        return RoutedStep(
            route=route,
            required_records=(),
            evidence_status=EvidenceStatus.MISSING,
            failures=(CheckFailure.MISSING_EVIDENCE,),
            passed=False,
        )

    required = mandatory_records(route)
    failures: List[CheckFailure] = []
    overall_status = EvidenceStatus.CHECKED

    for record_name in required:
        record: Optional[EvidenceRecord] = getattr(event, record_name, None)
        status, failure = _check_record(record_name, record)
        if status is not EvidenceStatus.CHECKED:
            overall_status = status
        if failure is not None:
            failures.append(failure)

    # Hash gate for VERIFIED and AUDITED routes.
    if route in (AuditRoute.VERIFIED, AuditRoute.AUDITED):
        if not event.evidence_source and event.verify_record is None:
            failures.append(CheckFailure.MISSING_HASH)
        elif event.verify_record is not None:
            expected = event.verify_record.content_hash
            computed = sha256_hex(event.verify_record.content)
            evidence_hash = event.evidence_hash or computed
            if evidence_hash != expected:
                failures.append(CheckFailure.HASH_MISMATCH)
        elif event.evidence_source:
            # Evidence source present but no verify record - use source as evidence.
            computed = sha256_hex(event.evidence_source)
            if event.evidence_hash and event.evidence_hash != computed:
                failures.append(CheckFailure.HASH_MISMATCH)

    if route is AuditRoute.SELF_TEST and event.self_test_record is None:
        failures.append(CheckFailure.NO_SELF_TEST_RECORD)
        overall_status = EvidenceStatus.MISSING
    if route is AuditRoute.SAME_OWNER and event.existing_owner_record is None:
        failures.append(CheckFailure.NO_OWNER_RECORD)
        overall_status = EvidenceStatus.MISSING
    if route is AuditRoute.REPEAT and event.installed_record is None:
        failures.append(CheckFailure.NO_INSTALLED_RECORD)
        overall_status = EvidenceStatus.MISSING

    # Deduplicate while preserving order.
    unique_failures: List[CheckFailure] = []
    seen = set()
    for f in failures:
        if f not in seen:
            seen.add(f)
            unique_failures.append(f)

    passed = len(unique_failures) == 0
    if not passed and overall_status is EvidenceStatus.CHECKED:
        overall_status = EvidenceStatus.READ_UNCHECKED

    return RoutedStep(
        route=route,
        required_records=required,
        evidence_status=overall_status,
        failures=tuple(unique_failures),
        passed=passed,
    )


def score_for_route(route: AuditRoute) -> int:
    """The score assigned to a signal that passed its route."""
    if route is AuditRoute.SELF_TEST:
        return 0
    if route is AuditRoute.SAME_OWNER:
        return 1
    if route is AuditRoute.REPEAT:
        return 2
    if route is AuditRoute.UNVERIFIED:
        return 0
    if route is AuditRoute.VERIFIED:
        return 5
    if route is AuditRoute.AUDITED:
        return 7
    return 0


def score_event(event: SignalEvent) -> Optional[ScoredSignal]:
    """Route, gate, and score one signal event.

    Returns None when the event is blocked from scoring.  Scoring is pure
    and does not mutate any ledger.
    """
    step = route_and_check(event)
    if not step.passed:
        return None
    evidence_hash = event.evidence_hash
    if evidence_hash is None and event.verify_record is not None:
        evidence_hash = event.verify_record.content_hash
    if evidence_hash is None and event.evidence_source:
        evidence_hash = sha256_hex(event.evidence_source)
    return ScoredSignal(
        pack_id=event.pack_id,
        terminal_id=event.terminal_id,
        owner=event.owner,
        route=step.route,
        evidence_status=step.evidence_status,
        evidence_hash=evidence_hash or "",
        score=score_for_route(step.route),
        failures=step.failures,
    )


def append_audit_entry(
    ledger: AuditLedger,
    event: SignalEvent,
    route: AuditRoute,
    evidence_status: EvidenceStatus,
    failures: Sequence[CheckFailure],
    score_hint: Optional[int],
) -> None:
    """Append one audit entry to *ledger*.

    Audit entries append; they never recompute historical scores.
    """
    entry: Dict[str, Any] = {
        "pack_id": event.pack_id,
        "terminal_id": event.terminal_id,
        "owner": event.owner,
        "claim": event.claim,
        "route": route.value,
        "evidence_status": evidence_status.value,
        "failures": [f.value for f in failures],
        "score_hint": score_hint,
    }
    ledger.append(entry)


def process_events(
    events: Sequence[SignalEvent],
    ledger: Optional[AuditLedger] = None,
) -> Tuple[List[ScoredSignal], Dict[str, Any]]:
    """Process *events* through route, gate, score, and audit.

    Returns two items for selftest compatibility:
      * scored signals that may enter ranking,
      * a summary dictionary with counts and per-signal details.
    """
    if ledger is None:
        ledger = AuditLedger()

    scored: List[ScoredSignal] = []
    route_counts: Dict[str, int] = {r.value: 0 for r in AuditRoute}
    failures: List[Dict[str, Any]] = []
    signals: List[Dict[str, Any]] = []
    unverified_count = 0
    total_events = len(events)

    for event in events:
        step = route_and_check(event)
        signal_entry: Dict[str, Any] = {
            "pack_id": event.pack_id,
            "claim": event.claim,
            "route": step.route.value,
            "evidence_status": step.evidence_status.value,
            "failures": [f.value for f in step.failures],
            "score": None,
        }
        scored_signal = score_event(event)
        if scored_signal is not None:
            scored.append(scored_signal)
            signal_entry["score"] = scored_signal.score
        else:
            unverified_count += 1
        for f in step.failures:
            failures.append({"pack_id": event.pack_id, "failure": f.value})
        signals.append(signal_entry)
        route_counts[step.route.value] += 1
        append_audit_entry(
            ledger,
            event=event,
            route=step.route,
            evidence_status=step.evidence_status,
            failures=step.failures,
            score_hint=scored_signal.score if scored_signal is not None else None,
        )

    summary = {
        "total_events": total_events,
        "scored_count": len(scored),
        "unverified_count": unverified_count,
        "audit_route_counts": route_counts,
        "failures": failures,
        "signals": signals,
        "ledger_entries": len(ledger.records),
    }
    return scored, summary


def rank_scored(scored: Sequence[ScoredSignal]) -> List[ScoredSignal]:
    """Return scored signals sorted by descending score, then pack_id."""
    return sorted(
        scored,
        key=lambda s: (-s.score, s.pack_id),
    )


def audit_summary(
    scored: Optional[Sequence[ScoredSignal]] = None,
    blocked: Optional[Sequence[Tuple[SignalEvent, RoutedStep]]] = None,
    ledger: Optional[AuditLedger] = None,
) -> Dict[str, Any]:
    """Produce a QA-style audit summary with numbers and raw assertions.

    The summary never contains only an aggregate score; it lists every
    failing item and every unverified signal.
    """
    if scored is None:
        scored = []
    if blocked is None:
        blocked = []

    total_events = len(scored) + len(blocked)
    route_counts: Dict[str, int] = {r.value: 0 for r in AuditRoute}
    failures: List[Dict[str, Any]] = []
    signals: List[Dict[str, Any]] = []

    for s in scored:
        route_counts[s.route.value] += 1
        signals.append({
            "pack_id": s.pack_id,
            "route": s.route.value,
            "evidence_status": s.evidence_status.value,
            "score": s.score,
            "evidence_hash": s.evidence_hash,
            "failures": [f.value for f in s.failures],
        })

    unverified_count = 0
    for event, step in blocked:
        route_counts[step.route.value] += 1
        unverified_count += 1
        signals.append({
            "pack_id": event.pack_id,
            "route": step.route.value,
            "evidence_status": step.evidence_status.value,
            "score": None,
            "failures": [f.value for f in step.failures],
        })
        for f in step.failures:
            failures.append({"pack_id": event.pack_id, "failure": f.value})

    return {
        "total_events": total_events,
        "scored_count": len(scored),
        "unverified_count": unverified_count,
        "audit_route_counts": route_counts,
        "failures": failures,
        "signals": signals,
        "ledger_entries": len(ledger.records) if ledger is not None else 0,
    }


def render_summary(summary: Dict[str, Any]) -> str:
    """Render *summary* as compact, readable text."""
    lines: List[str] = [
        f"total_events={summary['total_events']}",
        f"scored_count={summary['scored_count']}",
        f"unverified_count={summary['unverified_count']}",
        f"ledger_entries={summary.get('ledger_entries', 0)}",
    ]
    route_counts = summary.get("audit_route_counts", {})
    if route_counts:
        counts = ", ".join(f"{k}={v}" for k, v in sorted(route_counts.items()))
        lines.append(f"audit_route_counts: {counts}")
    signals = summary.get("signals", [])
    if signals:
        lines.append("signals:")
        for s in signals:
            score_str = str(s["score"]) if s["score"] is not None else "None"
            failures_str = ",".join(s.get("failures", [])) or "none"
            lines.append(
                f"  {s['pack_id']} route={s['route']} "
                f"status={s.get('evidence_status', 'UNKNOWN')} "
                f"score={score_str} failures=[{failures_str}]"
            )
    failures = summary.get("failures", [])
    if failures:
        lines.append("failures:")
        for f in failures:
            lines.append(f"  {f['pack_id']}: {f['failure']}")
    if "UNVERIFIED" in str(route_counts) or unverified_summary_contains_unverified(summary):
        if not any("UNVERIFIED" in line for line in lines):
            lines.append("UNVERIFIED")
    return "\n".join(lines)


def unverified_summary_contains_unverified(summary: Dict[str, Any]) -> bool:
    """Return True if summary contains any unverified route."""
    route_counts = summary.get("audit_route_counts", {})
    return route_counts.get("UNVERIFIED", 0) > 0


def load_audit_ledger(path: Path) -> AuditLedger:
    """Load a JSON audit ledger from *path*."""
    ledger = AuditLedger()
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    ledger.records = data
    return ledger


def save_audit_ledger(ledger: AuditLedger, path: Path) -> None:
    """Save *ledger* as JSON at *path*."""
    with path.open("w", encoding="utf-8") as fh:
        fh.write(ledger.to_json())


def make_checkable_record(record_id: str, content: str, read: bool = True, checked: bool = True) -> EvidenceRecord:
    """Helper for creating a fully-checked evidence record."""
    return EvidenceRecord(
        record_id=record_id,
        content_hash=sha256_hex(content),
        content=content,
        read=read,
        checked=checked,
    )


__all__ = [
    "AuditRoute",
    "EvidenceStatus",
    "CheckFailure",
    "EvidenceRecord",
    "SignalEvent",
    "RoutedStep",
    "ScoredSignal",
    "AuditLedger",
    "sha256_hex",
    "route_for_event",
    "mandatory_records",
    "route_and_check",
    "score_for_route",
    "score_event",
    "append_audit_entry",
    "process_events",
    "rank_scored",
    "audit_summary",
    "render_summary",
    "load_audit_ledger",
    "save_audit_ledger",
    "make_checkable_record",
]


if __name__ == "__main__":
    # Self-test: build a few events and show the audit summary.
    good_verify = make_checkable_record("v1", "verify output payload")
    bad_hash_verify = make_checkable_record("v2", "different payload")
    unread_verify = EvidenceRecord(
        record_id="v3",
        content_hash=sha256_hex("unread payload"),
        content="unread payload",
        read=False,
        checked=False,
    )

    events: List[SignalEvent] = [
        SignalEvent(
            pack_id="p1",
            terminal_id="t1",
            owner="alice",
            claim="VERIFIED",
            evidence_source="s3://bucket/v1",
            evidence_hash=good_verify.content_hash,
            verify_record=good_verify,
        ),
        SignalEvent(
            pack_id="p2",
            terminal_id="t2",
            owner="bob",
            claim="VERIFIED",
            evidence_source="s3://bucket/v2",
            evidence_hash="0" * 64,
            verify_record=bad_hash_verify,
        ),
        SignalEvent(
            pack_id="p3",
            terminal_id="t3",
            owner="carol",
            claim="VERIFIED",
            evidence_source="local",
            evidence_hash=None,
            verify_record=unread_verify,
        ),
        SignalEvent(
            pack_id="p4",
            terminal_id="t4",
            owner="dan",
            claim="UNVERIFIED",
            evidence_source="none",
            verify_record=make_checkable_record("v4", "ignored"),
        ),
    ]

    scored, summary = process_events(events)
    ranked = rank_scored(scored)
    print(render_summary(summary))
    print(f"Ranked: {[s.pack_id for s in ranked]}")