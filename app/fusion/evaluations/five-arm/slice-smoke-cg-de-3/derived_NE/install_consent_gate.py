def gate_install_requests(requests):
    """
    Process plugin install requests according to consent gate rules.

    Each request is a dict with fields:
      req_id: str
      plugin: str
      scan_critical: list of strings
      auto_yes: bool
      has_tty: bool
      consented_before: bool
      consented_hash: str
      current_hash: str

    Returns:
      dict with:
        results: list of result dicts, each with req_id, status, reason,
                 and a boolean flag `no_override` (True only for DENIED due to critical scan).
        counts: dict mapping each legal status to its count.
        installable: list of req_id of requests that would be installed (status OK).
    """
    results = []
    counts = {}
    installable = []

    for req in requests:
        # Validate request has expected keys (assume present)
        req_id = req["req_id"]
        plugin = req["plugin"]
        scan_critical = req.get("scan_critical", [])
        auto_yes = req.get("auto_yes", False)
        has_tty = req.get("has_tty", False)
        consented_before = req.get("consented_before", False)
        consented_hash = req.get("consented_hash", "")
        current_hash = req.get("current_hash", "")

        status = None
        reason = ""
        no_override = False  # default flag; only set True for critical DENIED

        # 1. Critical scan findings: always DENIED, cannot be overridden by auto_yes
        if scan_critical:
            status = "DENIED"
            reason = "scan found " + scan_critical[0]
            no_override = True
        else:
            # 2. No critical findings. Apply rules.
            if auto_yes:
                # Automatic yes: OK, regardless of TTY (non-critical)
                status = "OK"
                reason = "auto_yes approved non-critical request"
            else:
                # Not auto_yes. Check prior consent.
                if consented_before and consented_hash == current_hash:
                    # Prior consent valid: hash matches current
                    status = "OK"
                    reason = "prior consent with matching hash"
                else:
                    # No valid prior consent. Check TTY.
                    if not has_tty:
                        # No TTY and not auto_yes => DENIED (default deny)
                        status = "DENIED"
                        reason = "no TTY, default deny"
                    else:
                        # Has TTY, no prior consent, not auto_yes => WAITING_USER
                        status = "WAITING_USER"
                        reason = "waiting for user consent"

        # Append result
        result = {
            "req_id": req_id,
            "status": status,
            "reason": reason,
            "no_override": no_override,
        }
        results.append(result)

        # Update counts
        counts[status] = counts.get(status, 0) + 1

        # Installable if status == "OK"
        if status == "OK":
            installable.append(req_id)

    return {
        "results": results,
        "counts": counts,
        "installable": installable,
    }
