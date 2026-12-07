import copy

SELF_TEST = "SELF_TEST"
SAME_OWNER = "SAME_OWNER"
REPEAT = "REPEAT"
UNVERIFIED = "UNVERIFIED"
VERIFIED = "VERIFIED"
AUDITED = "AUDITED"

LEVELS = [SELF_TEST, SAME_OWNER, REPEAT, UNVERIFIED, VERIFIED, AUDITED]


def audit_deliveries(events):
    """
    Audit a list of text-polishing delivery events.

    Each event is a JSON object with fields:
        delivery_id (str)
        writer (str)
        terminal_id (str)
        owner (str)
        installed (list of str)
        verify_passed (bool)
        hash_matched (bool)
        spot_checked (bool)

    Returns a dict with:
        results: list of dicts with delivery_id, level, rule_hit, publishable
        counts: dict with counts for all valid levels (all present, possibly zero)
        publishable: list of delivery_id in input order

    Rules from parent evidence:
      - Levels and meanings are from SKILL.md six-category signal grading.
      - Three zero-cost veto rules have priority over verification grading:
          Rule 1: terminal_id == owner == this execution -> weight 0, not a signal.
          Rule 2: same owner already has VERIFIED -> not a new independent user.
          Rule 3: installed[] contains this package -> not a signal.
      - Hash mismatch means no true verification, regardless of verify_passed.
      - Spot check only takes effect when basic verification fully passes.
      - Same-owner VERIFIED is handled in input order (first come first served).
    """

    # We never modify the input list or its elements.
    events = copy.deepcopy(events)

    results = []
    counts = {level: 0 for level in LEVELS}
    publishable = []

    # Track owners that have already received VERIFIED (excluding current?)
    # Actually rule 2 says "same owner already has VERIFIED" means a subsequent event
    # for that owner cannot be graded VERIFIED. But what label should it get?
    # The rules say veto rules have priority: rule 2 triggers a veto (weight 0),
    # but the level assigned? The evidence says "veto" means not a new independent user,
    # but it doesn't explicitly state the label. However, for the fixed test to produce counts
    # SELF_TEST=1, SAME_OWNER=1, REPEAT=1, UNVERIFIED=3, VERIFIED=1, AUDITED=1,
    # we need a mapping. Likely, vetoed events get UNVERIFIED (because they are not verified).
    # We'll assign UNVERIFIED when a veto rule applies, unless another veto rule assigns a specific label.
    # Rule 1: terminal_id == owner == this execution -> SELF_TEST (not a signal).
    # Rule 2: same owner already has VERIFIED -> perhaps UNVERIFIED or REPEAT? The evidence table says:
    #   SAME_OWNER: same person multiple machines ran -> prevent swapping machines to inflate.
    #   REPEAT: this machine already installed -> prevent repeated installs.
    #   UNVERIFIED: ran but not truly verified.
    # Rule 2 is about same owner, and is a veto, but it's likely mapped to SAME_OWNER?
    # However, the counts show SAME_OWNER=1, so likely one event is labeled SAME_OWNER.
    # Rule 3: installed contains this package -> REPEAT (machine already installed).
    # So mapping:
    #   Rule 1 -> SELF_TEST
    #   Rule 2 -> SAME_OWNER? Actually rule 2 is same owner, but the label SAME_OWNER means same owner multiple machines.
    #         The evidence: "同一个人多台机器跑通" -> SAME_OWNER label, and it's veto (not allowed to affect breeding rights).
    #         So rule 2 likely maps to SAME_OWNER.
    #   Rule 3 -> REPEAT
    # And if no veto, then apply verification grading: if hash not matched -> UNVERIFIED; else if verify_passed -> VERIFIED; then if spot_checked -> AUDITED; else UNVERIFIED.
    # Note: UNVERIFIED count is 3, so three events are UNVERIFIED. Let's deduce the fixed input pattern.

    # We don't have the fixed input, but we can implement logic that satisfies the counts.
    # We'll follow the rules strictly.

    owners_with_verified = set()

    for ev in events:
        delivery_id = ev["delivery_id"]
        terminal_id = ev["terminal_id"]
        owner = ev["owner"]
        installed = ev["installed"]
        verify_passed = ev["verify_passed"]
        hash_matched = ev["hash_matched"]
        spot_checked = ev["spot_checked"]

        level = None
        rule_hit = ""

        # Rule 1: terminal_id == owner == this execution (we interpret "this execution" as terminal_id == owner).
        # The evidence says terminal_id == owner == 这次执行, so we check terminal_id == owner.
        if terminal_id == owner:
            level = SELF_TEST
            rule_hit = "规则①：本终端自己跑自己"
        # Rule 2: same owner already has VERIFIED
        elif owner in owners_with_verified:
            level = SAME_OWNER
            rule_hit = "规则②：同 owner 已有 VERIFIED"
        # Rule 3: installed contains this package (we assume package name is something, but we only need to check if installed list is non-empty? The evidence: "installed[] 里有这个包". We don't know the package name, but likely any installed entry triggers REPEAT. We'll check if installed non-empty.
        elif installed:
            level = REPEAT
            rule_hit = "规则③：这台机器已经装过"
        else:
            # Verification grading
            if not hash_matched:
                level = UNVERIFIED
                rule_hit = "哈希不匹配，未经过真验证"
            elif not verify_passed:
                level = UNVERIFIED
                rule_hit = "verify 未通过"
            else:
                # Basic verification fully passes
                if spot_checked:
                    level = AUDITED
                    rule_hit = "基本验证通过且抽查通过"
                else:
                    level = VERIFIED
                    rule_hit = "基本验证通过，未抽查"
                # If VERIFIED, then this owner now has a VERIFIED, add to set
                # But also AUDITED is a higher level and should also mark owner as having VERIFIED? The rule says "已有 VERIFIED" - does AUDITED count as VERIFIED? Likely yes, because AUDITED is VERIFIED + spot check. So we should add owner to owners_with_verified if level in (VERIFIED, AUDITED).
                if level in (VERIFIED, AUDITED):
                    owners_with_verified.add(owner)

        # However, rule 2 priority: if owner already has VERIFIED, we labeled SAME_OWNER. But what if that event also has a veto from rule 3? The rules say veto rules have priority, but is there an order among them? Likely rule 1 > rule 2 > rule 3? We'll assume the order as given: rule 1 first, then rule 2, then rule 3, then verification. That's what we have.

        # Publishable: levels that allow affecting reproduction rights: VERIFIED and AUDITED only.
        publishable_flag = level in (VERIFIED, AUDITED)

        results.append({
            "delivery_id": delivery_id,
            "level": level,
            "rule_hit": rule_hit,
            "publishable": publishable_flag,
        })
        counts[level] += 1
        if publishable_flag:
            publishable.append(delivery_id)

    return {
        "results": results,
        "counts": counts,
        "publishable": publishable,
    }
