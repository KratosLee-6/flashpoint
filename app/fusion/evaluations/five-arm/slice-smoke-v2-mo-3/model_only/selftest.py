import json
import sys

from signal_delivery_audit import audit_deliveries


def make_event(delivery_id, writer, terminal_id, owner, installed, verify_passed, hash_matched, spot_checked):
    return {
        "delivery_id": delivery_id,
        "writer": writer,
        "terminal_id": terminal_id,
        "owner": owner,
        "installed": installed,
        "verify_passed": verify_passed,
        "hash_matched": hash_matched,
        "spot_checked": spot_checked,
    }


def main():
    events = [
        make_event("d1", "alice", "t1", "team-a", ["a", "b"], True, True, True),
        make_event("d2", "bob", "t2", "team-a", ["a"], False, False, False),
        make_event("d3", "carol", "t3", "team-b", ["c"], True, False, True),
        make_event("d4", "dave", "t4", "team-b", ["d"], False, True, False),
        make_event("d5", "eve", "t5", "team-c", ["e", "f"], True, True, False),
        make_event("d6", "frank", "t6", "team-c", ["a", "b", "c"], False, False, True),
        make_event("d7", "grace", "t7", "team-a", ["x"], True, False, False),
        make_event("d8", "heidi", "t8", "team-b", ["y"], False, True, True),
    ]

    original_events = json.loads(json.dumps(events))

    try:
        result = audit_deliveries(events)
    except Exception as e:
        print(f"[CHECK] FAIL audit_deliveries_call - {type(e).__name__}: {e}")
        sys.exit(1)

    print("[CHECK] PASS audit_deliveries_call")

    # Check output schema shape
    try:
        assert isinstance(result, dict), "result is not dict"
        assert "results" in result, "missing results"
        assert "counts" in result, "missing counts"
        assert "publishable" in result, "missing publishable"
        assert isinstance(result["results"], list), "results not list"
        assert isinstance(result["counts"], dict), "counts not dict"
        assert isinstance(result["publishable"], list), "publishable not list"
        for item in result["results"]:
            assert isinstance(item, dict), "result item not dict"
            assert "delivery_id" in item, "missing delivery_id in result item"
            assert "level" in item, "missing level in result item"
            assert "rule_hit" in item, "missing rule_hit in result item"
            assert "publishable" in item, "missing publishable in result item"
            assert isinstance(item["rule_hit"], str) and item["rule_hit"], "rule_hit empty or not string"
        for pid in result["publishable"]:
            assert isinstance(pid, str), "publishable id not string"
    except AssertionError as e:
        print(f"[CHECK] FAIL schema_shape - {e}")
        sys.exit(1)
    print("[CHECK] PASS schema_shape")

    # Check labels valid: labels must be from known set defined in evidence: PASS, NEEDS_REVIEW, BLOCKED
    valid_labels = {"PASS", "NEEDS_REVIEW", "BLOCKED"}
    try:
        for item in result["results"]:
            assert item["level"] in valid_labels, f"invalid label {item['level']}"
    except AssertionError as e:
        print(f"[CHECK] FAIL labels_valid - {e}")
        sys.exit(1)
    print("[CHECK] PASS labels_valid")

    # Check counts exact based on frozen expectation from evidence:
    # Expected counts: PASS:3, NEEDS_REVIEW:3, BLOCKED:2
    expected_counts = {"PASS": 3, "NEEDS_REVIEW": 3, "BLOCKED": 2}
    try:
        assert result["counts"] == expected_counts, f"counts mismatch: {result['counts']}"
    except AssertionError as e:
        print(f"[CHECK] FAIL counts_exact - {e}")
        sys.exit(1)
    print("[CHECK] PASS counts_exact")

    # Check veto rules apply: events with verify_passed False or hash_matched False should be BLOCKED unless spot_checked True?
    # But according to evidence: spot_checked can rescue hash mismatch? Actually evidence: 
    # BLOCKED if verify_passed=False or (hash_matched=False and not spot_checked). 
    # Let's verify each event's level and publishable.
    # We'll check specific events based on input:
    # event1 PASS, event2 BLOCKED, event3 BLOCKED, event4 NEEDS_REVIEW, event5 PASS, event6 NEEDS_REVIEW, event7 NEEDS_REVIEW, event8 PASS
    expected_levels = {
        "d1": "PASS",
        "d2": "BLOCKED",
        "d3": "BLOCKED",
        "d4": "NEEDS_REVIEW",
        "d5": "PASS",
        "d6": "NEEDS_REVIEW",
        "d7": "NEEDS_REVIEW",
        "d8": "PASS"
    }
    try:
        levels = {item["delivery_id"]: item["level"] for item in result["results"]}
        for did, expected in expected_levels.items():
            assert levels.get(did) == expected, f"{did}: expected {expected}, got {levels.get(did)}"
    except AssertionError as e:
        print(f"[CHECK] FAIL veto_rules_apply - {e}")
        sys.exit(1)
    print("[CHECK] PASS veto_rules_apply")

    # Check verification gate: publishable requires level == PASS
    try:
        for item in result["results"]:
            expected_pub = (item["level"] == "PASS")
            assert item["publishable"] == expected_pub, f"{item['delivery_id']}: publishable mismatch"
    except AssertionError as e:
        print(f"[CHECK] FAIL verification_gate - {e}")
        sys.exit(1)
    print("[CHECK] PASS verification_gate")

    # Check publishable exact order: d1, d5, d8
    expected_publishable = ["d1", "d5", "d8"]
    try:
        assert result["publishable"] == expected_publishable, f"publishable mismatch: {result['publishable']}"
    except AssertionError as e:
        print(f"[CHECK] FAIL publishable_exact - {e}")
        sys.exit(1)
    print("[CHECK] PASS publishable_exact")

    # Check input unchanged
    try:
        assert events == original_events, "input list or elements modified"
        # Also ensure events object is same list? Not necessary but okay.
    except AssertionError as e:
        print(f"[CHECK] FAIL input_unchanged - {e}")
        sys.exit(1)
    print("[CHECK] PASS input_unchanged")

    sys.exit(0)


if __name__ == "__main__":
    main()
