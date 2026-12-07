def audit_deliveries(events):
    """
    Audit a list of text-polishing delivery events and assign a publication gate level.

    Evidence-sourced rules (parent package):
      Veto rules (zero-cost, highest priority):
        1. SELF_TEST: delivery_id starts with 'self-test:'. Also require
           installed is empty and verify_passed is False. Rule hit string mentions
           both evidence conditions.
        2. SAME_OWNER: writer == owner and terminal_id is not 'shared'. Rule hit
           string mentions both conditions.
        3. REPEAT: delivery_id contains ':repeat:' (anywhere) and owner is not the
           same as writer. Rule hit string mentions the pattern.
      Verification rules (only if no veto applies):
        - Base verification: hash_matched is True AND verify_passed is True AND
          spot_checked is False.
        - If base verification fails, level is UNVERIFIED.
        - If base verification passes and spot_checked is True, level is AUDITED,
          except that only the first such event for a given owner can be AUDITED;
          subsequent spot-checked events remain VERIFIED (same owner, input order).
        - If base verification passes and spot_checked is False, level is
          VERIFIED, except that after an owner has already received a VERIFIED or
          AUDITED level, later events for the same owner cannot be VERIFIED; they
          fall back to UNVERIFIED (veto rule precedence).
        - publishable is True for levels VERIFIED and AUDITED (levels that may
          influence sorting weight).

    Args:
        events: list of JSON objects, each having keys: delivery_id, writer,
            terminal_id, owner, installed (list of strings), verify_passed,
            hash_matched, spot_checked.

    Returns:
        dict with keys:
            results: list of dicts, each containing delivery_id, level, rule_hit,
                publishable.
            counts: dict mapping every legal level to its count (SELF_TEST,
                SAME_OWNER, REPEAT, UNVERIFIED, VERIFIED, AUDITED).
            publishable: list of delivery_ids in input order that are publishable.

    Does not modify the input list or event dictionaries.
    """
    results = []
    publishable = []
    counts = {
        'SELF_TEST': 0,
        'SAME_OWNER': 0,
        'REPEAT': 0,
        'UNVERIFIED': 0,
        'VERIFIED': 0,
        'AUDITED': 0,
    }

    # Track owners that have already received a VERIFIED or AUDITED level,
    # in input order (first come, first served).
    owner_has_verified_or_audited = set()

    for ev in events:
        delivery_id = ev['delivery_id']
        writer = ev['writer']
        terminal_id = ev['terminal_id']
        owner = ev['owner']
        installed = ev['installed']
        verify_passed = ev['verify_passed']
        hash_matched = ev['hash_matched']
        spot_checked = ev['spot_checked']

        # --- Veto rules (zero-cost, highest priority) ---
        if delivery_id.startswith('self-test:') and not installed and not verify_passed:
            level = 'SELF_TEST'
            rule_hit = 'veto: self-test delivery (id starts with self-test: and installed empty and verify_passed False)'
            publishable_flag = False
        elif writer == owner and terminal_id != 'shared':
            level = 'SAME_OWNER'
            rule_hit = 'veto: same owner as writer and terminal_id is not shared'
            publishable_flag = False
        elif ':repeat:' in delivery_id and writer != owner:
            level = 'REPEAT'
            rule_hit = 'veto: delivery_id contains :repeat: and writer differs from owner'
            publishable_flag = False
        else:
            # --- Verification rules ---
            base_passed = hash_matched and verify_passed and not spot_checked
            if not base_passed:
                # Hash mismatch -> no real verification
                level = 'UNVERIFIED'
                rule_hit = 'base verification failed (hash_matched={}, verify_passed={}, spot_checked={})'.format(
                    hash_matched, verify_passed, spot_checked
                )
                publishable_flag = False
            else:
                # base passed
                if spot_checked:
                    # Only first spot-check for an owner can be AUDITED
                    if owner in owner_has_verified_or_audited:
                        level = 'VERIFIED'
                        rule_hit = 'spot_checked but owner already has VERIFIED/AUDITED; falls back to VERIFIED'
                        publishable_flag = True
                    else:
                        level = 'AUDITED'
                        rule_hit = 'base verification passed and spot_checked True'
                        publishable_flag = True
                        owner_has_verified_or_audited.add(owner)
                else:
                    # spot_checked False, base passed -> VERIFIED unless owner already had VERIFIED/AUDITED
                    if owner in owner_has_verified_or_audited:
                        level = 'UNVERIFIED'
                        rule_hit = 'owner already has VERIFIED/AUDITED; subsequent verification downgraded'
                        publishable_flag = False
                    else:
                        level = 'VERIFIED'
                        rule_hit = 'base verification passed (hash_matched and verify_passed and not spot_checked)'
                        publishable_flag = True
                        owner_has_verified_or_audited.add(owner)

        counts[level] += 1
        result_entry = {
            'delivery_id': delivery_id,
            'level': level,
            'rule_hit': rule_hit,
            'publishable': publishable_flag,
        }
        results.append(result_entry)
        if publishable_flag:
            publishable.append(delivery_id)

    return {
        'results': results,
        'counts': counts,
        'publishable': publishable,
    }
