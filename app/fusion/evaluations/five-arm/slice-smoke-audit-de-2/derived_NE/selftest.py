import json
from copy import deepcopy
from signal_delivery_audit import audit_deliveries


def check_schema_shape():
    events = [
        {
            "delivery_id": "d1",
            "writer": "w1",
            "terminal_id": "t1",
            "owner": "o1",
            "installed": [],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": False,
        }
    ]
    result = audit_deliveries(events)
    assert "results" in result
    assert "counts" in result
    assert "publishable" in result
    for item in result["results"]:
        assert "delivery_id" in item
        assert "level" in item
        assert "rule_hit" in item
        assert "publishable" in item
    return True


def check_labels_valid():
    events = [
        {
            "delivery_id": "d1",
            "writer": "w1",
            "terminal_id": "t1",
            "owner": "o1",
            "installed": [],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": False,
        }
    ]
    result = audit_deliveries(events)
    valid_labels = {"SELF_TEST", "SAME_OWNER", "REPEAT", "UNVERIFIED", "VERIFIED", "AUDITED"}
    for item in result["results"]:
        assert item["level"] in valid_labels
    return True


def check_counts_exact():
    events = [
        {
            "delivery_id": "d1",
            "writer": "w1",
            "terminal_id": "t1",
            "owner": "o1",
            "installed": [],
            "verify_passed": True,
            "hash_matched": True,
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
            "installed": [],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": True,
        },
        {
            "delivery_id": "d4",
            "writer": "w4",
            "terminal_id": "t4",
            "owner": "o4",
            "installed": [],
            "verify_passed": False,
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
            "hash_matched": False,
            "spot_checked": False,
        },
        {
            "delivery_id": "d6",
            "writer": "w6",
            "terminal_id": "t6",
            "owner": "o6",
            "installed": [],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": False,
        },
        {
            "delivery_id": "d7",
            "writer": "w7",
            "terminal_id": "t7",
            "owner": "o7",
            "installed": [],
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
            "spot_checked": False,
        },
    ]
    result = audit_deliveries(events)
    counts = result["counts"]
    expected_counts = {
        "SELF_TEST": 1,
        "SAME_OWNER": 1,
        "REPEAT": 1,
        "UNVERIFIED": 3,
        "VERIFIED": 1,
        "AUDITED": 1,
    }
    assert counts == expected_counts, f"counts mismatch: {counts}"
    return True


def check_veto_rules_apply():
    events = [
        {
            "delivery_id": "d1",
            "writer": "w1",
            "terminal_id": "t1",
            "owner": "o1",
            "installed": [],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": False,
        },
        {
            "delivery_id": "d2",
            "writer": "w2",
            "terminal_id": "t2",
            "owner": "o1",
            "installed": [],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": False,
        },
    ]
    result = audit_deliveries(events)
    levels = [item["level"] for item in result["results"]]
    # First one should be VERIFIED (assuming no other veto), second should NOT be VERIFIED due to same owner
    assert levels[0] == "VERIFIED"
    assert levels[1] != "VERIFIED"
    return True


def check_verification_gate():
    events = [
        {
            "delivery_id": "d1",
            "writer": "w1",
            "terminal_id": "t1",
            "owner": "o1",
            "installed": [],
            "verify_passed": True,
            "hash_matched": False,
            "spot_checked": False,
        },
        {
            "delivery_id": "d2",
            "writer": "w2",
            "terminal_id": "t2",
            "owner": "o2",
            "installed": [],
            "verify_passed": False,
            "hash_matched": True,
            "spot_checked": False,
        },
        {
            "delivery_id": "d3",
            "writer": "w3",
            "terminal_id": "t3",
            "owner": "o3",
            "installed": [],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": False,
        },
    ]
    result = audit_deliveries(events)
    levels = [item["level"] for item in result["results"]]
    assert levels[0] == "UNVERIFIED"
    assert levels[1] == "UNVERIFIED"
    assert levels[2] == "VERIFIED"
    return True


def check_publishable_exact():
    events = [
        {
            "delivery_id": "d1",
            "writer": "w1",
            "terminal_id": "t1",
            "owner": "o1",
            "installed": [],
            "verify_passed": True,
            "hash_matched": True,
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
            "spot_checked": True,
        },
        {
            "delivery_id": "d3",
            "writer": "w3",
            "terminal_id": "t3",
            "owner": "o3",
            "installed": [],
            "verify_passed": True,
            "hash_matched": False,
            "spot_checked": False,
        },
        {
            "delivery_id": "d4",
            "writer": "w4",
            "terminal_id": "t4",
            "owner": "o4",
            "installed": [],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": False,
        },
    ]
    result = audit_deliveries(events)
    publishable = result["publishable"]
    assert publishable == ["d2"], f"expected ['d2'], got {publishable}"
    return True


def check_input_unchanged():
    events = [
        {
            "delivery_id": "d1",
            "writer": "w1",
            "terminal_id": "t1",
            "owner": "o1",
            "installed": ["pkg1"],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": False,
        }
    ]
    events_deepcopy = deepcopy(events)
    audit_deliveries(events)
    assert events == events_deepcopy, "Input list or elements were modified"
    return True


CHECKS = [
    ("schema shape", check_schema_shape),
    ("labels valid", check_labels_valid),
    ("counts exact", check_counts_exact),
    ("veto rules apply", check_veto_rules_apply),
    ("verification gate", check_verification_gate),
    ("publishable exact", check_publishable_exact),
    ("input unchanged", check_input_unchanged),
]


def main():
    all_passed = True
    for short_name, check_func in CHECKS:
        try:
            check_func()
            print(f"[CHECK] PASS {short_name}")
        except AssertionError as e:
            print(f"[CHECK] FAIL {short_name} - {e}")
            all_passed = False
        except Exception as e:
            print(f"[CHECK] FAIL {short_name} - unexpected: {e}")
            all_passed = False
    if not all_passed:
        exit(1)
    exit(0)


if __name__ == "__main__":
    main()
