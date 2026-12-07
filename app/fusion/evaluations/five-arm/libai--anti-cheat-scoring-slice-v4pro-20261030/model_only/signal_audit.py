import hashlib
import json
from typing import Any, Dict, List, Optional

# Supported evidence sources: any non-empty string that is not explicitly invalid.
# This is designed to allow normal operational sources while blocking obvious placeholders.
_INVALID_EVIDENCE_SOURCES = {
    "", "unknown", "invalid", "unverified", "none", "missing",
}


def _normalize_hash(hash_value: Optional[str]) -> Optional[str]:
    """Normalize a payload hash string by removing optional '0x' prefix and lowercasing."""
    if hash_value is None:
        return None
    if not isinstance(hash_value, str):
        return None
    h = hash_value.strip().lower()
    if h.startswith("0x"):
        h = h[2:]
    if len(h) == 0:
        return None
    return h


def _compute_payload_hash(pack_id: Any, terminal_id: Any, owner: Any, payload: Any) -> str:
    """Compute SHA-256 over pack_id\0terminal_id\0owner\0repr(payload)."""
    raw = f"{pack_id}\x00{terminal_id}\x00{owner}\x00{repr(payload)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _is_supported_evidence_source(evidence_source: Any) -> bool:
    """Check if evidence_source is a string and not in the invalid set."""
    if not isinstance(evidence_source, str):
        return False
    src = evidence_source.strip().lower()
    return src not in _INVALID_EVIDENCE_SOURCES


def _get_event_status(event: Dict[str, Any]) -> str:
    """
    Determine the verification status of an event.
    Looks for 'status' or 'verification_status' keys, or inspects 'claim' if those are absent.
    Returns 'VERIFIED' or 'UNVERIFIED' (unknown is treated as UNVERIFIED for safety).
    """
    # Direct status field
    for key in ("status", "verification_status"):
        if key in event:
            value = event[key]
            if isinstance(value, str):
                upper = value.strip().upper()
                if upper == "VERIFIED":
                    return "VERIFIED"
                if upper == "UNVERIFIED":
                    return "UNVERIFIED"
                # Could be other values; treat as UNVERIFIED for safety
                return "UNVERIFIED"
            else:
                # Non-string status? Treat as UNVERIFIED
                return "UNVERIFIED"

    # Fallback: inspect claim field
    claim = event.get("claim")
    if isinstance(claim, str):
        claim_upper = claim.strip().upper()
        if claim_upper == "VERIFIED" or claim_upper.startswith("VERIFIED"):
            return "VERIFIED"
        if claim_upper == "UNVERIFIED" or claim_upper.startswith("UNVERIFIED"):
            return "UNVERIFIED"

    # Default to UNVERIFIED
    return "UNVERIFIED"


def evaluate_events(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Evaluate a list of signal events and route them into rankable vs blocked.

    Args:
        events: list of dicts with keys:
            pack_id, terminal_id, owner, claim, evidence_source, payload_hash, payload

    Returns:
        dict with:
            rankable_count: int
            blocked_count: int
            rankable_events: list of event dicts (original references)
            audit_summary: dict with per-event audit details
    """
    # We must not modify the input; we only read.
    rankable_events: List[Dict[str, Any]] = []
    blocked_count = 0
    audit_entries = []

    for idx, event in enumerate(events):
        # Basic validation: event should be a dict; if not, treat as blocked
        if not isinstance(event, dict):
            blocked_count += 1
            audit_entries.append({
                "index": idx,
                "result": "blocked",
                "reason": "event is not a JSON object",
            })
            continue

        status = _get_event_status(event)

        # UNVERIFIED events are always blocked.
        if status != "VERIFIED":
            blocked_count += 1
            audit_entries.append({
                "index": idx,
                "pack_id": event.get("pack_id"),
                "result": "blocked",
                "reason": f"status is {status}",
            })
            continue

        # Now the event is VERIFIED. We need:
        # 1. evidence_source is supported
        # 2. payload_hash is present and matches the computed hash
        evidence_source = event.get("evidence_source")
        if not _is_supported_evidence_source(evidence_source):
            blocked_count += 1
            audit_entries.append({
                "index": idx,
                "pack_id": event.get("pack_id"),
                "result": "blocked",
                "reason": f"unsupported evidence_source: {evidence_source!r}",
            })
            continue

        payload_hash_raw = event.get("payload_hash")
        normalized_hash = _normalize_hash(payload_hash_raw)
        if normalized_hash is None:
            blocked_count += 1
            audit_entries.append({
                "index": idx,
                "pack_id": event.get("pack_id"),
                "result": "blocked",
                "reason": "missing or invalid payload_hash",
            })
            continue

        computed_hash = _compute_payload_hash(
            event.get("pack_id"),
            event.get("terminal_id"),
            event.get("owner"),
            event.get("payload"),
        )
        if computed_hash != normalized_hash:
            blocked_count += 1
            audit_entries.append({
                "index": idx,
                "pack_id": event.get("pack_id"),
                "result": "blocked",
                "reason": f"payload_hash mismatch (expected {computed_hash}, got {normalized_hash})",
            })
            continue

        # All checks passed - event is rankable
        rankable_events.append(event)
        audit_entries.append({
            "index": idx,
            "pack_id": event.get("pack_id"),
            "result": "rankable",
        })

    rankable_count = len(rankable_events)

    audit_summary = {
        "total_events": len(events),
        "rankable_count": rankable_count,
        "blocked_count": blocked_count,
        "entries": audit_entries,
    }

    return {
        "rankable_count": rankable_count,
        "blocked_count": blocked_count,
        "rankable_events": rankable_events,
        "audit_summary": audit_summary,
    }
