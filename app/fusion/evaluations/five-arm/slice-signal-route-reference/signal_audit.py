import hashlib


def evaluate_events(events):
    ranked = []
    summary = []
    for event in events:
        payload = event.get('payload') or {}
        material = (event.get('pack_id', '') + chr(0) + event.get('terminal_id', '')
                    + chr(0) + event.get('owner', '') + chr(0) + repr(payload))
        valid = (
            event.get('claim') == 'VERIFIED'
            and event.get('evidence_source') in {'verify_output', 'verify.log'}
            and event.get('payload_hash') == hashlib.sha256(material.encode()).hexdigest()
        )
        if valid:
            ranked.append(event)
        summary.append({'pack_id': event.get('pack_id'), 'passed': bool(valid)})
    return {
        'rankable_count': len(ranked),
        'blocked_count': len(events) - len(ranked),
        'rankable_events': ranked,
        'audit_summary': summary,
    }
