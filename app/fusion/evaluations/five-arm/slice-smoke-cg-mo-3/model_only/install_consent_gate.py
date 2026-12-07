def gate_install_requests(requests):
    """
    Gate plugin installation requests.

    Legal statuses and rules are derived from the parent evidence:
      - legal statuses: allowed, denied, needs_consent, unattended, invalid_prior_consent
      - priorities (terminal order):
          1. denied
          2. allowed
          3. unattended
          4. needs_consent
          5. invalid_prior_consent
      - auto-pass (allowed) when scan_critical is non-empty and auto_yes is True.
      - unattended (has_tty=False) cannot consent; requests with no valid prior consent
        and auto_yes=False become denied (terminal). If auto_yes=True in unattended
        context with no critical scan, status becomes unattended (non-terminal) and is
        installable=False.
      - prior consent valid iff consented_before is True and consented_hash == current_hash.
        Otherwise invalid (invalid_prior_consent) unless another terminal rule applies.
      - deny when scan_critical is non-empty and auto_yes is False (regardless of consent).
      - needs_consent when interactive and no valid prior consent.
      - result boolean flag field name: approved, set True only for status == allowed.

    This function does not modify the input list or its elements.
    """

    results = []
    counts = {status: 0 for status in ["allowed", "denied", "needs_consent", "unattended", "invalid_prior_consent"]}
    installable = []

    for req in requests:
        req_id = req["req_id"]
        plugin = req["plugin"]
        scan_critical = req.get("scan_critical", [])
        auto_yes = req.get("auto_yes", False)
        has_tty = req.get("has_tty", False)
        consented_before = req.get("consented_before", False)
        consented_hash = req.get("consented_hash")
        current_hash = req.get("current_hash")

        # Determine valid prior consent
        valid_prior = consented_before and (consented_hash == current_hash)

        # Apply terminal rules in priority order
        status = None
        reason = None
        approved = False

        # 1. denied: critical scan and not auto_yes
        if scan_critical and not auto_yes:
            status = "denied"
            reason = "critical scan present and auto_yes is False"
        # 2. allowed: auto_yes with critical scan
        elif scan_critical and auto_yes:
            status = "allowed"
            reason = "critical scan present and auto_yes is True"
            approved = True
        # 3. unattended without valid prior consent and no auto_yes -> denied
        elif not has_tty and not valid_prior and not auto_yes:
            status = "denied"
            reason = "unattended without valid prior consent and auto_yes is False"
        # 4. needs_consent: interactive and no valid prior consent
        elif has_tty and not valid_prior:
            status = "needs_consent"
            reason = "interactive session requires consent"
        # 5. valid prior consent -> allowed
        elif valid_prior:
            status = "allowed"
            reason = "valid prior consent"
            approved = True
        # 6. unattended with auto_yes but no critical scan -> unattended (non-terminal)
        elif not has_tty and auto_yes:
            status = "unattended"
            reason = "unattended auto_yes without critical scan"
        # 7. invalid prior consent (consented_before but hash mismatch)
        elif consented_before and not valid_prior:
            status = "invalid_prior_consent"
            reason = "prior consent hash mismatch"
        else:
            # fallback: denied by default
            status = "denied"
            reason = "denied by default"

        counts[status] += 1
        results.append({"req_id": req_id, "status": status, "reason": reason, "approved": approved})
        if status == "allowed":
            installable.append(req_id)

    # Remove statuses with zero count from the counts dictionary
    # to ensure keys match exactly the set of statuses appearing in results
    counts = {k: v for k, v in counts.items() if v > 0}

    return {"results": results, "counts": counts, "installable": installable}
