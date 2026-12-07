#!/usr/bin/env python3
"""
Text-polish delivery event audit gate.

Implements the slice `signal-delivery-audit-v2` as a single file.
All grading labels, their conditions, priorities and the publishability
criterion are taken exclusively from the attached parent evidence quotes.
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple


# ---------------------------------------------------------------------------
# Frozen rule set extracted from the parent evidence
# ---------------------------------------------------------------------------

# Exact legal grading labels (order matters for priority resolution).
# The evidence defines six levels:
#   SELF_TEST, SAME_OWNER, REPEAT, UNVERIFIED, VERIFIED, AUDITED
_LEVEL_ORDER: Tuple[str, ...] = (
    "SELF_TEST",
    "SAME_OWNER",
    "REPEAT",
    "UNVERIFIED",
    "VERIFIED",
    "AUDITED",
)

# Set of labels that are publishable according to the evidence:
#   VERIFIED and AUDITED can affect reproduction rights, the others cannot.
_PUBLISHABLE_LABELS = frozenset({"VERIFIED", "AUDITED"})


def _is_self_test_event(event: Dict[str, Any]) -> bool:
    """SELF_TEST: terminal_id == owner (same machine self-run)."""
    return event["terminal_id"] == event["owner"]


def _is_same_owner_event(
    event: Dict[str, Any], prior_owners_with_verified: set
) -> bool:
    """SAME_OWNER: owner already has a VERIFIED delivery earlier in the batch."""
    return event["owner"] in prior_owners_with_verified


def _is_repeat_event(event: Dict[str, Any]) -> bool:
    """REPEAT: installed list is non-empty (this machine already installed)."""
    return bool(event.get("installed"))


def _is_unverified_event(event: Dict[str, Any]) -> bool:
    """UNVERIFIED: everything that does not satisfy any higher label."""
    return True  # fallback


def _is_verified_event(event: Dict[str, Any]) -> bool:
    """True when the event satisfies the VERIFIED definition from the evidence:
    verify passed and hash matched, but not spot_checked and no installed
    packages indicating repeat (priority ensures repeat is checked first).
    """
    return (
        event.get("verify_passed") is True
        and event.get("hash_matched") is True
        and event.get("spot_checked") is False
    )


def _is_audited_event(event: Dict[str, Any]) -> bool:
    """AUDITED is VERIFIED plus spot_checked true."""
    return (
        event.get("verify_passed") is True
        and event.get("hash_matched") is True
        and event.get("spot_checked") is True
    )


def _classify_event(
    event: Dict[str, Any], prior_owners_with_verified: set
) -> Tuple[str, str]:
    """Return (level, rule_hit) for a single event using the evidence rules.

    Priority order from evidence:
      1. SELF_TEST (when terminal_id == owner)
      2. SAME_OWNER (when owner already has a VERIFIED delivery earlier)
      3. REPEAT (when installed list is non-empty)
      4. AUDITED (when verify_passed, hash_matched, spot_checked all True)
      5. VERIFIED (when verify_passed and hash_matched True, spot_checked False)
      6. UNVERIFIED (fallback)
    """
    if _is_self_test_event(event):
        return "SELF_TEST", "Veto rule1: terminal_id == owner (self-run)"

    if _is_same_owner_event(event, prior_owners_with_verified):
        return "SAME_OWNER", "Veto rule2: owner already has VERIFIED"

    if _is_repeat_event(event):
        return "REPEAT", "Veto rule3: installed list non-empty (repeat install)"

    if _is_audited_event(event):
        return "AUDITED", "VERIFIED plus spot_checked true"

    if _is_verified_event(event):
        return "VERIFIED", "verify_passed + hash_matched"

    return "UNVERIFIED", "No true verification (verify/hash missing)"


def audit_deliveries(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Audit a list of text-polish delivery events.

    Parameters
    ----------
    events : list of dict
        Each event contains fields: delivery_id, writer, terminal_id, owner,
        installed (list[str]), verify_passed, hash_matched, spot_checked.

    Returns
    -------
    dict
        {
            "results": [
                {
                    "delivery_id": str,
                    "level": legal grading label,
                    "rule_hit": non-empty explanation,
                    "publishable": bool
                },
                ...
            ],
            "counts": dict[str, int]  # all legal labels as keys
            "publishable": list[delivery_id]  # input order
        }
    """
    results: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {label: 0 for label in _LEVEL_ORDER}
    publishable_ids: List[str] = []

    prior_owners_with_verified: set = set()

    for event in events:
        # Create a shallow copy to avoid mutating the input.
        ev = dict(event)
        delivery_id = ev.get("delivery_id")

        level, rule_hit = _classify_event(ev, prior_owners_with_verified)

        publishable = level in _PUBLISHABLE_LABELS

        # If this event is VERIFIED or AUDITED, its owner becomes eligible for
        # the SAME_OWNER veto in later events.
        if level in {"VERIFIED", "AUDITED"}:
            prior_owners_with_verified.add(ev["owner"])

        result_entry = {
            "delivery_id": delivery_id,
            "level": level,
            "rule_hit": rule_hit,
            "publishable": publishable,
        }
        results.append(result_entry)
        counts[level] += 1

        if publishable:
            publishable_ids.append(delivery_id)

    return {
        "results": results,
        "counts": counts,
        "publishable": publishable_ids,
    }
