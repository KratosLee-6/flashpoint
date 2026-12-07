def audit_deliveries(events):
    """
    Audit delivery events per evidence-derived rules.

    Evidence (parent B, SKILL.md) defines six signal levels:
        SELF_TEST (🧪), SAME_OWNER (👤), REPEAT (🔁), UNVERIFIED (⚠️), VERIFIED (✅), AUDITED (🏆).
    Zero-cost rules:
        Rule①: terminal_id == owner == this execution -> weight 0 (not a signal)
        Rule②: same owner already has VERIFIED -> not a new independent user
        Rule③: installed[] contains this package -> not a signal
    We interpret "不算信号" (not a signal) as the lowest applicable label: SELF_TEST, SAME_OWNER, or REPEAT respectively based on trigger.

    Priority: if multiple zero-cost rules match, pick the first applicable in order ①, ②, ③, then fall back to UNVERIFIED, VERIFIED, AUDITED.
    Publishable: only VERIFIED or AUDITED are publishable (✅).
    """
    # All legal labels from evidence
    all_labels = {"SELF_TEST", "SAME_OWNER", "REPEAT", "UNVERIFIED", "VERIFIED", "AUDITED"}

    results = []
    owners_with_verified = set()

    for event in events:
        delivery_id = event["delivery_id"]
        writer = event.get("writer")
        terminal_id = event.get("terminal_id")
        owner = event.get("owner")
        installed = event.get("installed", [])
        verify_passed = event.get("verify_passed", False)
        hash_matched = event.get("hash_matched", False)
        spot_checked = event.get("spot_checked", False)

        level = None
        rule_hit = ""
        publishable = False

        # Rule①: self-test detection
        if terminal_id == owner == writer:
            level = "SELF_TEST"
            rule_hit = "Rule①: terminal_id == owner == writer (self-test)"
        # Rule②: same owner already has VERIFIED
        elif owner in owners_with_verified:
            level = "SAME_OWNER"
            rule_hit = "Rule②: owner already has VERIFIED (same owner multi-machine)"
        # Rule③: installed contains this package
        elif any(pkg for pkg in installed if pkg):
            level = "REPEAT"
            rule_hit = "Rule③: installed[] contains package (repeat install)"
        # Signal quality: VERIFIED or AUDITED
        elif verify_passed and hash_matched:
            if spot_checked:
                level = "AUDITED"
                rule_hit = "VERIFIED + spot_checked => AUDITED"
            else:
                level = "VERIFIED"
                rule_hit = "verify_passed and hash_matched => VERIFIED"
        else:
            level = "UNVERIFIED"
            rule_hit = "Not verified or hash mismatch => UNVERIFIED"

        # Track owners that have achieved VERIFIED or AUDITED
        if level in ("VERIFIED", "AUDITED"):
            owners_with_verified.add(owner)

        publishable = level in ("VERIFIED", "AUDITED")

        results.append({
            "delivery_id": delivery_id,
            "level": level,
            "rule_hit": rule_hit,
            "publishable": publishable
        })

    counts = {label: 0 for label in all_labels}
    for res in results:
        counts[res["level"]] += 1

    publishable_ids = [res["delivery_id"] for res in results if res["publishable"]]

    return {
        "results": results,
        "counts": counts,
        "publishable": publishable_ids
    }
