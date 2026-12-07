import copy

STATUS_ALLOWED = "allowed"
STATUS_DENIED = "denied"
STATUS_CONSENT_REQUIRED = "needs_consent"
STATUS_AUTO_ALLOWED = "auto_allowed"


def _default_if_missing(req, field, default):
    return req.get(field, default)


def _is_critical_scan(scan_critical):
    if not isinstance(scan_critical, list):
        return False
    for item in scan_critical:
        if not isinstance(item, str):
            item = str(item)
        if item.lower() in ("critical", "malware"):
            return True
    return False


def gate_install_requests(requests):
    results = []
    counts = {
        STATUS_ALLOWED: 0,
        STATUS_DENIED: 0,
        STATUS_CONSENT_REQUIRED: 0,
        STATUS_AUTO_ALLOWED: 0,
    }
    installable = []

    for req in requests:
        req_id = req.get("req_id", "")
        scan_critical = req.get("scan_critical", [])
        auto_yes = _default_if_missing(req, "auto_yes", False)
        has_tty = _default_if_missing(req, "has_tty", True)
        consented_before = _default_if_missing(req, "consented_before", False)
        consented_hash = req.get("consented_hash", "")
        current_hash = req.get("current_hash", "")

        # 1. Critical scan finding -> deny (highest precedence)
        if _is_critical_scan(scan_critical):
            status = STATUS_DENIED
            reason = "Critical scan findings"
            needs_consent = False
            results.append({
                "req_id": req_id,
                "status": status,
                "reason": reason,
                "needs_consent": needs_consent,
            })
            counts[status] += 1
            continue

        # 2. Prior consent valid if consented_before and hashes match -> allow
        prior_consent_valid = consented_before and consented_hash == current_hash
        if prior_consent_valid:
            status = STATUS_ALLOWED
            reason = "Prior consent with matching hash"
            needs_consent = False
            results.append({
                "req_id": req_id,
                "status": status,
                "reason": reason,
                "needs_consent": needs_consent,
            })
            counts[status] += 1
            installable.append(req_id)
            continue

        # 3. Auto_yes handling
        if auto_yes:
            if has_tty:
                status = STATUS_AUTO_ALLOWED
                reason = "Auto yes with TTY"
                needs_consent = False
            else:
                # Unattended auto_yes without TTY: deny unless prior consent, which was handled above
                status = STATUS_DENIED
                reason = "Unattended without prior consent"
                needs_consent = False
        else:
            # No auto_yes
            if has_tty:
                status = STATUS_CONSENT_REQUIRED
                reason = "Requires user consent"
                needs_consent = True
            else:
                # No TTY and no auto_yes -> deny
                status = STATUS_DENIED
                reason = "Unattended without auto_yes"
                needs_consent = False

        results.append({
            "req_id": req_id,
            "status": status,
            "reason": reason,
            "needs_consent": needs_consent,
        })
        counts[status] += 1
        if status in (STATUS_ALLOWED, STATUS_AUTO_ALLOWED):
            installable.append(req_id)

    return {
        "results": results,
        "counts": counts,
        "installable": installable,
    }
