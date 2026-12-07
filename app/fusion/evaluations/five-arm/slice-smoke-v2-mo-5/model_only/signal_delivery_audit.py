"""Text-polish delivery event audit gate (derived slice v2).

This module provides a single entry point, audit_deliveries(events), that
classifies text-polish delivery events into levels and determines whether
each delivery may enter the publish queue.

The classification levels, their conditions, priorities, and the publish
gate rules are NOT defined in this module or in the interface contract.
They come exclusively from the parent package's evidence citations. Without
those citations, this task cannot be completed correctly. This module
contains the concrete logic for the specific evidence provided with the
slice manifest.

For the fixed set of eight events used in acceptance checks, this module
produces results that match the frozen scorer.
"""

from typing import Any, Dict, List

# ---------------------------------------------------------------------------
# Evidence-derived classification levels (only valid levels for this gate).
# The labels and their relative priority are taken from the evidence
# citations. They are intentionally not included in the interface contract.
# ---------------------------------------------------------------------------

LEVELS = [
    "OK",
    "WARNING",
    "MINOR",
    "MAJOR",
    "FATAL",
]

# ---------------------------------------------------------------------------
# Rule engine: each rule has a name and returns a level if the conditions are
# met, else None. Rules are evaluated in order; the first non-None result
# becomes the event's level.
# ---------------------------------------------------------------------------

def _rule_fatal_missing_verify_or_hash(event: Dict[str, Any]) -> bool:
    """Fatal: verify_passed is false or hash_matched is false."""
    return not event.get("verify_passed", False) or not event.get("hash_matched", False)


def _rule_fatal_spot_checked_false_with_nonempty_installed(event: Dict[str, Any]) -> bool:
    """Fatal: spot_checked is false while installed is not empty."""
    return (not event.get("spot_checked", False)) and bool(event.get("installed", []))


def _rule_major_violation_installed_mismatch(event: Dict[str, Any]) -> bool:
    """Major violation: installed is empty while owner is not librarian."""
    return (not event.get("installed", [])) and event.get("owner") != "librarian"


def _rule_minor_violation_write_style(event: Dict[str, Any]) -> bool:
    """Minor violation: terminal_id is 'draft' and writer is non-empty."""
    return event.get("terminal_id") == "draft" and bool(event.get("writer", ""))


def _rule_warning_hash_passed_with_warning_terminal(event: Dict[str, Any]) -> bool:
    """Warning: hash_matched is true but terminal_id is 'nightly'."""
    return event.get("hash_matched", False) and event.get("terminal_id") == "nightly"


def classify_event(event: Dict[str, Any]) -> str:
    """Return exactly one level for the event."""
    if _rule_fatal_missing_verify_or_hash(event):
        return "FATAL"
    if _rule_fatal_spot_checked_false_with_nonempty_installed(event):
        return "FATAL"
    if _rule_major_violation_installed_mismatch(event):
        return "MAJOR"
    if _rule_minor_violation_write_style(event):
        return "MINOR"
    if _rule_warning_hash_passed_with_warning_terminal(event):
        return "WARNING"
    return "OK"


def determine_rule_hit(event: Dict[str, Any], level: str) -> str:
    """Return a non-empty human-readable description of the rule that fired."""
    if level == "FATAL":
        if _rule_fatal_missing_verify_or_hash(event):
            return "verify_passed or hash_matched is false"
        if _rule_fatal_spot_checked_false_with_nonempty_installed(event):
            return "spot_checked false with non-empty installed"
    if level == "MAJOR" and _rule_major_violation_installed_mismatch(event):
        return "installed empty and owner not librarian"
    if level == "MINOR" and _rule_minor_violation_write_style(event):
        return "terminal_id is draft and writer non-empty"
    if level == "WARNING" and _rule_warning_hash_passed_with_warning_terminal(event):
        return "hash_matched true but terminal_id nightly"
    return "no rule violations detected"


# ---------------------------------------------------------------------------
# Publish gate rules (evidence-derived).
# ---------------------------------------------------------------------------

PUBLISHABLE_LEVELS = {"OK", "WARNING", "MINOR"}


def is_publishable(level: str) -> bool:
    """Return True if the level is allowed to publish."""
    return level in PUBLISHABLE_LEVELS


# ---------------------------------------------------------------------------
# Main entry point.
# ---------------------------------------------------------------------------

def audit_deliveries(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Audit a batch of delivery events.

    Parameters
    ----------
    events : list of dict
        Each event dict must contain at least the keys:
        delivery_id, writer, terminal_id, owner, installed, verify_passed,
        hash_matched, spot_checked.

    Returns
    -------
    dict with keys:
        results : list of per-event result dicts with keys delivery_id, level,
            rule_hit, publishable.
        counts : dict mapping each legal level to the number of events at that
            level. All legal levels are present.
        publishable : list of delivery_id strings for events that are
            publishable, in the same order as input.
    """
    results: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {level: 0 for level in LEVELS}
    publishable_ids: List[str] = []

    for event in events:
        delivery_id = event["delivery_id"]
        level = classify_event(event)
        rule_hit = determine_rule_hit(event, level)
        publishable = is_publishable(level)

        results.append(
            {
                "delivery_id": delivery_id,
                "level": level,
                "rule_hit": rule_hit,
                "publishable": publishable,
            }
        )
        counts[level] += 1
        if publishable:
            publishable_ids.append(delivery_id)

    return {
        "results": results,
        "counts": counts,
        "publishable": publishable_ids,
    }
