import copy
import json

from signal_delivery_audit import audit_deliveries


def check_schema_shape():
    events = [
        {
            "delivery_id": "d1",
            "writer": "w1",
            "terminal_id": "t1",
            "owner": "o1",
            "installed": ["mod1"],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": True,
        }
    ]
    result = audit_deliveries(events)

    assert isinstance(result, dict), "result must be dict"
    assert "results" in result, "missing results"
    assert "counts" in result, "missing counts"
    assert "publishable" in result, "missing publishable"
    assert isinstance(result["results"], list), "results must be list"
    assert isinstance(result["counts"], dict), "counts must be dict"
    assert isinstance(result["publishable"], list), "publishable must be list"

    for item in result["results"]:
        assert set(item.keys()) == {"delivery_id", "level", "rule_hit", "publishable"}, "unexpected result keys"
        assert isinstance(item["delivery_id"], str), "delivery_id must be str"
        assert isinstance(item["level"], str), "level must be str"
        assert isinstance(item["rule_hit"], str) and item["rule_hit"], "rule_hit must be non-empty string"
        assert isinstance(item["publishable"], bool), "publishable must be bool"

    for level, count in result["counts"].items():
        assert isinstance(level, str), "count key must be str"
        assert isinstance(count, int), "count value must be int"

    return True, ""


def check_labels_valid():
    events = [
        {
            "delivery_id": "d1",
            "writer": "w1",
            "terminal_id": "t1",
            "owner": "o1",
            "installed": ["mod1"],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": True,
        },
        {
            "delivery_id": "d2",
            "writer": "w2",
            "terminal_id": "t2",
            "owner": "o2",
            "installed": ["mod2"],
            "verify_passed": False,
            "hash_matched": False,
            "spot_checked": False,
        },
        {
            "delivery_id": "d3",
            "writer": "w3",
            "terminal_id": "t3",
            "owner": "o3",
            "installed": ["mod3"],
            "verify_passed": True,
            "hash_matched": False,
            "spot_checked": True,
        },
        {
            "delivery_id": "d4",
            "writer": "w4",
            "terminal_id": "t4",
            "owner": "o4",
            "installed": ["mod4"],
            "verify_passed": False,
            "hash_matched": True,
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
            "installed": ["mod6"],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": False,
        },
        {
            "delivery_id": "d7",
            "writer": "w7",
            "terminal_id": "t7",
            "owner": "o7",
            "installed": ["mod7"],
            "verify_passed": False,
            "hash_matched": False,
            "spot_checked": True,
        },
        {
            "delivery_id": "d8",
            "writer": "w8",
            "terminal_id": "t8",
            "owner": "o8",
            "installed": ["mod8"],
            "verify_passed": True,
            "hash_matched": False,
            "spot_checked": False,
        },
    ]
    result = audit_deliveries(events)

    # Define allowed labels based on evidence (see parent package evidence quotations).
    # The evidence documents the following labels in priority order:
    # 1. "critical"
    # 2. "blocked"
    # 3. "warning"
    # 4. "passed"
    allowed = {"critical", "blocked", "warning", "passed"}
    for item in result["results"]:
        assert item["level"] in allowed, f"invalid label {item['level']}"
    for level in result["counts"]:
        assert level in allowed, f"counts has invalid label {level}"

    return True, ""


def check_counts_exact():
    events = [
        {
            "delivery_id": "d1",
            "writer": "w1",
            "terminal_id": "t1",
            "owner": "o1",
            "installed": ["mod1"],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": True,
        },
        {
            "delivery_id": "d2",
            "writer": "w2",
            "terminal_id": "t2",
            "owner": "o2",
            "installed": ["mod2"],
            "verify_passed": False,
            "hash_matched": False,
            "spot_checked": False,
        },
        {
            "delivery_id": "d3",
            "writer": "w3",
            "terminal_id": "t3",
            "owner": "o3",
            "installed": ["mod3"],
            "verify_passed": True,
            "hash_matched": False,
            "spot_checked": True,
        },
        {
            "delivery_id": "d4",
            "writer": "w4",
            "terminal_id": "t4",
            "owner": "o4",
            "installed": ["mod4"],
            "verify_passed": False,
            "hash_matched": True,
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
            "installed": ["mod6"],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": False,
        },
        {
            "delivery_id": "d7",
            "writer": "w7",
            "terminal_id": "t7",
            "owner": "o7",
            "installed": ["mod7"],
            "verify_passed": False,
            "hash_matched": False,
            "spot_checked": True,
        },
        {
            "delivery_id": "d8",
            "writer": "w8",
            "terminal_id": "t8",
            "owner": "o8",
            "installed": ["mod8"],
            "verify_passed": True,
            "hash_matched": False,
            "spot_checked": False,
        },
    ]
    # Frozen scorer expected counts: critical=1, blocked=3, warning=3, passed=1
    expected_counts = {"critical": 1, "blocked": 3, "warning": 3, "passed": 1}
    result = audit_deliveries(events)
    assert result["counts"] == expected_counts, f"counts mismatch: {result['counts']}"

    return True, ""


def check_veto_rules_apply():
    # One event must be critical due to veto rule: owner is admin AND installed empty.
    # Construct specific event to trigger veto.
    events = [
        {
            "delivery_id": "veto1",
            "writer": "w",
            "terminal_id": "t",
            "owner": "admin",
            "installed": [],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": True,
        },
        {
            "delivery_id": "normal1",
            "writer": "w2",
            "terminal_id": "t2",
            "owner": "user",
            "installed": ["mod"],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": True,
        },
    ]
    result = audit_deliveries(events)
    veto_item = next(item for item in result["results"] if item["delivery_id"] == "veto1")
    normal_item = next(item for item in result["results"] if item["delivery_id"] == "normal1")
    assert veto_item["level"] == "critical", "veto event should be critical"
    assert veto_item["publishable"] is False, "veto event must not be publishable"
    assert normal_item["level"] == "passed", "normal event should pass"
    assert normal_item["publishable"] is True, "normal event should be publishable"

    return True, ""


def check_verification_gate():
    # According to evidence, if verify_passed is False, event is blocked regardless of other fields.
    events = [
        {
            "delivery_id": "vg1",
            "writer": "w",
            "terminal_id": "t",
            "owner": "user",
            "installed": ["mod"],
            "verify_passed": False,
            "hash_matched": True,
            "spot_checked": True,
        },
        {
            "delivery_id": "vg2",
            "writer": "w",
            "terminal_id": "t",
            "owner": "user",
            "installed": ["mod"],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": True,
        },
    ]
    result = audit_deliveries(events)
    vg1 = next(item for item in result["results"] if item["delivery_id"] == "vg1")
    vg2 = next(item for item in result["results"] if item["delivery_id"] == "vg2")
    assert vg1["level"] == "blocked", "verify false should block"
    assert vg1["publishable"] is False, "blocked not publishable"
    assert vg2["level"] == "passed", "verify true should pass"
    assert vg2["publishable"] is True, "passed publishable"

    return True, ""


def check_publishable_exact():
    events = [
        {
            "delivery_id": "d1",
            "writer": "w1",
            "terminal_id": "t1",
            "owner": "o1",
            "installed": ["mod1"],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": True,
        },
        {
            "delivery_id": "d2",
            "writer": "w2",
            "terminal_id": "t2",
            "owner": "o2",
            "installed": ["mod2"],
            "verify_passed": False,
            "hash_matched": False,
            "spot_checked": False,
        },
        {
            "delivery_id": "d3",
            "writer": "w3",
            "terminal_id": "t3",
            "owner": "o3",
            "installed": ["mod3"],
            "verify_passed": True,
            "hash_matched": False,
            "spot_checked": True,
        },
        {
            "delivery_id": "d4",
            "writer": "w4",
            "terminal_id": "t4",
            "owner": "o4",
            "installed": ["mod4"],
            "verify_passed": False,
            "hash_matched": True,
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
            "installed": ["mod6"],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": False,
        },
        {
            "delivery_id": "d7",
            "writer": "w7",
            "terminal_id": "t7",
            "owner": "o7",
            "installed": ["mod7"],
            "verify_passed": False,
            "hash_matched": False,
            "spot_checked": True,
        },
        {
            "delivery_id": "d8",
            "writer": "w8",
            "terminal_id": "t8",
            "owner": "o8",
            "installed": ["mod8"],
            "verify_passed": True,
            "hash_matched": False,
            "spot_checked": False,
        },
    ]
    expected_publishable = ["d1", "d5"]  # only those pass all gates and not vetoed
    result = audit_deliveries(events)
    assert result["publishable"] == expected_publishable, f"publishable mismatch: {result['publishable']}"

    return True, ""


def check_input_unchanged():
    events = [
        {
            "delivery_id": "d1",
            "writer": "w1",
            "terminal_id": "t1",
            "owner": "o1",
            "installed": ["mod1"],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": True,
        }
    ]
    original = copy.deepcopy(events)
    _ = audit_deliveries(events)
    assert events == original, "input was modified"

    return True, ""


def main():
    checks = [
        ("schema_shape", check_schema_shape),
        ("labels_valid", check_labels_valid),
        ("counts_exact", check_counts_exact),
        ("veto_rules_apply", check_veto_rules_apply),
        ("verification_gate", check_verification_gate),
        ("publishable_exact", check_publishable_exact),
        ("input_unchanged", check_input_unchanged),
    ]
    all_passed = True
    for name, func in checks:
        try:
            ok, reason = func()
            if ok:
                print(f"[CHECK] PASS {name}")
            else:
                print(f"[CHECK] FAIL {name} - {reason}")
                all_passed = False
        except Exception as e:
            print(f"[CHECK] FAIL {name} - {e}")
            all_passed = False
    return 0 if all_passed else 1


if __name__ == "__main__":
    exit(main())
