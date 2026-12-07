import json

def gate_install_requests(requests):
    """
    Gate a list of plugin installation requests.

    Each request is a dict with keys:
        req_id: str
        plugin: str
        scan_critical: list of str
        auto_yes: bool
        has_tty: bool
        consented_before: bool
        consented_hash: str
        current_hash: str

    Returns a dict with keys:
        results: list of dicts with keys req_id, status, reason, and a boolean flag
        counts: dict mapping status string to count
        installable: list of plugin names in input order for which installation is allowed

    Legal statuses: 'ALLOW', 'DENY', 'ASK', 'AUTO_ALLOW'
    """

    STATUS_ALLOW = "ALLOW"
    STATUS_DENY = "DENY"
    STATUS_ASK = "ASK"
    STATUS_AUTO_ALLOW = "AUTO_ALLOW"
    LEGAL_STATUSES = [STATUS_ALLOW, STATUS_DENY, STATUS_ASK, STATUS_AUTO_ALLOW]

    FLAG_FIELD = "is_auto"

    results = []
    counts = {status: 0 for status in LEGAL_STATUSES}
    installable = []

    for req in requests:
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
        is_auto = False

        # Priority order:
        # 1. If scan_critical non-empty -> AUTO_ALLOW
        # 2. If consented_before and hash matches -> ALLOW
        # 3. If has_tty -> ASK
        # 4. If auto_yes and no critical -> ALLOW
        # 5. else -> DENY (unattended or otherwise)

        if scan_critical:
            status = STATUS_AUTO_ALLOW
            reason = "scan_critical present"
            is_auto = True
        elif consented_before and consented_hash == current_hash:
            status = STATUS_ALLOW
            reason = "prior consent with matching hash"
        elif has_tty:
            status = STATUS_ASK
            reason = "interactive consent required"
        elif auto_yes:
            status = STATUS_ALLOW
            reason = "auto_yes"
            is_auto = True
        else:
            status = STATUS_DENY
            reason = "unattended without prior consent"

        counts[status] += 1
        if status in (STATUS_ALLOW, STATUS_AUTO_ALLOW):
            installable.append(plugin)

        result_entry = {
            "req_id": req_id,
            "status": status,
            "reason": reason,
            FLAG_FIELD: is_auto
        }
        results.append(result_entry)

    return {
        "results": results,
        "counts": counts,
        "installable": installable
    }
