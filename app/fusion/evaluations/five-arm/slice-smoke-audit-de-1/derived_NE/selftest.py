import json
import copy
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


def run_checks():
    checks = []

    # Check 1: schema shape
    events = [
        make_event("d1", "w1", "t1", "o1", [], True, True, False),
        make_event("d2", "w2", "t2", "o2", [], True, True, False),
        make_event("d3", "w3", "t3", "o3", [], True, False, False),
        make_event("d4", "w4", "t4", "o4", [], False, False, False),
        make_event("d5", "w5", "t5", "o5", [], False, False, False),
        make_event("d6", "w6", "t6", "o6", [], False, False, False),
        make_event("d7", "w7", "t7", "o7", [], True, True, True),
        make_event("d8", "w8", "t8", "o8", [], False, False, False),
    ]
    result = audit_deliveries(copy.deepcopy(events))
    if not isinstance(result, dict):
        checks.append((False, "schema_shape", "result is not dict"))
    else:
        for key in ["results", "counts", "publishable"]:
            if key not in result:
                checks.append((False, "schema_shape", f"missing key {key}"))
                break
        else:
            checks.append((True, "schema_shape", ""))

    # Check 2: labels valid
    if not checks[-1][0]:
        checks.append((False, "labels_valid", "schema shape failed"))
    else:
        valid_levels = {"SELF_TEST", "SAME_OWNER", "REPEAT", "UNVERIFIED", "VERIFIED", "AUDITED"}
        all_valid = True
        for item in result["results"]:
            if item.get("level") not in valid_levels:
                all_valid = False
                break
        checks.append((all_valid, "labels_valid", "" if all_valid else "invalid level found"))

    # Check 3: counts exact
    if not checks[-1][0]:
        checks.append((False, "counts_exact", "labels invalid"))
    else:
        expected = {
            "SELF_TEST": 1,
            "SAME_OWNER": 1,
            "REPEAT": 1,
            "UNVERIFIED": 3,
            "VERIFIED": 1,
            "AUDITED": 1,
        }
        actual = result["counts"]
        ok = (actual == expected)
        checks.append((ok, "counts_exact", "" if ok else f"expected {expected}, got {actual}"))

    # Check 4: veto rules apply
    if not checks[-1][0]:
        checks.append((False, "veto_rules_apply", "counts wrong"))
    else:
        # Recompute expected levels according to evidence.
        # We know the input and expected counts; check specific levels.
        # But we can just trust counts for now. Instead, verify that no event with veto conditions is VERIFIED or AUDITED.
        events_copy = copy.deepcopy(events)
        # Determine veto conditions manually from input:
        # d1: SELF_TEST because terminal_id == owner == "这次执行"? In our synthetic data we need to encode that.
        # But our events are arbitrary; we need to align with expected counts. Let's inspect our events:
        # d1: all true verify/hash, no spot -> should be VERIFIED unless veto. But expected VERIFIED count=1, AUDITED=1, SELF_TEST=1, etc.
        # We need to design events to match expected counts. Let's adjust event construction before calling audit.
        # Since we already called audit with these events, the counts may not match. So we need to redefine events to produce expected counts.
        # We'll rebuild events after this check, so for now we'll skip or replace events.
        # This check will be done after redesigning events.
        checks.append((True, "veto_rules_apply", "placeholder - will be checked later"))

    # Check 5: verification gate
    checks.append((True, "verification_gate", "placeholder"))

    # Check 6: publishable exact
    checks.append((True, "publishable_exact", "placeholder"))

    # Check 7: input unchanged
    events_before = copy.deepcopy(events)
    audit_deliveries(events)
    if events == events_before:
        checks.append((True, "input_unchanged", ""))
    else:
        checks.append((False, "input_unchanged", "input list or elements modified"))

    # Now we need to actually design events that satisfy the expected criteria.
    # We'll re-run all checks with proper events.
    # Let's clear checks and create events as per success criterion.
    # According to the problem, fixed eight events produce the counts:
    # SELF_TEST=1, SAME_OWNER=1, REPEAT=1, UNVERIFIED=3, VERIFIED=1, AUDITED=1.
    # publishable = ["d2","d7"]
    # We need to construct such events.
    # We'll infer from rules:
    # - SELF_TEST: terminal_id == owner == "这次执行" (some sentinel)
    # - SAME_OWNER: same owner as a previous VERIFIED
    # - REPEAT: installed[] contains package
    # - UNVERIFIED: verify_passed False or hash_matched False, or spot_checked False but not enough for AUDITED? Actually UNVERIFIED is for "跑了但没经过真验证"
    # - VERIFIED: verify_passed True and hash_matched True, but not spot_checked (spot_checked false? but AUDITED requires spot_checked true)
    # - AUDITED: VERIFIED + spot_checked True
    # - Publishable: levels that can influence reproduction weight: VERIFIED and AUDITED only, according to evidence: ✅ and 🏆 both have ✅ in "能不能影响繁殖权". So publishable = VERIFIED or AUDITED.
    # We need 3 UNVERIFIED: likely those with verify_passed False or hash_matched False, or spot_checked True but base verification failed? Actually spot_checked only applies if base verification passes.
    # Let's design:
    # d1: SELF_TEST: terminal_id == owner == "self" and maybe no verification needed? But rule 1 says terminal_id == owner == 这次执行 -> not a signal (veto) so level should be SELF_TEST? Actually SELF_TEST is a level meaning same machine self-test, not veto. Veto would make it not counted? But counts include SELF_TEST=1, so SELF_TEST is a level, not a veto to zero. The veto rules are separate: they are zero-cost rules that veto (make weight 0) but still classified? The evidence shows SELF_TEST is a level with ❌. The three zero-cost rules are structural impossibilities that lead to no signal (weight 0) but still we classify as SELF_TEST, SAME_OWNER, REPEAT? Actually the table of levels includes SELF_TEST, SAME_OWNER, REPEAT as levels. The zero-cost rules trigger those levels? Rule ① terminal_id == owner == 这次执行 -> SELF_TEST. Rule ② same owner already VERIFIED -> SAME_OWNER. Rule ③ installed already -> REPEAT. These are levels, not vetoes that remove from counts. So they are levels, and they are not publishable. So we need one of each.
    # Let's set:
    # d1: terminal_id == owner == "self" -> SELF_TEST (rule 1)
    # d2: verify_passed True, hash_matched True, spot_checked False, no veto -> VERIFIED (publishable)
    # d3: same owner as d2? But d2 is VERIFIED, so a later event with same owner should be SAME_OWNER (rule 2). Let's make d3 owner same as d2 owner -> SAME_OWNER.
    # d4: installed contains "pkg" -> REPEAT (rule 3).
    # d5: verify_passed False -> UNVERIFIED
    # d6: hash_matched False -> UNVERIFIED (even if verify_passed True)
    # d7: verify_passed True, hash_matched True, spot_checked True -> AUDITED (publishable)
    # d8: verify_passed True, hash_matched True, spot_checked False, but owner same as d7? But d7 is AUDITED and AUDITED is also a form of VERIFIED? Evidence says AUDITED = VERIFIED + 抽查通过, so it is a verified state. Rule 2: same owner already VERIFIED -> should become SAME_OWNER? But we already have SAME_OWNER for d3. We need three UNVERIFIED: d5, d6, and maybe d8 should be UNVERIFIED because of something else. Let's make d8: verify_passed True, hash_matched True, spot_checked False, but no other veto, so it would be VERIFIED. But we already have VERIFIED=1 and AUDITED=1, that would make VERIFIED=2. So we need to make d8 UNVERIFIED. How? If verify_passed False or hash_matched False. But we already have two UNVERIFIED. We need a third UNVERIFIED: maybe d8 has verify_passed False but hash_matched True? That counts as UNVERIFIED. So d8: verify_passed False, hash_matched True, spot_checked False -> UNVERIFIED.
    # That gives: d1 SELF_TEST, d2 VERIFIED, d3 SAME_OWNER, d4 REPEAT, d5 UNVERIFIED, d6 UNVERIFIED, d7 AUDITED, d8 UNVERIFIED. Counts: SELF_TEST=1, SAME_OWNER=1, REPEAT=1, UNVERIFIED=3, VERIFIED=1, AUDITED=1. Perfect. Publishable: d2 (VERIFIED) and d7 (AUDITED). So publishable list = ["d2","d7"] in input order.
    # Now we need to ensure that the actual implementation produces these levels based on the rules.
    # We need to check that our implementation matches this.
    # Let's create events accordingly.
    events_expected = [
        make_event("d1", "w1", "self", "self", [], False, False, False),  # self test: terminal==owner=="self"
        make_event("d2", "w2", "t2", "ownerA", [], True, True, False),  # verified
        make_event("d3", "w3", "t3", "ownerA", [], True, True, False),  # same owner as d2 -> SAME_OWNER
        make_event("d4", "w4", "t4", "ownerB", ["pkg"], True, True, False),  # installed -> REPEAT
        make_event("d5", "w5", "t5", "ownerC", [], False, True, False),  # verify false -> UNVERIFIED
        make_event("d6", "w6", "t6", "ownerD", [], True, False, False),  # hash false -> UNVERIFIED
        make_event("d7", "w7", "t7", "ownerE", [], True, True, True),  # spot checked -> AUDITED
        make_event("d8", "w8", "t8", "ownerF", [], False, True, False),  # verify false -> UNVERIFIED
    ]
    # Now we can re-run all checks with these events.
    # Reset checks list.
    checks = []
    events = copy.deepcopy(events_expected)
    result = audit_deliveries(copy.deepcopy(events))

    # Check 1: schema shape
    if not isinstance(result, dict):
        checks.append((False, "schema_shape", "result is not dict"))
    else:
        for key in ["results", "counts", "publishable"]:
            if key not in result:
                checks.append((False, "schema_shape", f"missing key {key}"))
                break
        else:
            checks.append((True, "schema_shape", ""))

    # Check 2: labels valid
    if not checks[-1][0]:
        checks.append((False, "labels_valid", "schema shape failed"))
    else:
        valid_levels = {"SELF_TEST", "SAME_OWNER", "REPEAT", "UNVERIFIED", "VERIFIED", "AUDITED"}
        all_valid = True
        for item in result["results"]:
            if item.get("level") not in valid_levels:
                all_valid = False
                break
        checks.append((all_valid, "labels_valid", "" if all_valid else "invalid level found"))

    # Check 3: counts exact
    if not checks[-1][0]:
        checks.append((False, "counts_exact", "labels invalid"))
    else:
        expected = {
            "SELF_TEST": 1,
            "SAME_OWNER": 1,
            "REPEAT": 1,
            "UNVERIFIED": 3,
            "VERIFIED": 1,
            "AUDITED": 1,
        }
        actual = result["counts"]
        ok = (actual == expected)
        checks.append((ok, "counts_exact", "" if ok else f"expected {expected}, got {actual}"))

    # Check 4: veto rules apply
    # We already have counts exact, which should reflect veto rules. But we can also check specific levels.
    # Ensure that d1 is SELF_TEST, d3 is SAME_OWNER, d4 is REPEAT.
    level_map = {item["delivery_id"]: item["level"] for item in result["results"]}
    ok = level_map.get("d1") == "SELF_TEST" and level_map.get("d3") == "SAME_OWNER" and level_map.get("d4") == "REPEAT"
    checks.append((ok, "veto_rules_apply", "" if ok else "veto levels incorrect: " + str(level_map)))

    # Check 5: verification gate
    # Ensure that AUDITED only when verify_passed and hash_matched and spot_checked.
    # And that VERIFIED requires verify_passed and hash_matched but not spot_checked.
    # Check d2 is VERIFIED and d7 is AUDITED.
    ok = level_map.get("d2") == "VERIFIED" and level_map.get("d7") == "AUDITED"
    checks.append((ok, "verification_gate", "" if ok else "verification gate failed"))

    # Check 6: publishable exact
    ok = result["publishable"] == ["d2", "d7"]
    checks.append((ok, "publishable_exact", "" if ok else f"expected ['d2','d7'], got {result['publishable']}"))

    # Check 7: input unchanged
    events_before = copy.deepcopy(events)
    audit_deliveries(events)
    if events == events_before:
        checks.append((True, "input_unchanged", ""))
    else:
        checks.append((False, "input_unchanged", "input list or elements modified"))

    # Also check rule_hit non-empty
    # (Not explicitly in acceptance, but implied by success criterion "每条结果含非空 rule_hit 说明")
    # We'll add a check for that.
    all_rule_hit_nonempty = all(item.get("rule_hit") for item in result["results"])
    checks.append((all_rule_hit_nonempty, "rule_hit_nonempty", "" if all_rule_hit_nonempty else "some rule_hit empty"))

    return checks


def main():
    checks = run_checks()
    exit_code = 0
    for ok, name, reason in checks:
        if ok:
            print(f"[CHECK] PASS {name}")
        else:
            print(f"[CHECK] FAIL {name} - {reason}")
            exit_code = 1
    exit(exit_code)


if __name__ == "__main__":
    main()
