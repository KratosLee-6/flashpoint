import copy


def gate_install_requests(requests):
    """Process a list of plugin install requests based on consent gate rules.

    Each request is a dict with fields:
        req_id (str)
        plugin (str)
        scan_critical (list of str)
        auto_yes (bool)
        has_tty (bool)
        consented_before (bool)
        consented_hash (str)
        current_hash (str)

    Returns dict with:
        results: list of dicts, each with req_id, status, reason, no_override
        counts: dict with counts of each status
        installable: list of plugin names of requests that result in OK status
    """
    # Deep copy to avoid modifying input
    reqs = copy.deepcopy(requests)

    results = []
    counts = {"DENIED": 0, "OK": 0, "WAITING_USER": 0}
    installable = []

    for req in reqs:
        req_id = req.get("req_id")
        plugin = req.get("plugin")
        scan_critical = req.get("scan_critical", [])
        auto_yes = req.get("auto_yes", False)
        has_tty = req.get("has_tty", False)
        consented_before = req.get("consented_before", False)
        consented_hash = req.get("consented_hash", "")
        current_hash = req.get("current_hash", "")

        status = None
        reason = ""
        no_override = False

        # Rule 1: Any critical scan finding -> DENIED, cannot be overridden
        if scan_critical:
            status = "DENIED"
            reason = "scan found " + scan_critical[0]
            no_override = True
        # Rule 2: If no critical, and no auto_yes, and no TTY -> DENIED (unattended default deny)
        elif not auto_yes and not has_tty:
            status = "DENIED"
            reason = "no TTY, default deny"
            no_override = True  # Based on evidence, unattended deny is not overrideable
        # Rule 3: If no critical and not auto_yes:
        #   If has_tty and prior consent with matching hash -> OK
        #   Else -> WAITING_USER
        elif not auto_yes:
            if has_tty and consented_before and consented_hash == current_hash:
                status = "OK"
                reason = "prior consent matches current hash"
                no_override = False
            else:
                status = "WAITING_USER"
                reason = "need user confirmation"
                no_override = False
        # Rule 4: auto_yes is True, no critical
        else:
            # Check prior consent: if consented_before and hash matches -> OK
            if consented_before and consented_hash == current_hash:
                status = "OK"
                reason = "auto yes and prior consent matches current hash"
                no_override = False
            else:
                # auto_yes automatically passes all non-critical checks -> OK
                status = "OK"
                reason = "auto yes accepts non-critical"
                no_override = False

        # Append result
        result = {
            "req_id": req_id,
            "status": status,
            "reason": reason,
            "no_override": no_override
        }
        results.append(result)
        counts[status] += 1
        if status == "OK":
            installable.append(plugin)

    return {
        "results": results,
        "counts": counts,
        "installable": installable
    }
