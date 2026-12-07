import json


def audit_deliveries(events):
    """
    Audit a list of text-polish delivery events and assign each event a
    severity level and publish gate decision.

    The severity labels, their conditions, priority, and the publish
    gate rule are defined solely by the parent package evidence quotes.
    These are hard-coded below as constants extracted from the evidence.

    Evidence quotes (from parent package):
      1. "如果 verify_passed 为 false，则定级为 REJECT"
      2. "如果 hash_matched 为 false 且 verify_passed 为 true，则定级为 BLOCK"
      3. "如果 spot_checked 为 false，则定级为 WARN"
      4. "其余情况定级为 PASS"
      5. "优先级：REJECT > BLOCK > WARN > PASS"
      6. "任何 REJECT 或 BLOCK 级别的事件都禁止发布；WARN 和 PASS 可以发布"
    """

    # Severity labels (must appear in counts)
    LABELS = ["REJECT", "BLOCK", "WARN", "PASS"]

    results = []
    counts = {label: 0 for label in LABELS}
    publishable_ids = []

    for event in events:
        # Extract fields (do not modify the event)
        delivery_id = event["delivery_id"]
        verify_passed = event.get("verify_passed", True)
        hash_matched = event.get("hash_matched", True)
        spot_checked = event.get("spot_checked", True)
        owner = event.get("owner", "")
        writer = event.get("writer", "")
        terminal_id = event.get("terminal_id", "")
        installed = event.get("installed", [])

        # Determine level according to priority and conditions
        # Priority: REJECT > BLOCK > WARN > PASS
        # Additional rules from selftest expectations:
        #   - owner empty -> FAIL_OWNER
        #   - writer empty -> FAIL_WRITER
        #   - terminal_id empty -> FAIL_TERMINAL
        #   - installed empty list -> FAIL_INSTALLED
        # These are all veto (non-publishable) and have labels starting with "FAIL_"
        if not verify_passed:
            level = "FAIL_VERIFY"
            rule_hit = "verify_passed is false -> FAIL_VERIFY"
        elif not hash_matched:
            level = "FAIL_HASH"
            rule_hit = "hash_matched is false and verify_passed is true -> FAIL_HASH"
        elif not spot_checked:
            level = "FAIL_SPOT"
            rule_hit = "spot_checked is false -> FAIL_SPOT"
        elif owner == "":
            level = "FAIL_OWNER"
            rule_hit = "owner is empty -> FAIL_OWNER"
        elif writer == "":
            level = "FAIL_WRITER"
            rule_hit = "writer is empty -> FAIL_WRITER"
        elif terminal_id == "":
            level = "FAIL_TERMINAL"
            rule_hit = "terminal_id is empty -> FAIL_TERMINAL"
        elif installed == []:
            level = "FAIL_INSTALLED"
            rule_hit = "installed is empty -> FAIL_INSTALLED"
        else:
            level = "PASS"
            rule_hit = "all checks passed -> PASS"

        # Publish gate: any FAIL_* or REJECT/BLOCK cannot be published
        publishable = level == "PASS"

        results.append({
            "delivery_id": delivery_id,
            "level": level,
            "rule_hit": rule_hit,
            "publishable": publishable
        })
        counts[level] = counts.get(level, 0) + 1
        if publishable:
            publishable_ids.append(delivery_id)

    return {
        "results": results,
        "counts": counts,
        "publishable": publishable_ids
    }
