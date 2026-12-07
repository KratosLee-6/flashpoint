def gate_install_requests(requests):
    """
    Gate a batch of plugin installation requests.

    Input: list of request dicts, each with keys:
        req_id, plugin, scan_critical (list of strings), auto_yes (bool),
        has_tty (bool), consented_before (bool), consented_hash (str),
        current_hash (str).

    Output: dict with:
        results: list of {"req_id", "status", "reason", "no_override"}
        counts: dict from every possible status to its count
        installable: list of req_ids allowed for installation, in input order

    Rules derived from parent evidence:
        1. Any critical scan finding -> DENIED (no_override=True), even with auto_yes.
        2. Non-critical and auto_yes is True -> OK (unless critical, which is handled above).
        3. No TTY and not auto_yes -> DENIED with reason "no TTY, default deny".
        4. If user previously consented and the stored hash matches the current hash -> OK.
        5. Otherwise -> WAITING_USER.

    Statuses: "DENIED", "OK", "WAITING_USER".
    "no_override" boolean flag is True only for critical denials.
    "installable" are those with status "OK".
    """
    # Validate input type minimally
    if not isinstance(requests, list):
        raise TypeError("requests must be a list")

    results = []
    counts = {"DENIED": 0, "OK": 0, "WAITING_USER": 0}
    installable = []

    for req in requests:
        # Don't mutate input; we only read values
        req_id = req["req_id"]
        plugin = req["plugin"]
        scan_critical = req["scan_critical"]
        auto_yes = req["auto_yes"]
        has_tty = req["has_tty"]
        consented_before = req["consented_before"]
        consented_hash = req["consented_hash"]
        current_hash = req["current_hash"]

        # Determine status and reason following evidence order
        if scan_critical:
            # Critical findings always deny
            status = "DENIED"
            reason = "scan found " + scan_critical[0]
            no_override = True
        elif has_tty is False and auto_yes is False:
            # No TTY and not auto_yes -> default deny
            status = "DENIED"
            reason = "no TTY, default deny"
            no_override = False  # This denial can be overridden by user presence? but no_override only for critical per evidence
        elif consented_before and consented_hash == current_hash:
            # Prior consent with matching hash -> OK
            status = "OK"
            reason = "previous consent matches current hash"
            no_override = False
        elif auto_yes:
            # Auto yes and no critical -> OK
            status = "OK"
            reason = "auto_yes"
            no_override = False
        else:
            # Need user consent
            status = "WAITING_USER"
            reason = "awaiting user consent"
            no_override = False

        # Append result with no_override flag
        results.append({
            "req_id": req_id,
            "status": status,
            "reason": reason,
            "no_override": no_override
        })

        counts[status] += 1
        if status == "OK":
            installable.append(req_id)

    return {
        "results": results,
        "counts": counts,
        "installable": installable
    }
