import hashlib
from typing import Any, Dict, List


def evaluate_events(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Evaluate a list of signal events and route only valid VERIFIED events to ranking.

    Only VERIFIED events whose evidence_source is non-empty and whose payload_hash
    matches the SHA-256 of pack_id\0terminal_id\0owner\0repr(payload) are considered
    rankable. All other events are blocked.

    The input list is not modified.
    """
    rankable_events = []
    blocked_count = 0
    audit_summary = []

    for event in events:
        claim = event.get("claim")
        pack_id = event.get("pack_id")
        terminal_id = event.get("terminal_id")
        owner = event.get("owner")
        evidence_source = event.get("evidence_source")
        payload_hash = event.get("payload_hash")
        payload = event.get("payload")

        # Determine event status based on claim
        if claim != "VERIFIED":
            blocked_count += 1
            audit_summary.append({
                "pack_id": pack_id,
                "terminal_id": terminal_id,
                "reason": "unverified" if claim == "UNVERIFIED" else "not_verified"
            })
            continue

        # For VERIFIED events, check evidence_source validity.
        # Here we accept any non-empty string as a supported evidence source.
        # A production version would replace this with a configurable whitelist.
        if not isinstance(evidence_source, str) or not evidence_source.strip():
            blocked_count += 1
            audit_summary.append({
                "pack_id": pack_id,
                "terminal_id": terminal_id,
                "reason": "invalid_evidence_source"
            })
            continue

        # Check payload_hash presence
        if not isinstance(payload_hash, str) or not payload_hash.strip():
            blocked_count += 1
            audit_summary.append({
                "pack_id": pack_id,
                "terminal_id": terminal_id,
                "reason": "missing_hash"
            })
            continue

        # Compute expected hash using empty character \0 as separator
        message = "\0".join([
            str(pack_id),
            str(terminal_id),
            str(owner),
            repr(payload)
        ])
        expected_hash = hashlib.sha256(message.encode('utf-8')).hexdigest()

        # Compare (case-insensitive, trimming accidental whitespace)
        if expected_hash.lower() != payload_hash.strip().lower():
            blocked_count += 1
            audit_summary.append({
                "pack_id": pack_id,
                "terminal_id": terminal_id,
                "reason": "hash_mismatch"
            })
            continue

        # All checks passed: event is rankable
        rankable_events.append(event)

    rankable_count = len(rankable_events)
    return {
        "rankable_count": rankable_count,
        "blocked_count": blocked_count,
        "rankable_events": rankable_events,
        "audit_summary": audit_summary
    }
