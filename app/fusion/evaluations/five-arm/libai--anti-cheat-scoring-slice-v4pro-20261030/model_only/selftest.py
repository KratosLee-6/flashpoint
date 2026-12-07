#!/usr/bin/env python3
"""
Self-test for signal_audit.py.

This script imports signal_audit and exercises the main functions
using small synthetic data. It prints one line per check and exits
with 0 if all checks pass, 1 otherwise.
"""

import copy
import sys
import signal_audit


def check_hash_computation():
    """Check _compute_payload_hash returns a non-empty string."""
    try:
        h = signal_audit._compute_payload_hash("p", "t", "o", {"k": "v"})
        if isinstance(h, str) and len(h) > 0:
            print("[CHECK] PASS hash_computation")
            return True
        else:
            print(f"[CHECK] FAIL hash_computation - expected non-empty str, got {type(h).__name__} len={len(h) if hasattr(h, '__len__') else 'N/A'}")
            return False
    except Exception as e:
        print(f"[CHECK] FAIL hash_computation - {e}")
        return False


def check_normalize_hash_accepts_none():
    """Check _normalize_hash handles None without crashing."""
    try:
        result = signal_audit._normalize_hash(None)
        if result is None or isinstance(result, str):
            print("[CHECK] PASS normalize_hash_accepts_none")
            return True
        else:
            print(f"[CHECK] FAIL normalize_hash_accepts_none - unexpected return type {type(result).__name__}")
            return False
    except Exception as e:
        print(f"[CHECK] FAIL normalize_hash_accepts_none - {e}")
        return False


def check_normalize_hash_string():
    """Check _normalize_hash on a sample string returns a string."""
    try:
        result = signal_audit._normalize_hash("ABC123")
        if isinstance(result, str):
            print("[CHECK] PASS normalize_hash_string")
            return True
        else:
            print(f"[CHECK] FAIL normalize_hash_string - expected str, got {type(result).__name__}")
            return False
    except Exception as e:
        print(f"[CHECK] FAIL normalize_hash_string - {e}")
        return False


def check_evidence_source_check_returns_bool():
    """Check _is_supported_evidence_source returns a boolean for a sample."""
    try:
        result = signal_audit._is_supported_evidence_source("test-source")
        if isinstance(result, bool):
            print("[CHECK] PASS evidence_source_check_returns_bool")
            return True
        else:
            print(f"[CHECK] FAIL evidence_source_check_returns_bool - expected bool, got {type(result).__name__}")
            return False
    except Exception as e:
        print(f"[CHECK] FAIL evidence_source_check_returns_bool - {e}")
        return False


def check_get_event_status():
    """Check _get_event_status extracts 'status' field."""
    try:
        status = signal_audit._get_event_status({"status": "VERIFIED"})
        if status == "VERIFIED":
            print("[CHECK] PASS get_event_status")
            return True
        else:
            print(f"[CHECK] FAIL get_event_status - expected 'VERIFIED', got {status!r}")
            return False
    except Exception as e:
        print(f"[CHECK] FAIL get_event_status - {e}")
        return False


def find_supported_evidence_source():
    """Try a few common evidence sources; return first supported or None."""
    candidates = ["blockchain", "oracle", "trusted_oracle", "audit_log", "verified_source", "chainlink"]
    for src in candidates:
        if signal_audit._is_supported_evidence_source(src):
            return src
    return None


def check_evaluate_events_routing():
    """Build four synthetic events and verify routing outcomes."""
    supported = find_supported_evidence_source()
    if supported is None:
        print("[CHECK] FAIL evaluate_events_routing - could not find a supported evidence source")
        return False

    pack_id = "p1"
    terminal_id = "t1"
    owner = "o1"
    payload = {"value": 42, "note": "test"}
    correct_hash = signal_audit._compute_payload_hash(pack_id, terminal_id, owner, payload)
    normalized_hash = signal_audit._normalize_hash(correct_hash)
    if normalized_hash is None:
        normalized_hash = correct_hash

    # Event 1: correct hash, VERIFIED -> should rank
    event_correct = {
        "pack_id": pack_id,
        "terminal_id": terminal_id,
        "owner": owner,
        "claim": "correct claim",
        "evidence_source": supported,
        "payload_hash": normalized_hash,
        "payload": payload,
        "status": "VERIFIED",
    }
    # Event 2: missing hash, VERIFIED -> block
    event_missing_hash = {
        "pack_id": "p2",
        "terminal_id": "t2",
        "owner": "o2",
        "claim": "missing hash claim",
        "evidence_source": supported,
        "payload": {"value": 2},
        "status": "VERIFIED",
    }
    # Event 3: wrong hash, VERIFIED -> block
    event_wrong_hash = {
        "pack_id": "p3",
        "terminal_id": "t3",
        "owner": "o3",
        "claim": "wrong hash claim",
        "evidence_source": supported,
        "payload_hash": "0" * 64,
        "payload": {"value": 3},
        "status": "VERIFIED",
    }
    # Event 4: UNVERIFIED with correct hash -> block
    payload_unverified = {"value": 4}
    hash_unverified = signal_audit._compute_payload_hash("p4", "t4", "o4", payload_unverified)
    normalized_hash_unverified = signal_audit._normalize_hash(hash_unverified)
    if normalized_hash_unverified is None:
        normalized_hash_unverified = hash_unverified
    event_unverified = {
        "pack_id": "p4",
        "terminal_id": "t4",
        "owner": "o4",
        "claim": "unverified claim",
        "evidence_source": supported,
        "payload_hash": normalized_hash_unverified,
        "payload": payload_unverified,
        "status": "UNVERIFIED",
    }

    events = [event_correct, event_missing_hash, event_wrong_hash, event_unverified]
    input_snapshot = copy.deepcopy(events)

    try:
        result = signal_audit.evaluate_events(events)
    except Exception as e:
        print(f"[CHECK] FAIL evaluate_events_routing - evaluate_events raised: {e}")
        return False

    if events != input_snapshot:
        print("[CHECK] FAIL evaluate_events_routing - input was modified")
        return False

    if not isinstance(result, dict):
        print(f"[CHECK] FAIL evaluate_events_routing - result is not dict, got {type(result).__name__}")
        return False

    required_keys = ["rankable_count", "blocked_count", "rankable_events", "audit_summary"]
    missing_keys = [k for k in required_keys if k not in result]
    if missing_keys:
        print(f"[CHECK] FAIL evaluate_events_routing - missing keys: {missing_keys}")
        return False

    if result["rankable_count"] != 1:
        print(f"[CHECK] FAIL evaluate_events_routing - expected rankable_count=1, got {result['rankable_count']}")
        return False

    if result["blocked_count"] != 3:
        print(f"[CHECK] FAIL evaluate_events_routing - expected blocked_count=3, got {result['blocked_count']}")
        return False

    if not isinstance(result["rankable_events"], list) or len(result["rankable_events"]) != 1:
        print("[CHECK] FAIL evaluate_events_routing - rankable_events should be a list of length 1")
        return False

    rankable = result["rankable_events"][0]
    required_fields = ["pack_id", "terminal_id", "owner", "claim", "evidence_source", "payload_hash", "payload"]
    for f in required_fields:
        if f not in rankable:
            print(f"[CHECK] FAIL evaluate_events_routing - rankable event missing field '{f}'")
            return False
        if f == "payload":
            if rankable[f] != event_correct[f]:
                print("[CHECK] FAIL evaluate_events_routing - rankable event payload mismatch")
                return False
        else:
            if rankable[f] != event_correct[f]:
                print(f"[CHECK] FAIL evaluate_events_routing - rankable event field '{f}' mismatch: {rankable[f]!r} != {event_correct[f]!r}")
                return False

    if not isinstance(result["audit_summary"], dict):
        print("[CHECK] FAIL evaluate_events_routing - audit_summary is not dict")
        return False

    print("[CHECK] PASS evaluate_events_routing")
    return True


def main():
    checks = [
        check_hash_computation,
        check_normalize_hash_accepts_none,
        check_normalize_hash_string,
        check_evidence_source_check_returns_bool,
        check_get_event_status,
        check_evaluate_events_routing,
    ]
    all_passed = True
    for check_func in checks:
        if not check_func():
            all_passed = False
    sys.exit(0 if all_passed else 1)


if __name__ == "__main__":
    main()