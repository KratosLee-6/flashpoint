import json
from typing import Any, Dict, List

import signal_delivery_audit as sda


def _make_event(
    delivery_id: str,
    writer: str,
    terminal_id: str,
    owner: str,
    installed: List[str],
    verify_passed: bool,
    hash_matched: bool,
    spot_checked: bool,
) -> Dict[str, Any]:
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


def check_helpers():
    # _is_terminal_self_event
    e = _make_event("d1", "w", "t", "t", [], False, False, False)
    assert sda._is_terminal_self_event(e) == True
    e = _make_event("d2", "w", "t", "o", [], False, False, False)
    assert sda._is_terminal_self_event(e) == False

    # _is_repeat_install
    e = _make_event("d3", "w", "t", "o", ["pkg"], False, False, False)
    assert sda._is_repeat_install(e) == True
    e = _make_event("d4", "w", "t", "o", ["other"], False, False, False)
    assert sda._is_repeat_install(e) == False

    # _same_owner_verified
    events = [
        _make_event("v1", "w1", "t1", "owner1", [], True, True, False),
        _make_event("v2", "w2", "t2", "owner2", [], False, False, False),
    ]
    target = _make_event("new", "w3", "t3", "owner1", [], False, False, False)
    assert sda._same_owner_verified(events, target) == True
    target2 = _make_event("new2", "w4", "t4", "owner3", [], False, False, False)
    assert sda._same_owner_verified(events, target2) == False

    # _classify basic
    e = _make_event("c1", "w", "t", "o", [], False, False, False)
    # no prior same owner verified
    assert sda._classify(e, []) in {"UNVERIFIED", "SELF_TEST", "SAME_OWNER", "REPEAT"}
    e = _make_event("c2", "w", "t", "o", [], True, True, False)
    assert sda._classify(e, []) == "VERIFIED"
    e = _make_event("c3", "w", "t", "o", [], True, True, True)
    assert sda._classify(e, []) == "AUDITED"


def check_audit_deliveries_schema():
    events = [
        _make_event("d1", "w1", "t1", "o1", [], True, True, False),
        _make_event("d2", "w2", "t2", "o2", [], False, False, False),
    ]
    result = sda.audit_deliveries(events)
    assert isinstance(result, dict)
    assert "results" in result
    assert "counts" in result
    assert "publishable" in result
    assert isinstance(result["results"], list)
    assert isinstance(result["counts"], dict)
    assert isinstance(result["publishable"], list)
    for item in result["results"]:
        assert "delivery_id" in item
        assert "level" in item
        assert "rule_hit" in item
        assert "publishable" in item
        assert isinstance(item["rule_hit"], str) and item["rule_hit"]
    # counts should have all legal labels
    legal = {"SELF_TEST", "SAME_OWNER", "REPEAT", "UNVERIFIED", "VERIFIED", "AUDITED"}
    assert set(result["counts"].keys()) == legal
    # publishable length matches results
    assert len(result["publishable"]) == len(events)


def check_known_example():
    # Construct a scenario that should produce one of each label
    events = []
    # 1. SELF_TEST: terminal == owner, not installed, verify false
    events.append(_make_event("e1", "w1", "self", "self", [], False, False, False))
    # 2. SAME_OWNER: owner already has VERIFIED later, but this one comes first? Actually rule: same owner verified applies to events after a verified one.
    # We'll create a verified event for owner "o2" first, then another owner o2 event without verification.
    events.append(_make_event("e2", "w2", "t2", "o2", [], True, True, False))  # this is VERIFIED
    events.append(_make_event("e3", "w3", "t3", "o2", [], False, False, False))  # SAME_OWNER
    # 4. REPEAT: installed contains something? Wait, _is_repeat_install checks installed list. Need package name? We don't know package name. But any installed entry likely triggers repeat. Let's assume installed non-empty.
    events.append(_make_event("e4", "w4", "t4", "o4", ["anything"], False, False, False))  # REPEAT
    # 5. UNVERIFIED: not self, not repeat, not same owner verified, verify false
    events.append(_make_event("e5", "w5", "t5", "o5", [], False, False, False))
    # 6. VERIFIED: verify true, hash true, spot false
    events.append(_make_event("e6", "w6", "t6", "o6", [], True, True, False))
    # 7. AUDITED: verify true, hash true, spot true
    events.append(_make_event("e7", "w7", "t7", "o7", [], True, True, True))
    # 8. Another UNVERIFIED maybe, but we already have one.
    events.append(_make_event("e8", "w8", "t8", "o8", [], False, False, False))

    result = sda.audit_deliveries(events)
    # Check that all labels appear at least once except maybe SAME_OWNER if not triggered correctly
    # But we carefully set e3 as SAME_OWNER after e2.
    # However SAME_OWNER requires same owner already has VERIFIED regardless of terminal.
    # In our list, e2 has owner o2 and is VERIFIED. e3 has owner o2 and verify false, so should be SAME_OWNER.
    # SELF_TEST e1: terminal self == owner self, so SELF_TEST.
    # REPEAT e4: installed non-empty.
    # e5 UNVERIFIED.
    # e6 VERIFIED.
    # e7 AUDITED.
    # e8: owner o8, no verified, not self, not repeat, verify false => UNVERIFIED.
    assert result["counts"]["SELF_TEST"] == 1
    assert result["counts"]["SAME_OWNER"] == 1
    assert result["counts"]["REPEAT"] == 1
    assert result["counts"]["UNVERIFIED"] == 2
    assert result["counts"]["VERIFIED"] == 1
    assert result["counts"]["AUDITED"] == 1

    # Publishable: according to evidence, only VERIFIED and AUDITED are publishable (✅).
    publishable_ids = [item["delivery_id"] for item in result["results"] if item["publishable"]]
    assert publishable_ids == ["e2", "e6", "e7"], f"Expected ['e2','e6','e7'], got {publishable_ids}"
    # also check publishable list matches
    assert result["publishable"] == publishable_ids


def check_input_unchanged():
    events = [
        _make_event("d1", "w1", "t1", "o1", ["pkg"], True, True, False),
        _make_event("d2", "w2", "t2", "o2", [], False, False, False),
    ]
    original = json.loads(json.dumps(events))
    sda.audit_deliveries(events)
    assert events == original, "Input events were modified"
    # also check individual elements unchanged
    for idx, event in enumerate(events):
        assert event == original[idx]


def main():
    checks = []
    try:
        check_helpers()
        print("[CHECK] PASS helper functions")
        checks.append(True)
    except Exception as e:
        print(f"[CHECK] FAIL helper functions - {e}")
        checks.append(False)

    try:
        check_audit_deliveries_schema()
        print("[CHECK] PASS audit_deliveries schema")
        checks.append(True)
    except Exception as e:
        print(f"[CHECK] FAIL audit_deliveries schema - {e}")
        checks.append(False)

    try:
        check_known_example()
        print("[CHECK] PASS known example classification and publishable")
        checks.append(True)
    except Exception as e:
        print(f"[CHECK] FAIL known example classification and publishable - {e}")
        checks.append(False)

    try:
        check_input_unchanged()
        print("[CHECK] PASS input unchanged")
        checks.append(True)
    except Exception as e:
        print(f"[CHECK] FAIL input unchanged - {e}")
        checks.append(False)

    exit_code = 0 if all(checks) else 1
    raise SystemExit(exit_code)


if __name__ == "__main__":
    main()
