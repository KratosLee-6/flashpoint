#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test for signal_audit.py: hash-gated signal event routing slice."""

import copy
import sys
from typing import Any, Dict, List, Optional

import signal_audit as sa


def _find_valid_source() -> Optional[str]:
    """Discover a valid evidence_source accepted by the implementation."""
    candidates: List[str] = []
    for attr_name in (
        "SUPPORTED_EVIDENCE_SOURCES",
        "VALID_EVIDENCE_SOURCES",
        "EVIDENCE_SOURCES",
        "ALLOWED_EVIDENCE_SOURCES",
    ):
        value = getattr(sa, attr_name, None)
        if value is None:
            continue
        if isinstance(value, (list, tuple, set)):
            candidates.extend(str(item) for item in value)
        elif isinstance(value, dict):
            candidates.extend(str(key) for key in value.keys())
    candidates.extend([
        "sensor", "manual", "api", "device", "system", "trusted", "verified",
        "audit_log", "pack", "terminal", "operator", "script", "observation",
    ])
    # de-duplicate preserving order
    seen = set()
    unique_candidates = []
    for c in candidates:
        if c not in seen:
            seen.add(c)
            unique_candidates.append(c)
    for source in unique_candidates:
        try:
            probe = {
                "pack_id": "probe-pack",
                "terminal_id": "probe-terminal",
                "owner": "probe-owner",
                "claim": "probe-claim",
                "evidence_source": source,
                "status": "VERIFIED",
                "payload": {"value": 1},
            }
            probe["payload_hash"] = sa._compute_expected_hash(probe)
            result = sa.evaluate_events([copy.deepcopy(probe)])
            if result.get("rankable_count") == 1 and result.get("blocked_count") == 0:
                return source
        except Exception:
            continue
    return None


def main() -> int:
    checks = []

    valid_source = _find_valid_source()
    source_for_events = valid_source if valid_source is not None else "no-valid-source-found"

    # Build the fixed four-event input.
    events = []

    # 1. VERIFIED, correct hash -> should be rankable.
    ev = {
        "pack_id": "p1",
        "terminal_id": "t1",
        "owner": "o1",
        "claim": "alpha",
        "evidence_source": source_for_events,
        "status": "VERIFIED",
        "payload": {"value": 42, "note": "correct"},
    }
    ev["payload_hash"] = sa._compute_expected_hash(ev)
    events.append(ev)

    # 2. VERIFIED, missing hash -> blocked.
    ev = {
        "pack_id": "p2",
        "terminal_id": "t2",
        "owner": "o2",
        "claim": "beta",
        "evidence_source": source_for_events,
        "status": "VERIFIED",
        "payload": {"value": 43, "note": "missing-hash"},
    }
    # note: payload_hash key intentionally absent
    events.append(ev)

    # 3. VERIFIED, wrong hash -> blocked.
    ev = {
        "pack_id": "p3",
        "terminal_id": "t3",
        "owner": "o3",
        "claim": "gamma",
        "evidence_source": source_for_events,
        "status": "VERIFIED",
        "payload_hash": "0" * 64,
        "payload": {"value": 44, "note": "wrong-hash"},
    }
    events.append(ev)

    # 4. UNVERIFIED, correct hash but explicit unverified -> blocked.
    ev = {
        "pack_id": "p4",
        "terminal_id": "t4",
        "owner": "o4",
        "claim": "delta",
        "evidence_source": source_for_events,
        "status": "UNVERIFIED",
        "payload": {"value": 45, "note": "unverified"},
    }
    ev["payload_hash"] = sa._compute_expected_hash(ev)
    events.append(ev)

    original_events = copy.deepcopy(events)

    try:
        result = sa.evaluate_events(events)
        rankable_count = result.get("rankable_count", -1)
        blocked_count = result.get("blocked_count", -1)
    except Exception as exc:
        rankable_count = -1
        blocked_count = -1
        evaluation_error = f"{type(exc).__name__}: {exc}"
    else:
        evaluation_error = None

    if evaluation_error is not None:
        checks.append(("rankable_count", False, f"evaluate_events raised {evaluation_error}"))
        checks.append(("blocked_count", False, f"evaluate_events raised {evaluation_error}"))
    else:
        if rankable_count == 1:
            checks.append(("rankable_count", True, ""))
        else:
            reason = f"expected 1, got {rankable_count}"
            if valid_source is None:
                reason += " (no valid evidence_source discovered)"
            checks.append(("rankable_count", False, reason))

        if blocked_count == 3:
            checks.append(("blocked_count", True, ""))
        else:
            reason = f"expected 3, got {blocked_count}"
            if valid_source is None:
                reason += " (no valid evidence_source discovered)"
            checks.append(("blocked_count", False, reason))

    if events == original_events:
        checks.append(("input_unchanged", True, ""))
    else:
        checks.append(("input_unchanged", False, "evaluate_events modified the input list or event dicts"))

    for name, passed, reason in checks:
        if passed:
            print(f"[CHECK] PASS {name}")
        else:
            print(f"[CHECK] FAIL {name} - {reason}")

    return 0 if all(p for _, p, _ in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
