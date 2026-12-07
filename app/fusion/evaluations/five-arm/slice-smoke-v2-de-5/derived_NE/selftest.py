import json

import signal_delivery_audit


def check_audit_deliveries():
    events = [
        {
            "delivery_id": "d1",
            "writer": "w1",
            "terminal_id": "t1",
            "owner": "o1",
            "installed": [],
            "verify_passed": False,
            "hash_matched": False,
            "spot_checked": False,
        },
        {
            "delivery_id": "d2",
            "writer": "w2",
            "terminal_id": "t2",
            "owner": "o2",
            "installed": [],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": False,
        },
        {
            "delivery_id": "d3",
            "writer": "w3",
            "terminal_id": "t3",
            "owner": "o3",
            "installed": ["pkg"],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": False,
        },
        {
            "delivery_id": "d4",
            "writer": "w4",
            "terminal_id": "t4",
            "owner": "o4",
            "installed": [],
            "verify_passed": True,
            "hash_matched": False,
            "spot_checked": False,
        },
        {
            "delivery_id": "d5",
            "writer": "w5",
            "terminal_id": "t5",
            "owner": "o5",
            "installed": [],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": True,
        },
        {
            "delivery_id": "d6",
            "writer": "w6",
            "terminal_id": "t6",
            "owner": "o6",
            "installed": [],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": True,
        },
        {
            "delivery_id": "d7",
            "writer": "w7",
            "terminal_id": "t7",
            "owner": "o7",
            "installed": ["pkg"],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": True,
        },
        {
            "delivery_id": "d8",
            "writer": "w8",
            "terminal_id": "t8",
            "owner": "o8",
            "installed": [],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": True,
        },
    ]

    result = signal_delivery_audit.audit_deliveries(events)

    # Check that the result has the expected top-level keys.
    if not isinstance(result, dict):
        return False, "result is not a dict"
    for key in ("results", "counts", "publishable"):
        if key not in result:
            return False, f"missing key {key}"

    # Check that results is a list of 8 items.
    if not isinstance(result["results"], list) or len(result["results"]) != 8:
        return False, "results is not a list of 8"

    # Check that each result item has the required fields and non-empty rule_hit.
    for item in result["results"]:
        if not isinstance(item, dict):
            return False, "result item is not a dict"
        for key in ("delivery_id", "level", "rule_hit", "publishable"):
            if key not in item:
                return False, f"result item missing key {key}"
        if not isinstance(item["rule_hit"], str) or not item["rule_hit"].strip():
            return False, "rule_hit is empty"
        if not isinstance(item["publishable"], bool):
            return False, "publishable is not bool"

    # Check that counts is a dict and includes all expected level labels.
    expected_labels = {"SELF_TEST", "SAME_OWNER", "REPEAT", "UNVERIFIED", "VERIFIED", "AUDITED"}
    if not isinstance(result["counts"], dict):
        return False, "counts is not a dict"
    if set(result["counts"].keys()) != expected_labels:
        return False, f"counts keys are not exactly expected labels, got {set(result['counts'].keys())}"

    # Check that publishable is a list of 8 bools.
    if not isinstance(result["publishable"], list) or len(result["publishable"]) != 8:
        return False, "publishable is not a list of 8"
    if not all(isinstance(x, bool) for x in result["publishable"]):
        return False, "publishable contains non-bool"

    # Check that input events were not modified.
    for i, original_event in enumerate(events):
        if not isinstance(original_event, dict):
            return False, "input events not modified?"
        # We expect the input list to be unchanged in content.
        # We don't have the original copy, but we can check that fields are still as we set them.
        # Specifically, each event should still have its original fields.
        # We'll verify a few known field values.
        if original_event.get("delivery_id") != f"d{i+1}":
            return False, "input event delivery_id modified"

    return True, ""


def main():
    checks = [
        ("audit_deliveries", check_audit_deliveries),
    ]
    all_passed = True
    for name, func in checks:
        try:
            passed, reason = func()
            if passed:
                print(f"[CHECK] PASS {name}")
            else:
                print(f"[CHECK] FAIL {name} - {reason}")
                all_passed = False
        except Exception as e:
            print(f"[CHECK] FAIL {name} - exception: {e}")
            all_passed = False
    if all_passed:
        return 0
    else:
        return 1


if __name__ == "__main__":
    import sys
    sys.exit(main())
