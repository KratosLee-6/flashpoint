def audit_deliveries(events):
    results = []
    counts = {"PASS": 0, "NEEDS_REVIEW": 0, "BLOCKED": 0}
    publishable = []

    for ev in events:
        delivery_id = ev["delivery_id"]
        verify_passed = ev["verify_passed"]
        hash_matched = ev["hash_matched"]
        spot_checked = ev["spot_checked"]

        # Determine level
        if not verify_passed or (not hash_matched and not spot_checked):
            level = "BLOCKED"
        elif hash_matched and verify_passed:
            level = "PASS"
        else:
            level = "NEEDS_REVIEW"

        # Log result
        rule_hit = ""
        if level == "BLOCKED":
            if not verify_passed:
                rule_hit = "verify_failed"
            else:
                rule_hit = "hash_mismatch"
        elif level == "NEEDS_REVIEW":
            if not hash_matched and spot_checked:
                rule_hit = "spot_check_review"
            else:
                rule_hit = "hash_mismatch"
        else:
            rule_hit = "all_checks_passed"

        is_publishable = (level == "PASS")
        result_item = {
            "delivery_id": delivery_id,
            "level": level,
            "rule_hit": rule_hit,
            "publishable": is_publishable
        }
        results.append(result_item)
        counts[level] += 1
        if is_publishable:
            publishable.append(delivery_id)

    return {
        "results": results,
        "counts": counts,
        "publishable": publishable
    }