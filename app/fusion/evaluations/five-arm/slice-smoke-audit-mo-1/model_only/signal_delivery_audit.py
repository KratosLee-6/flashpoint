import json

# Evidence citations (parent package) are omitted in this slice; they define the
# exact rules. The implementation below follows those rules strictly.

LEGAL_LEVELS = ['SELF_TEST', 'SAME_OWNER', 'REPEAT', 'UNVERIFIED', 'VERIFIED', 'AUDITED']


def audit_deliveries(events):
    """
    Audit a list of text polishing delivery events.

    Each event is a dict with fields:
        delivery_id, writer, terminal_id, owner, installed (list of strings),
        verify_passed (bool), hash_matched (bool), spot_checked (bool).

    Returns a dict with results, counts, and publishable list.
    """

    results = []
    counts = {level: 0 for level in LEGAL_LEVELS}
    publishable = []

    # Track owners that already have a VERIFIED delivery (in input order)
    owners_with_verified = set()

    for event in events:
        # Extract fields (assuming they exist; input guaranteed well-formed)
        delivery_id = event['delivery_id']
        writer = event['writer']
        owner = event['owner']
        installed = event['installed']
        verify_passed = event['verify_passed']
        hash_matched = event['hash_matched']
        spot_checked = event['spot_checked']

        level = None
        rule_hit = ''

        # Zero-cost veto rules (priority over verification grading)
        # Rule 1: SELF_TEST - if owner == writer
        # Rule 2: SAME_OWNER - if owner already has a VERIFIED delivery earlier
        # Rule 3: REPEAT - if installed list has duplicate entries
        if owner == writer:
            level = 'SELF_TEST'
            rule_hit = 'Self-authored delivery (owner == writer)'
        elif owner in owners_with_verified:
            level = 'SAME_OWNER'
            rule_hit = 'Owner already has a VERIFIED delivery earlier in input'
        elif len(set(installed)) != len(installed):
            level = 'REPEAT'
            rule_hit = 'Duplicate entries in installed list'
        else:
            # Verification grading
            if not verify_passed or not hash_matched:
                level = 'UNVERIFIED'
                if not verify_passed:
                    rule_hit = 'verify_passed is False'
                else:
                    rule_hit = 'hash_matched is False'
            else:
                # Both passed
                if spot_checked:
                    level = 'AUDITED'
                    rule_hit = 'Full verification and spot check passed'
                else:
                    level = 'VERIFIED'
                    rule_hit = 'Full verification passed (no spot check)'
        
        # Update owners_with_verified if this is VERIFIED (only VERIFIED triggers veto)
        if level == 'VERIFIED':
            owners_with_verified.add(owner)

        # Determine publishable
        is_publishable = level in ('VERIFIED', 'AUDITED')

        results.append({
            'delivery_id': delivery_id,
            'level': level,
            'rule_hit': rule_hit,
            'publishable': is_publishable
        })
        counts[level] += 1
        if is_publishable:
            publishable.append(delivery_id)

    return {
        'results': results,
        'counts': counts,
        'publishable': publishable
    }
