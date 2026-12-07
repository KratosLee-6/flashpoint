import hashlib

# Return True if evidence_source is a non-empty string.
def _is_supported_evidence_source(source):
    return isinstance(source, str) and source.strip() != ''

# Compute expected SHA-256 hash for a VERIFIED event.
def _compute_hash(event):
    pack_id = event.get('pack_id')
    terminal_id = event.get('terminal_id')
    owner = event.get('owner')
    payload = event.get('payload')
    data = f'{str(pack_id)}\0{str(terminal_id)}\0{str(owner)}\0{repr(payload)}'
    return hashlib.sha256(data.encode('utf-8')).hexdigest()

# Evaluate signal audit events and return rankable/blocked classification.
def evaluate_events(events):
    rankable_events = []
    blocked_count = 0
    blocked_details = []

    for idx, event in enumerate(events):
        if not isinstance(event, dict):
            blocked_count += 1
            blocked_details.append({
                'index': idx,
                'pack_id': None,
                'reason': 'invalid_event'
            })
            continue

        claim = event.get('claim')
        evidence_source = event.get('evidence_source')
        payload_hash = event.get('payload_hash')

        if claim != 'VERIFIED':
            blocked_count += 1
            reason = 'unverified' if claim == 'UNVERIFIED' else f'unsupported_claim:{claim}'
            blocked_details.append({
                'index': idx,
                'pack_id': event.get('pack_id'),
                'reason': reason
            })
            continue

        if not _is_supported_evidence_source(evidence_source):
            blocked_count += 1
            blocked_details.append({
                'index': idx,
                'pack_id': event.get('pack_id'),
                'reason': 'unsupported_evidence_source'
            })
            continue

        if payload_hash is None or payload_hash == '':
            blocked_count += 1
            blocked_details.append({
                'index': idx,
                'pack_id': event.get('pack_id'),
                'reason': 'missing_payload_hash'
            })
            continue

        try:
            expected_hash = _compute_hash(event)
        except Exception as exc:
            blocked_count += 1
            blocked_details.append({
                'index': idx,
                'pack_id': event.get('pack_id'),
                'reason': f'hash_computation_error:{exc}'
            })
            continue

        if payload_hash != expected_hash:
            blocked_count += 1
            blocked_details.append({
                'index': idx,
                'pack_id': event.get('pack_id'),
                'reason': 'payload_hash_mismatch'
            })
            continue

        rankable_events.append(event)

    audit_summary = {
        'total': len(events),
        'rankable': len(rankable_events),
        'blocked': blocked_count,
        'blocked_details': blocked_details,
        'unverified_signals': [
            detail for detail in blocked_details
            if detail['reason'] in ('unverified', 'unsupported_claim:UNVERIFIED')
        ],
        'note': 'Only VERIFIED events with supported evidence source and matching payload hash are rankable.'
    }

    return {
        'rankable_count': len(rankable_events),
        'blocked_count': blocked_count,
        'rankable_events': rankable_events,
        'audit_summary': audit_summary
    }


if __name__ == '__main__':
    # Quick self-test with sample data
    import json
    sample_payload = {'k': 'v'}
    sample_hash = hashlib.sha256(('p1\0t1\0o1\0' + repr(sample_payload)).encode('utf-8')).hexdigest()
    sample_events = [
        {
            'pack_id': 'p1',
            'terminal_id': 't1',
            'owner': 'o1',
            'claim': 'VERIFIED',
            'evidence_source': 'trusted',
            'payload_hash': sample_hash,
            'payload': sample_payload
        },
        {
            'pack_id': 'p2',
            'terminal_id': 't2',
            'owner': 'o2',
            'claim': 'VERIFIED',
            'evidence_source': 'trusted',
            'payload_hash': None,
            'payload': 'data'
        },
        {
            'pack_id': 'p3',
            'terminal_id': 't3',
            'owner': 'o3',
            'claim': 'VERIFIED',
            'evidence_source': 'trusted',
            'payload_hash': 'badhash',
            'payload': 'data'
        },
        {
            'pack_id': 'p4',
            'terminal_id': 't4',
            'owner': 'o4',
            'claim': 'UNVERIFIED',
            'evidence_source': 'trusted',
            'payload_hash': 'somehash',
            'payload': 'data'
        }
    ]
    result = evaluate_events(sample_events)
    print(json.dumps(result, indent=2))
