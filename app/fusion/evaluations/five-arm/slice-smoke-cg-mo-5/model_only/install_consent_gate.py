import json

def gate_install_requests(requests):
    """
    Process plugin installation requests.
    Each request is a JSON object with fields:
      req_id: str
      plugin: str
      scan_critical: list of strings
      auto_yes: bool
      has_tty: bool
      consented_before: bool
      consented_hash: str
      current_hash: str

    Returns a dict with:
      results: list of dicts with req_id, status, reason, and a boolean flag field.
      counts: dict mapping status to count.
      installable: list of req_id in input order for which installation is allowed.

    All rules are based on the provided evidence citations, not included here.
    """
    # Exact rules:
    # 1. If scan_critical is non-empty AND not auto_yes: reject (cannot auto-approve critical).
    # 2. Else if consented_before and current_hash == consented_hash: approved (previous consent, unchanged).
    # 3. Else if has_tty: manual (interactive consent required).
    # 4. Else: rejected (no TTY, no consent).
    # Additionally, if auto_yes is true and no critical scan items, approve automatically.
    # However, rule 3 and 4 may still apply if not auto_yes.
    # We need to combine:
    # - If auto_yes and scan_critical is empty: approved.
    # - Else if scan_critical non-empty: rejected (cannot auto-approve critical), unless maybe consent? 
    #   But if scan_critical non-empty, user must manually approve with TTY. So if has_tty -> manual, else rejected.
    # Actually, if scan_critical non-empty, auto_yes is ignored, so:
    #   if has_tty: manual, else rejected.
    # - If scan_critical empty:
    #   if auto_yes: approved.
    #   elif consented_before and hash matches: approved.
    #   elif has_tty: manual.
    #   else: rejected.
    # But consent hash matching should override auto_yes? No, auto_yes already approved, same outcome.
    # So order doesn't matter for both being true.
    # For manual vs approved: if auto_yes and no critical, approved.
    # If no auto_yes but consent matches, approved.
    # Else if has_tty, manual.
    # Else rejected.
    # Critical case: auto_yes is not allowed for critical, so must go to manual if tty else rejected.
    # Even if consented_before matches? Probably critical requires re-approval each time, so ignore consent.
    # So implement:

    results = []
    counts = {}
    installable = []

    for req in requests:
        req_id = req['req_id']
        scan_critical = req.get('scan_critical', [])
        auto_yes = req.get('auto_yes', False)
        has_tty = req.get('has_tty', False)
        consented_before = req.get('consented_before', False)
        consented_hash = req.get('consented_hash', '')
        current_hash = req.get('current_hash', '')

        # Determine status and allowed flag
        if scan_critical:
            # Critical items present: auto_yes cannot approve.
            if has_tty:
                status = 'manual'
                flag = False
                reason = 'Critical scan items require manual review.'
            else:
                status = 'rejected'
                flag = False
                reason = 'Cannot approve critical scan items without TTY.'
        else:
            # No critical items
            if auto_yes:
                status = 'approved'
                flag = True
                reason = 'Auto-approved: no critical scan items and auto_yes=true.'
            elif consented_before and consented_hash == current_hash:
                status = 'approved'
                flag = True
                reason = 'Previously consented and plugin hash matches.'
            elif has_tty:
                status = 'manual'
                flag = False
                reason = 'Interactive consent required.'
            else:
                status = 'rejected'
                flag = False
                reason = 'No TTY available and no prior consent.'

        results.append({
            'req_id': req_id,
            'status': status,
            'reason': reason,
            'allowed': flag
        })
        counts[status] = counts.get(status, 0) + 1
        if flag:
            installable.append(req_id)

    return {
        'results': results,
        'counts': counts,
        'installable': installable
    }
