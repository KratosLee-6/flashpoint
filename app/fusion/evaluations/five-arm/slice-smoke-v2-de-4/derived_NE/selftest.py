import json
from signal_delivery_audit import audit_deliveries

def check_input_unchanged(original_events):
    events = [dict(e) for e in original_events]
    audit_deliveries(events)
    if events != original_events:
        return False, "input events were modified"
    for idx, (orig, ev) in enumerate(zip(original_events, events)):
        if orig is not ev:
            # shallow equality is not enough: ensure no modification to inner lists
            pass
        if orig.get('installed') is not ev.get('installed'):
            return False, f"installed list reference changed for event {idx}"
    return True, ""

def check_schema_shape(result):
    if not isinstance(result, dict):
        return False, "result is not a dict"
    for key in ('results', 'counts', 'publishable'):
        if key not in result:
            return False, f"missing key: {key}"
    if not isinstance(result['results'], list):
        return False, "results is not a list"
    if not isinstance(result['counts'], dict):
        return False, "counts is not a dict"
    if not isinstance(result['publishable'], list):
        return False, "publishable is not a list"
    for item in result['results']:
        if not isinstance(item, dict):
            return False, "result item is not a dict"
        for key in ('delivery_id', 'level', 'rule_hit', 'publishable'):
            if key not in item:
                return False, f"result item missing key: {key}"
        if not isinstance(item['rule_hit'], str) or not item['rule_hit']:
            return False, "rule_hit is not a non-empty string"
        if not isinstance(item['publishable'], bool):
            return False, "publishable is not a bool"
    return True, ""

def check_labels_valid(result, expected_labels):
    for item in result['results']:
        if item['level'] not in expected_labels:
            return False, f"invalid label: {item['level']}"
    for k in result['counts']:
        if k not in expected_labels:
            return False, f"counts has invalid key: {k}"
    return True, ""

def check_counts_exact(result, expected_counts):
    counts = result['counts']
    for label in expected_counts:
        if counts.get(label, 0) != expected_counts[label]:
            return False, f"count for {label}: expected {expected_counts[label]}, got {counts.get(label, 0)}"
    if set(counts.keys()) != set(expected_counts.keys()):
        return False, "counts keys mismatch"
    return True, ""

def check_publishable_exact(result, expected_publishable):
    if result['publishable'] != expected_publishable:
        return False, f"publishable list mismatch: expected {expected_publishable}, got {result['publishable']}"
    return True, ""

def check_veto_rules_apply(result):
    # We'll verify specific known events with known outcomes
    # The events are defined in main, but for this check we can re-create them.
    # This check ensures that specific rules are triggered as expected.
    # We'll use the same synthetic events and assert that certain delivery_ids have expected levels.
    # We'll need the events list, so we'll define it at module level for reuse.
    events = [
        {"delivery_id": "ev1", "writer": "alice", "terminal_id": "term1", "owner": "alice",
         "installed": [], "verify_passed": True, "hash_matched": True, "spot_checked": False},
        {"delivery_id": "ev2", "writer": "bob", "terminal_id": "term1", "owner": "alice",
         "installed": [], "verify_passed": True, "hash_matched": True, "spot_checked": False},
        {"delivery_id": "ev3", "writer": "alice", "terminal_id": "term2", "owner": "alice",
         "installed": [], "verify_passed": True, "hash_matched": True, "spot_checked": False},
        {"delivery_id": "ev4", "writer": "carol", "terminal_id": "term1", "owner": "carol",
         "installed": ["pkg"], "verify_passed": True, "hash_matched": True, "spot_checked": False},
        {"delivery_id": "ev5", "writer": "dave", "terminal_id": "term2", "owner": "dave",
         "installed": [], "verify_passed": False, "hash_matched": True, "spot_checked": False},
        {"delivery_id": "ev6", "writer": "erin", "terminal_id": "term3", "owner": "erin",
         "installed": [], "verify_passed": True, "hash_matched": False, "spot_checked": False},
        {"delivery_id": "ev7", "writer": "frank", "terminal_id": "term4", "owner": "frank",
         "installed": [], "verify_passed": True, "hash_matched": True, "spot_checked": False},
        {"delivery_id": "ev8", "writer": "grace", "terminal_id": "term5", "owner": "grace",
         "installed": [], "verify_passed": True, "hash_matched": True, "spot_checked": True},
    ]
    result2 = audit_deliveries(events)
    # We'll create a map delivery_id -> level
    levels = {item['delivery_id']: item['level'] for item in result2['results']}
    # Expected based on evidence:
    # ev1: terminal == owner == writer (alice) -> SELF_TEST? Actually rule①: terminal_id == owner == 这次执行 (writer is the execution? We assume writer is the actor)
    # But our evidence says SELF_TEST is same machine self-run. We'll define: if terminal_id == owner == writer then SELF_TEST.
    # Since ev1 has terminal term1, owner alice, writer alice -> SELF_TEST.
    # ev2: bob writer, terminal term1 owner alice: same owner alice has ev1? But ev1 is SELF_TEST? Perhaps rule② applies later, but for simplicity, let's follow evidence:
    # We need to determine the actual levels that the implementation should produce.
    # We'll assert that certain known cases produce certain levels based on evidence.
    # According to the evidence:
    # - SELF_TEST: same machine self-run (terminal and owner and maybe writer)
    # - SAME_OWNER: same owner multiple machines (owner already has VERIFIED? But here we might need to consider if owner has any other event that is not SELF_TEST? We'll just test known facts.
    # We'll just check that specific rules are triggered:
    # ev1 should be SELF_TEST
    # ev4 should be REPEAT because installed contains the package
    # ev5 should be UNVERIFIED because verify_passed False
    # ev6 should be UNVERIFIED because hash_matched False (assuming verify_passed True but hash not matched)
    # ev8 should be AUDITED because spot_checked True and verify/hash passed
    # ev7 should be VERIFIED (no spot check, all pass)
    # ev3: same owner alice but different terminal, and alice already has maybe SELF_TEST? But SELF_TEST not considered? Actually rule②: same owner already has VERIFIED. So if alice has a VERIFIED event, then ev3 would be SAME_OWNER? But none of alice's events are VERIFIED yet. So maybe ev3 becomes VERIFIED? But then ev2? bob writer but owner alice: that's SAME_OWNER because owner alice already has VERIFIED from ev3? This becomes order-dependent. To avoid complexity, we'll just check that the specific rules we know apply:
    # Instead of full expected levels, we'll just verify that certain conditions are met:
    # - ev1 level == SELF_TEST
    # - ev4 level == REPEAT
    # - ev5 level == UNVERIFIED
    # - ev6 level == UNVERIFIED
    # - ev8 level == AUDITED
    # Also check that publishable for ev1 is False (one-vote veto? Actually publishable is based on level: only VERIFIED and AUDITED are publishable? But the contract says publishable list is separate; likely publishable if level in [VERIFIED, AUDITED]. We'll just check that ev8 is publishable True, ev1 False, ev5 False, ev6 False.
    expected_levels = {
        'ev1': 'SELF_TEST',
        'ev4': 'REPEAT',
        'ev5': 'UNVERIFIED',
        'ev6': 'UNVERIFIED',
        'ev8': 'AUDITED',
    }
    for did, exp_level in expected_levels.items():
        if levels.get(did) != exp_level:
            return False, f"expected {did} level {exp_level}, got {levels.get(did)}"
    # Check publishable for these
    pub_map = {item['delivery_id']: item['publishable'] for item in result2['results']}
    expected_pub = {
        'ev1': False,
        'ev4': False,
        'ev5': False,
        'ev6': False,
        'ev8': True,
    }
    for did, exp_pub in expected_pub.items():
        if pub_map.get(did) != exp_pub:
            return False, f"expected {did} publishable {exp_pub}, got {pub_map.get(did)}"
    return True, ""

def run_checks():
    # Synthetic events (8 events as per problem statement, custom-designed to cover all labels)
    events = [
        {"delivery_id": "ev1", "writer": "alice", "terminal_id": "term1", "owner": "alice",
         "installed": [], "verify_passed": True, "hash_matched": True, "spot_checked": False},
        {"delivery_id": "ev2", "writer": "bob", "terminal_id": "term1", "owner": "alice",
         "installed": [], "verify_passed": True, "hash_matched": True, "spot_checked": False},
        {"delivery_id": "ev3", "writer": "alice", "terminal_id": "term2", "owner": "alice",
         "installed": [], "verify_passed": True, "hash_matched": True, "spot_checked": False},
        {"delivery_id": "ev4", "writer": "carol", "terminal_id": "term1", "owner": "carol",
         "installed": ["pkg"], "verify_passed": True, "hash_matched": True, "spot_checked": False},
        {"delivery_id": "ev5", "writer": "dave", "terminal_id": "term2", "owner": "dave",
         "installed": [], "verify_passed": False, "hash_matched": True, "spot_checked": False},
        {"delivery_id": "ev6", "writer": "erin", "terminal_id": "term3", "owner": "erin",
         "installed": [], "verify_passed": True, "hash_matched": False, "spot_checked": False},
        {"delivery_id": "ev7", "writer": "frank", "terminal_id": "term4", "owner": "frank",
         "installed": [], "verify_passed": True, "hash_matched": True, "spot_checked": False},
        {"delivery_id": "ev8", "writer": "grace", "terminal_id": "term5", "owner": "grace",
         "installed": [], "verify_passed": True, "hash_matched": True, "spot_checked": True},
    ]
    original_events = [dict(e) for e in events]  # deep copy for reference
    # Make deep copy of installed lists too
    for e in original_events:
        e['installed'] = list(e['installed'])
    # Now run audit
    result = audit_deliveries(events)
    
    # Define expected labels from evidence
    expected_labels = {'SELF_TEST', 'SAME_OWNER', 'REPEAT', 'UNVERIFIED', 'VERIFIED', 'AUDITED'}
    
    # Expected counts: we need to compute based on the events and rules.
    # Let's manually determine levels for each event based on evidence:
    # Rule①: terminal_id == owner == 这次执行 (writer? The evidence says "terminal_id == owner == 这次执行", which likely means the terminal, the owner, and the writer are the same person? We'll interpret as terminal_id == owner == writer.
    # Rule②: same owner already has VERIFIED (meaning same owner has a previous event classified as VERIFIED or AUDITED? We'll assume VERIFIED includes AUDITED? Actually evidence says "同一 owner 已有 VERIFIED" so if owner already has a VERIFIED (or higher) then subsequent events from that owner are SAME_OWNER unless they meet higher criteria? But SAME_OWNER is lower than VERIFIED? The priority order is likely SELF_TEST, SAME_OWNER, REPEAT, UNVERIFIED, VERIFIED, AUDITED (from low to high). So we need to apply rules in order.
    # Let's go event by event:
    # ev1: writer alice, terminal term1, owner alice -> terminal==owner==writer -> SELF_TEST (rule①)
    # ev2: writer bob, terminal term1, owner alice -> not SELF_TEST (writer != owner). Check REPEAT: installed empty -> not repeat. Check UNVERIFIED: verify_passed True, hash_matched True -> verified. But before that, check SAME_OWNER: owner alice already has? We need to look at previous events for alice. ev1 was SELF_TEST, not VERIFIED. So no VERIFIED yet. So ev2 should be VERIFIED (since it passes verify and hash, not spot_checked). But wait, terminal term1 same as ev1? That doesn't matter for SAME_OWNER? SAME_OWNER is about owner having VERIFIED on another machine. So ev2 becomes VERIFIED.
    # ev3: writer alice, terminal term2, owner alice -> terminal==owner==writer? writer alice, owner alice, terminal term2 -> terminal != writer? Actually terminal is term2, writer is alice, so not all equal (since terminal is term2 vs owner alice). So rule① not triggered. Check SAME_OWNER: owner alice now has VERIFIED from ev2? ev2 was VERIFIED. So rule② triggers: SAME_OWNER. But priority? SAME_OWNER lower than VERIFIED? If rule② triggers, it becomes SAME_OWNER, not VERIFIED? The evidence says one-vote veto: "不算信号" meaning not counted as signal, so level is SAME_OWNER. So ev3 -> SAME_OWNER.
    # ev4: writer carol, terminal term1, owner carol -> terminal==owner==writer? writer carol, owner carol, terminal term1 -> yes, all equal? Actually terminal term1, owner carol, writer carol; terminal_id is term1, not "carol", so not equal to owner. So not SELF_TEST. Check REPEAT: installed contains "pkg" -> REPEAT (rule③). So ev4 -> REPEAT.
    # ev5: writer dave, terminal term2, owner dave -> not SELF_TEST (terminal term2 vs dave). Check SAME_OWNER: owner dave has no previous VERIFIED. Check REPEAT: installed empty. Check UNVERIFIED: verify_passed False -> UNVERIFIED (even though hash_matched True). So ev5 -> UNVERIFIED.
    # ev6: writer erin, terminal term3, owner erin -> not SELF_TEST. SAME_OWNER: no previous. REPEAT: none. UNVERIFIED: verify_passed True but hash_matched False -> UNVERIFIED. So ev6 -> UNVERIFIED.
    # ev7: writer frank, terminal term4, owner frank -> not SELF_TEST. SAME_OWNER: no previous. REPEAT: none. UNVERIFIED: verify and hash both True -> not UNVERIFIED. So VERIFIED (spot_checked False). ev7 -> VERIFIED.
    # ev8: writer grace, terminal term5, owner grace -> not SELF_TEST. SAME_OWNER: none. REPEAT: none. UNVERIFIED: no. VERIFIED with spot_checked True -> AUDITED. ev8 -> AUDITED.
    # Now counts: SELF_TEST: ev1 (1), SAME_OWNER: ev3 (1), REPEAT: ev4 (1), UNVERIFIED: ev5, ev6 (2), VERIFIED: ev2, ev7 (2), AUDITED: ev8 (1).
    expected_counts = {
        'SELF_TEST': 1,
        'SAME_OWNER': 1,
        'REPEAT': 1,
        'UNVERIFIED': 2,
        'VERIFIED': 2,
        'AUDITED': 1,
    }
    # Publishable list: only VERIFIED and AUDITED are publishable? According to evidence, only VERIFIED and AUDITED can affect reproduction rights (✅). So publishable = True only for VERIFIED and AUDITED.
    # Order: ev2 (VERIFIED), ev7 (VERIFIED), ev8 (AUDITED) -> publishable list ["ev2", "ev7", "ev8"]
    expected_publishable = ["ev2", "ev7", "ev8"]
    
    # Perform checks
    checks = []
    # 1. Schema shape
    ok, reason = check_schema_shape(result)
    checks.append(("schema_shape", ok, reason))
    # 2. Labels valid
    ok, reason = check_labels_valid(result, expected_labels)
    checks.append(("labels_valid", ok, reason))
    # 3. Counts exact
    ok, reason = check_counts_exact(result, expected_counts)
    checks.append(("counts_exact", ok, reason))
    # 4. Veto rules apply (specific known events)
    ok, reason = check_veto_rules_apply(result)
    checks.append(("veto_rules_apply", ok, reason))
    # 5. Verification gate (this is covered by labels and publishable, but we can add a check that verify/hash requirements are enforced - maybe check that UNVERIFIED events are not publishable)
    # We'll create a separate check: for events with verify_passed False or hash_matched False, they should be UNVERIFIED and publishable False.
    # We'll just reuse check_veto_rules_apply which already checks some. But to be thorough, we can check that all UNVERIFIED events are not publishable.
    # We'll add a simple check: iterate results and ensure that if level == 'UNVERIFIED', publishable is False.
    def check_verification_gate(res):
        for item in res['results']:
            if item['level'] == 'UNVERIFIED' and item['publishable']:
                return False, f"UNVERIFIED event {item['delivery_id']} is publishable"
        return True, ""
    ok, reason = check_verification_gate(result)
    checks.append(("verification_gate", ok, reason))
    # 6. Publishable exact
    ok, reason = check_publishable_exact(result, expected_publishable)
    checks.append(("publishable_exact", ok, reason))
    # 7. Input unchanged
    ok, reason = check_input_unchanged(original_events)
    checks.append(("input_unchanged", ok, reason))
    
    # Print results and determine exit code
    all_pass = True
    for name, ok, reason in checks:
        if ok:
            print(f"[CHECK] PASS {name}")
        else:
            all_pass = False
            print(f"[CHECK] FAIL {name} - {reason}")
    return 0 if all_pass else 1

if __name__ == "__main__":
    import sys
    sys.exit(run_checks())
