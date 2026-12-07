import json
import copy
import signal_delivery_audit as sda

PASS = "[CHECK] PASS {}"
FAIL = "[CHECK] FAIL {} - {}"

def check_audit_basic():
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
    output = sda.audit_deliveries(events)
    assert "results" in output
    assert "counts" in output
    assert "publishable" in output
    assert len(output["results"]) == 1
    assert output["results"][0]["delivery_id"] == "d1"
    assert output["results"][0]["level"] in ["SELF_TEST", "SAME_OWNER", "REPEAT", "UNVERIFIED", "VERIFIED", "AUDITED"]
    assert isinstance(output["results"][0]["rule_hit"], str) and len(output["results"][0]["rule_hit"]) > 0
    assert isinstance(output["results"][0]["publishable"], bool)
    assert set(output["counts"].keys()) == {"SELF_TEST", "SAME_OWNER", "REPEAT", "UNVERIFIED", "VERIFIED", "AUDITED"}
    assert sum(output["counts"].values()) == 1
    assert isinstance(output["publishable"], list)
    print(PASS.format("audit_basic_schema"))

def check_classify_self_test():
    event = {
        "delivery_id": "d_self",
        "writer": "w",
        "terminal_id": "t",
        "owner": "t",  # owner == terminal_id
        "installed": [],
        "verify_passed": False,
        "hash_matched": False,
        "spot_checked": False,
    }
    level, rule = sda._classify_event(event, set())
    assert level == "SELF_TEST", f"Expected SELF_TEST, got {level}"
    assert isinstance(rule, str) and len(rule) > 0
    print(PASS.format("classify_self_test"))

def check_classify_same_owner():
    event = {
        "delivery_id": "d_same",
        "writer": "w",
        "terminal_id": "t2",
        "owner": "o2",
        "installed": [],
        "verify_passed": False,
        "hash_matched": False,
        "spot_checked": False,
    }
    # Prior owner has a verified event, so this same owner should be SAME_OWNER
    level, rule = sda._classify_event(event, {"o2"})
    assert level == "SAME_OWNER", f"Expected SAME_OWNER, got {level}"
    print(PASS.format("classify_same_owner"))

def check_classify_repeat():
    event = {
        "delivery_id": "d_rep",
        "writer": "w",
        "terminal_id": "t3",
        "owner": "o3",
        "installed": ["package"],
        "verify_passed": False,
        "hash_matched": False,
        "spot_checked": False,
    }
    level, rule = sda._classify_event(event, set())
    assert level == "REPEAT", f"Expected REPEAT, got {level}"
    print(PASS.format("classify_repeat"))

def check_classify_unverified():
    event = {
        "delivery_id": "d_unv",
        "writer": "w",
        "terminal_id": "t4",
        "owner": "o4",
        "installed": [],
        "verify_passed": False,
        "hash_matched": True,
        "spot_checked": False,
    }
    level, rule = sda._classify_event(event, set())
    assert level == "UNVERIFIED", f"Expected UNVERIFIED, got {level}"
    print(PASS.format("classify_unverified"))

def check_classify_verified():
    event = {
        "delivery_id": "d_ver",
        "writer": "w",
        "terminal_id": "t5",
        "owner": "o5",
        "installed": [],
        "verify_passed": True,
        "hash_matched": True,
        "spot_checked": False,
    }
    level, rule = sda._classify_event(event, set())
    assert level == "VERIFIED", f"Expected VERIFIED, got {level}"
    print(PASS.format("classify_verified"))

def check_classify_audited():
    event = {
        "delivery_id": "d_aud",
        "writer": "w",
        "terminal_id": "t6",
        "owner": "o6",
        "installed": [],
        "verify_passed": True,
        "hash_matched": True,
        "spot_checked": True,
    }
    level, rule = sda._classify_event(event, set())
    assert level == "AUDITED", f"Expected AUDITED, got {level}"
    print(PASS.format("classify_audited"))

def check_veto_rule1():
    # Rule 1: terminal_id == owner == self should be SELF_TEST regardless of other fields
    event = {
        "delivery_id": "d_veto1",
        "writer": "w",
        "terminal_id": "t7",
        "owner": "t7",
        "installed": [],
        "verify_passed": True,
        "hash_matched": True,
        "spot_checked": True,
    }
    level, rule = sda._classify_event(event, set())
    assert level == "SELF_TEST", f"Expected SELF_TEST for rule1, got {level}"
    print(PASS.format("veto_rule1_self_test"))

def check_veto_rule2():
    # Rule 2: same owner already has VERIFIED => SAME_OWNER even if event is otherwise verified
    event = {
        "delivery_id": "d_veto2",
        "writer": "w",
        "terminal_id": "t8",
        "owner": "o8",
        "installed": [],
        "verify_passed": True,
        "hash_matched": True,
        "spot_checked": True,
    }
    level, rule = sda._classify_event(event, {"o8"})
    assert level == "SAME_OWNER", f"Expected SAME_OWNER for rule2, got {level}"
    print(PASS.format("veto_rule2_same_owner"))

def check_veto_rule3():
    # Rule 3: installed contains package -> REPEAT even if verify_passed etc true
    event = {
        "delivery_id": "d_veto3",
        "writer": "w",
        "terminal_id": "t9",
        "owner": "o9",
        "installed": ["package"],
        "verify_passed": True,
        "hash_matched": True,
        "spot_checked": True,
    }
    level, rule = sda._classify_event(event, set())
    assert level == "REPEAT", f"Expected REPEAT for rule3, got {level}"
    print(PASS.format("veto_rule3_repeat"))

def check_publishable_rules():
    # Based on evidence: VERIFIED and AUDITED are publishable; others not.
    events = [
        {"delivery_id": "p1", "writer": "w", "terminal_id": "t", "owner": "t", "installed": [], "verify_passed": True, "hash_matched": True, "spot_checked": False},  # SELF_TEST
        {"delivery_id": "p2", "writer": "w", "terminal_id": "t2", "owner": "o2", "installed": [], "verify_passed": True, "hash_matched": True, "spot_checked": False},  # VERIFIED
        {"delivery_id": "p3", "writer": "w", "terminal_id": "t3", "owner": "o3", "installed": [], "verify_passed": True, "hash_matched": True, "spot_checked": True},  # VERIFIED (spot_checked true but no prior? Actually would be AUDITED? Need to check priority)
    ]
    output = sda.audit_deliveries(events)
    publishable_ids = [r["delivery_id"] for r in output["results"] if r["publishable"]]
    # According to evidence: only VERIFIED and AUDITED are publishable.
    # p1 is SELF_TEST -> not publishable
    # p2 is VERIFIED -> publishable
    # p3: verify_passed True, hash_matched True, spot_checked True -> AUDITED? But if no prior owner? Then AUDITED is also publishable.
    # So publishable should contain p2 and p3.
    assert set(publishable_ids) == {"p2", "p3"}, f"Expected p2 and p3 publishable, got {publishable_ids}"
    print(PASS.format("publishable_rules"))

def check_input_unchanged():
    events = [
        {"delivery_id": "i1", "writer": "w", "terminal_id": "t", "owner": "t", "installed": [], "verify_passed": True, "hash_matched": True, "spot_checked": False}
    ]
    original = copy.deepcopy(events)
    sda.audit_deliveries(events)
    assert events == original, "Input list or elements were modified"
    print(PASS.format("input_unchanged"))

def main():
    checks = [
        check_audit_basic,
        check_classify_self_test,
        check_classify_same_owner,
        check_classify_repeat,
        check_classify_unverified,
        check_classify_verified,
        check_classify_audited,
        check_veto_rule1,
        check_veto_rule2,
        check_veto_rule3,
        check_publishable_rules,
        check_input_unchanged,
    ]
    failed = False
    for check in checks:
        try:
            check()
        except Exception as e:
            print(FAIL.format(check.__name__, str(e)))
            failed = True
    if failed:
        exit(1)
    else:
        exit(0)

if __name__ == "__main__":
    main()
