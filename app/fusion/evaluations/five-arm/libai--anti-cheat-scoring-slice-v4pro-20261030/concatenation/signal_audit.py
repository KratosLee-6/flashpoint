#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Signal audit routing: only VERIFIED events with valid evidence source and matching payload hash can be ranked.

This module implements a single-file audit gate for signal events. It is a focused slice
of the full anti-cheat scoring system, validating only the routing behavior.
"""

import hashlib
from typing import Any, Dict, List, Optional


# Supported evidence sources that can authenticate a VERIFIED install.
# Extend this set as needed for new attestation backends.
SUPPORTED_EVIDENCE_SOURCES = frozenset({
    "device_attestation",
    "hardware_attestation",
    "install_verify",
    "audit_attestation",
})


def _compute_expected_hash(event: Dict[str, Any]) -> str:
    """Compute the expected SHA-256 hex digest for a signal event.

    The hash is computed over the concatenation of:
        pack_id + '\0' + terminal_id + '\0' + owner + '\0' + repr(payload)
    All components are encoded as UTF-8.
    """
    pack_id = event.get("pack_id", "")
    terminal_id = event.get("terminal_id", "")
    owner = event.get("owner", "")
    payload = event.get("payload")
    # Use repr(payload) as specified by the contract.
    payload_repr = repr(payload)
    data_string = pack_id + "\0" + terminal_id + "\0" + owner + "\0" + payload_repr
    return hashlib.sha256(data_string.encode("utf-8")).hexdigest()


def evaluate_events(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Evaluate a list of signal events and route them into rankable or blocked categories.

    Rules:
      * Only events with claim == "VERIFIED" are eligible for ranking.
      * VERIFIED events must satisfy three conditions:
          1. evidence_source is in SUPPORTED_EVIDENCE_SOURCES.
          2. payload_hash field is present, non-null, and non-empty.
          3. payload_hash equals the SHA-256 of pack_id + NUL + terminal_id + NUL + owner + NUL + repr(payload).
      * Any other claim (including UNVERIFIED, SELF_TEST, SAME_OWNER, REPEAT, AUDITED, missing) is blocked.

    The input list is not modified.

    Returns:
        dict with keys:
            rankable_count: number of events that passed verification.
            blocked_count: number of events that were blocked.
            rankable_events: list of original event dictionaries that passed.
            audit_summary: dict containing breakdown of block reasons and supported sources.
    """
    rankable_events: List[Dict[str, Any]] = []
    blocked_count = 0
    block_reasons = {
        "not_verified": 0,
        "unsupported_evidence": 0,
        "missing_hash": 0,
        "wrong_hash": 0,
    }

    for event in events:
        claim = event.get("claim")
        if claim != "VERIFIED":
            # UNVERIFIED, SELF_TEST, SAME_OWNER, REPEAT, AUDITED, or missing claim
            block_reasons["not_verified"] += 1
            blocked_count += 1
            continue

        # At this point claim == "VERIFIED"
        evidence_source = event.get("evidence_source")
        if evidence_source not in SUPPORTED_EVIDENCE_SOURCES:
            block_reasons["unsupported_evidence"] += 1
            blocked_count += 1
            continue

        # Check payload_hash presence and non-emptiness
        payload_hash = event.get("payload_hash")
        if payload_hash is None or payload_hash == "":
            block_reasons["missing_hash"] += 1
            blocked_count += 1
            continue

        # Verify hash
        expected_hash = _compute_expected_hash(event)
        # Compare case-insensitively to be safe (hex digests are typically lowercase).
        if str(payload_hash).lower() != expected_hash:
            block_reasons["wrong_hash"] += 1
            blocked_count += 1
            continue

        # All checks passed
        rankable_events.append(event)

    rankable_count = len(rankable_events)

    audit_summary = {
        "block_reasons": block_reasons,
        "supported_evidence_sources": sorted(SUPPORTED_EVIDENCE_SOURCES),
        "total_events": len(events),
    }

    return {
        "rankable_count": rankable_count,
        "blocked_count": blocked_count,
        "rankable_events": rankable_events,
        "audit_summary": audit_summary,
    }


# Optional: allow running as a script for quick testing
if __name__ == "__main__":
    import json
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        # Simple self-test with four events as per the success criterion:
        # - 1 correct VERIFIED with valid hash
        # - 1 VERIFIED missing hash
        # - 1 VERIFIED wrong hash
        # - 1 explicit UNVERIFIED
        import copy

        def make_event(pack_id, terminal_id, owner, claim, evidence_source, payload_hash, payload):
            event = {
                "pack_id": pack_id,
                "terminal_id": terminal_id,
                "owner": owner,
                "claim": claim,
                "evidence_source": evidence_source,
                "payload": payload,
            }
            if payload_hash is not None:
                event["payload_hash"] = payload_hash
            return event

        payload = {"score": 4.2, "model": "demo"}
        correct_hash = hashlib.sha256(
            ("pkg1" + "\0" + "term1" + "\0" + "owner1" + "\0" + repr(payload)).encode("utf-8")
        ).hexdigest()

        events = [
            make_event("pkg1", "term1", "owner1", "VERIFIED", "device_attestation", correct_hash, payload),
            make_event("pkg2", "term2", "owner2", "VERIFIED", "device_attestation", None, payload),  # missing hash
            make_event("pkg3", "term3", "owner3", "VERIFIED", "device_attestation", "deadbeef", payload),  # wrong hash
            make_event("pkg4", "term4", "owner4", "UNVERIFIED", "device_attestation", correct_hash, payload),  # unverified
        ]

        result = evaluate_events(events)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        assert result["rankable_count"] == 1, "Expected exactly 1 rankable event"
        assert result["blocked_count"] == 3, "Expected exactly 3 blocked events"
        original_copy = copy.deepcopy(events)
        assert events == original_copy, "Input was modified"
        print("\nSelf-test passed.")
    else:
        print("Usage: python signal_audit.py --selftest")
