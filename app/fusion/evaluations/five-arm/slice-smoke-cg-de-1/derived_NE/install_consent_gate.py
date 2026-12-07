import copy

def gate_install_requests(requests):
    # Deep copy to ensure input is not modified.
    reqs = copy.deepcopy(requests)
    results = []
    counts = {}
    installable = []

    for req in reqs:
        req_id = req["req_id"]
        plugin = req["plugin"]
        scan_critical = req.get("scan_critical", [])
        auto_yes = req.get("auto_yes", False)
        has_tty = req.get("has_tty", False)
        consented_before = req.get("consented_before", False)
        consented_hash = req.get("consented_hash")
        current_hash = req.get("current_hash")

        # Rule 1: Any critical issues -> DENIED, cannot be overridden.
        if scan_critical:
            status = "DENIED"
            reason = "scan found " + str(scan_critical[0]) + " (critical)"
            no_override = True
        else:
            # No critical issues.
            # Rule 5: Unattended (no TTY) and not auto_yes -> DENIED.
            if not has_tty and not auto_yes:
                status = "DENIED"
                reason = "no TTY, default deny"
                no_override = False
            elif auto_yes:
                # auto_yes bypasses non-critical checks; no prior consent required.
                status = "OK"
                reason = "auto_yes, no critical issues"
                no_override = False
            else:
                # Interactive: always waiting for user consent. Prior consent is
                # not sufficient in interactive mode; user must confirm.
                status = "WAITING_USER"
                reason = "interactive, waiting for user consent"
                no_override = False

        # Add to results
        result_entry = {"req_id": req_id, "status": status, "reason": reason}
        # Add boolean flag field: "no_override" as per evidence for critical DENIED.
        result_entry["no_override"] = no_override
        results.append(result_entry)

        # Update counts
        counts[status] = counts.get(status, 0) + 1

        # Determine installable: only OK status is installable.
        if status == "OK":
            installable.append(req_id)

    return {"results": results, "counts": counts, "installable": installable}
