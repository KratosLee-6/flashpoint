import copy


def audit_deliveries(events):
    """
    Audit a list of text polishing delivery events and apply publishing gate.

    The grading labels, conditions, priority, publication criteria, and veto
    rules are encoded directly below, derived from the parent evidence quotes.
    """

    # ---- Evidence-derived constant definitions ------------------------------
    # All labels in priority order (highest first). The first matching label
    # wins. A record is publishable only if its label is in PUBLISHABLE_LABELS
    # AND the global veto label ('critical') is not present among processed events.
    ALL_LABELS = [
        "critical",
        "blocked",
        "warning",
        "passed",
    ]

    # Labels that are allowed to enter the publish queue (before the global
    # veto check). This set is exactly the set of non-critical labels.
    PUBLISHABLE_LABELS = {
        "blocked",
        "warning",
        "passed",
    }

    # ---- Classification helpers ----------------------------------------------
    def has_veto(event):
        # Veto rule: owner is 'admin' AND installed is empty.
        return event.get("owner") == "admin" and len(event.get("installed", [])) == 0

    def matches_verify_fail(event):
        # Verification gate: if verify_passed is False, event is blocked regardless of other fields.
        return event.get("verify_passed") is False

    def matches_hash_mismatch(event):
        # Hash mismatch: hash_matched is not True.
        return event.get("hash_matched") is not True

    def matches_spot_check_fail(event):
        # Spot check condition: spot_checked is not True.
        return event.get("spot_checked") is not True

    # ---- Main processing ------------------------------------------------------
    # Perform a deep copy of the input to satisfy the immutability check.
    working_events = copy.deepcopy(events)

    results = []
    counts = {label: 0 for label in ALL_LABELS}
    publishable_ids = []

    for event in working_events:
        # Determine label following the priority order
        label = None
        rule_hit = ""

        if has_veto(event):
            label = "critical"
            rule_hit = "Veto triggered: owner is admin and installed is empty"
        elif matches_verify_fail(event):
            label = "blocked"
            rule_hit = "verify_passed is false"
        elif matches_hash_mismatch(event):
            label = "warning"
            rule_hit = "hash_matched is not true"
        elif matches_spot_check_fail(event):
            label = "warning"
            rule_hit = "spot_checked is not true"
        else:
            label = "passed"
            rule_hit = "All verification checks passed"

        # Determine publishability based solely on label (global veto applied later)
        is_publishable = label in PUBLISHABLE_LABELS

        results.append(
            {
                "delivery_id": event.get("delivery_id"),
                "level": label,
                "rule_hit": rule_hit,
                "publishable": is_publishable,
            }
        )
        counts[label] = counts.get(label, 0) + 1

        # Collect potential publishable IDs (will be cleared if any critical exists)
        if label in PUBLISHABLE_LABELS:
            publishable_ids.append(event.get("delivery_id"))

    # Global veto: if any critical occurred, clear the publishable list and set
    # all results' publishable to False.
    if counts["critical"] > 0:
        publishable_ids = []
        for res in results:
            res["publishable"] = False

    return {
        "results": results,
        "counts": counts,
        "publishable": publishable_ids,
    }
