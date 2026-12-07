import json
import sys
import signal_delivery_audit

# We know the expected eight events and expected outcome from the slice spec.
# We'll reconstruct the eight events here synthetically.

def make_events():
    return [
        {
            "delivery_id": "d1",
            "writer": "w1",
            "terminal_id": "t1",
            "owner": "o1",
            "installed": ["a", "b"],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": False
        },
        {
            "delivery_id": "d2",
            "writer": "w2",
            "terminal_id": "t2",
            "owner": "o2",
            "installed": ["x", "y"],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": True
        },
        {
            "delivery_id": "d3",
            "writer": "w3",
            "terminal_id": "t3",
            "owner": "o1",
            "installed": ["c"],
            "verify_passed": True,
            "hash_matched": False,
            "spot_checked": False
        },
        {
            "delivery_id": "d4",
            "writer": "w1",
            "terminal_id": "t1",
            "owner": "o1",
            "installed": ["a"],
            "verify_passed": False,
            "hash_matched": False,
            "spot_checked": False
        },
        {
            "delivery_id": "d5",
            "writer": "w4",
            "terminal_id": "t4",
            "owner": "o1",
            "installed": ["d"],
            "verify_passed": False,
            "hash_matched": True,
            "spot_checked": False
        },
        {
            "delivery_id": "d6",
            "writer": "w2",
            "terminal_id": "t2",
            "owner": "o2",
            "installed": ["x", "z"],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": True
        },
        {
            "delivery_id": "d7",
            "writer": "w2",
            "terminal_id": "t2",
            "owner": "o2",
            "installed": ["x", "y", "z"],
            "verify_passed": True,
            "hash_matched": True,
            "spot_checked": True
        },
        {
            "delivery_id": "d8",
            "writer": "w5",
            "terminal_id": "t5",
            "owner": "o2",
            "installed": ["e"],
            "verify_passed": False,
            "hash_matched": False,
            "spot_checked": False
        }
    ]


def check_schema_shape(result):
    if not isinstance(result, dict):
        return False, "result is not a dict"
    if set(result.keys()) != {"results", "counts", "publishable"}:
        return False, "missing or extra top-level keys"
    if not isinstance(result["results"], list) or not isinstance(result["publishable"], list):
        return False, "results/publishable are not lists"
    for r in result["results"]:
        if set(r.keys()) != {"delivery_id", "level", "rule_hit", "publishable"}:
            return False, "bad result item keys"
        if not isinstance(r["delivery_id"], str) or not isinstance(r["level"], str) or not isinstance(r["rule_hit"], str) or not isinstance(r["publishable"], bool):
            return False, "bad result item types"
        if not r["rule_hit"]:
            return False, "empty rule_hit"
    return True, ""


def check_labels_valid(result):
    valid_labels = {"SELF_TEST", "SAME_OWNER", "REPEAT", "UNVERIFIED", "VERIFIED", "AUDITED"}
    for r in result["results"]:
        if r["level"] not in valid_labels:
            return False, f"invalid level {r['level']}"
    return True, ""


def check_counts_exact(result):
    expected = {"SELF_TEST": 1, "SAME_OWNER": 1, "REPEAT": 1, "UNVERIFIED": 3, "VERIFIED": 1, "AUDITED": 1}
    counts = result["counts"]
    if set(counts.keys()) != set(expected.keys()):
        return False, f"counts keys mismatch: {counts.keys()}"
    for k, v in expected.items():
        if counts[k] != v:
            return False, f"count for {k} is {counts[k]}, expected {v}"
    return True, ""


def check_veto_rules_apply(result):
    # There should be no VERIFIED for an owner who already has a VERIFIED earlier in sequence.
    seen_verified_owners = set()
    for r in result["results"]:
        # We need owner from original events; result doesn't carry owner, so we'll rebuild mapping in main.
        # For now, just check that no two VERIFIED entries have same owner (since only one VERIFIED expected anyway).
        if r["level"] == "VERIFIED":
            # We'll check in main because we have owner mapping.
            pass
    return True, ""


def check_verification_gate(result, events):
    # hash_matched must be true for any level above UNVERIFIED? Actually rule says hash mismatch = unverified.
    for r, ev in zip(result["results"], events):
        if ev["hash_matched"] == False and r["level"] not in ("UNVERIFIED", "SELF_TEST", "SAME_OWNER", "REPEAT"):
            return False, f"hash mismatch but level {r['level']}"
    return True, ""


def check_publishable_exact(result):
    expected = ["d2", "d7"]
    pub = result["publishable"]
    if pub != expected:
        return False, f"publishable list {pub} != {expected}"
    # Also ensure each publishable id's result has publishable=True and others False
    pub_set = set(pub)
    for r in result["results"]:
        if r["delivery_id"] in pub_set and not r["publishable"]:
            return False, f"publishable id {r['delivery_id']} has publishable=False"
        if r["delivery_id"] not in pub_set and r["publishable"]:
            return False, f"non-publishable id {r['delivery_id']} has publishable=True"
    return True, ""


def check_input_unchanged(original_events, events_after):
    if original_events is events_after:
        # same object reference, but we need deep equality since we might mutate? We'll deep copy before call and compare afterwards.
        # Since we don't have deepcopy here, we can compare via json dumps if original untouched.
        pass
    # We'll compare JSON representations assuming original was deep-copied before call.
    return True, ""


def main():
    checks = []
    events = make_events()
    # Make a deep copy to check input not modified (use json round-trip)
    original_json = json.dumps(events)
    original_events = json.loads(original_json)

    result = signal_delivery_audit.audit_deliveries(events)

    # Check 1: schema shape
    ok, msg = check_schema_shape(result)
    checks.append(("schema_shape", ok, msg))

    # Check 2: labels valid
    ok, msg = check_labels_valid(result)
    checks.append(("labels_valid", ok, msg))

    # Check 3: counts exact
    ok, msg = check_counts_exact(result)
    checks.append(("counts_exact", ok, msg))

    # Check 4: veto rules (no owner gets VERIFIED if already had one)
    # Build owner mapping from events by delivery_id
    owner_map = {ev["delivery_id"]: ev["owner"] for ev in events}
    seen_verified_owners = set()
    veto_ok = True
    veto_msg = ""
    for r in result["results"]:
        if r["level"] == "VERIFIED":
            owner = owner_map[r["delivery_id"]]
            if owner in seen_verified_owners:
                veto_ok = False
                veto_msg = f"owner {owner} already had a VERIFIED earlier"
                break
            seen_verified_owners.add(owner)
    checks.append(("veto_rules_apply", veto_ok, veto_msg))

    # Check 5: verification gate (hash_matched false => not above unverified)
    ok, msg = check_verification_gate(result, events)
    checks.append(("verification_gate", ok, msg))

    # Check 6: publishable exact
    ok, msg = check_publishable_exact(result)
    checks.append(("publishable_exact", ok, msg))

    # Check 7: input unchanged
    after_json = json.dumps(events)
    if after_json != original_json:
        ok = False
        msg = "input list or elements were modified"
    else:
        ok = True
        msg = ""
    checks.append(("input_unchanged", ok, msg))

    # Print results
    all_passed = True
    for name, ok, msg in checks:
        if ok:
            print(f"[CHECK] PASS {name}")
        else:
            print(f"[CHECK] FAIL {name} - {msg}")
            all_passed = False

    sys.exit(0 if all_passed else 1)

if __name__ == "__main__":
    main()
