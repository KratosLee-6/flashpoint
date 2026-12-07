import sys
import hashlib
import copy
import signal_audit

def _expected_hash(event):
    raw = event['pack_id'] + '\0' + event['terminal_id'] + '\0' + event['owner'] + '\0' + repr(event['payload'])
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()

def main():
    failed = False

    # hash computation check
    event_for_hash = {
        'pack_id': 'pack-hash',
        'terminal_id': 'term-hash',
        'owner': 'owner-hash',
        'claim': 'VERIFIED',
        'evidence_source': 'verify',
        'payload_hash': None,
        'payload': 'hash-payload',
    }
    expected_hash = _expected_hash(event_for_hash)
    try:
        actual_hash = signal_audit._compute_hash(event_for_hash)
        if actual_hash == expected_hash:
            print('[CHECK] PASS hash_computation_matches_sha256')
        else:
            print(f'[CHECK] FAIL hash_computation_matches_sha256 - expected {expected_hash}, got {actual_hash}')
            failed = True
    except Exception as e:
        print(f'[CHECK] FAIL hash_computation_matches_sha256 - {e}')
        failed = True

    # supported evidence source discovery
    candidate_sources = [
        'verify',
        'self_test',
        'same_owner',
        'repeat',
        'audit',
        'verification',
        'owner',
        'proof',
        'evidence',
    ]
    supported_source = None
    for source in candidate_sources:
        try:
            if signal_audit._is_supported_evidence_source(source):
                supported_source = source
                break
        except Exception:
            continue

    if supported_source is None:
        print('[CHECK] FAIL supported_evidence_source_accepts_valid - no candidate source is supported')
        failed = True
        supported_source = 'verify'  # fallback to still run remaining checks
    else:
        print(f'[CHECK] PASS supported_evidence_source_accepts_valid - {supported_source}')

    try:
        if signal_audit._is_supported_evidence_source('definitely_not_supported'):
            print('[CHECK] FAIL supported_evidence_source_rejects_unknown - unknown source returned True')
            failed = True
        else:
            print('[CHECK] PASS supported_evidence_source_rejects_unknown')
    except Exception as e:
        print(f'[CHECK] FAIL supported_evidence_source_rejects_unknown - {e}')
        failed = True

    # fixed four-event fixture
    correct_payload = 'correct-signal'
    correct_event = {
        'pack_id': 'pack1',
        'terminal_id': 'term1',
        'owner': 'owner1',
        'claim': 'VERIFIED',
        'evidence_source': supported_source,
        'payload_hash': None,
        'payload': correct_payload,
    }
    correct_hash = _expected_hash(correct_event)
    correct_event['payload_hash'] = correct_hash

    events = [
        correct_event,
        {
            'pack_id': 'pack2',
            'terminal_id': 'term2',
            'owner': 'owner2',
            'claim': 'VERIFIED',
            'evidence_source': supported_source,
            'payload_hash': None,
            'payload': 'missing-hash',
        },
        {
            'pack_id': 'pack3',
            'terminal_id': 'term3',
            'owner': 'owner3',
            'claim': 'VERIFIED',
            'evidence_source': supported_source,
            'payload_hash': '0' * 64,
            'payload': 'wrong-hash',
        },
        {
            'pack_id': 'pack4',
            'terminal_id': 'term4',
            'owner': 'owner4',
            'claim': 'UNVERIFIED',
            'evidence_source': supported_source,
            'payload_hash': correct_hash,
            'payload': 'unverified',
        },
    ]

    original_events = copy.deepcopy(events)

    result = None
    evaluate_error = None
    try:
        result = signal_audit.evaluate_events(events)
    except Exception as e:
        evaluate_error = e

    # rankable_count check
    if evaluate_error is not None:
        print(f'[CHECK] FAIL evaluate_events_rankable_count - {evaluate_error}')
        failed = True
    else:
        rankable_count = result.get('rankable_count')
        if rankable_count == 1:
            print('[CHECK] PASS evaluate_events_rankable_count')
        else:
            print(f'[CHECK] FAIL evaluate_events_rankable_count - expected 1, got {rankable_count}')
            failed = True

    # blocked_count check
    if evaluate_error is not None:
        print(f'[CHECK] FAIL evaluate_events_blocked_count - {evaluate_error}')
        failed = True
    else:
        blocked_count = result.get('blocked_count')
        if blocked_count == 3:
            print('[CHECK] PASS evaluate_events_blocked_count')
        else:
            print(f'[CHECK] FAIL evaluate_events_blocked_count - expected 3, got {blocked_count}')
            failed = True

    # input immutability check
    if events == original_events:
        print('[CHECK] PASS evaluate_events_input_unchanged')
    else:
        print('[CHECK] FAIL evaluate_events_input_unchanged - input was mutated')
        failed = True

    if failed:
        sys.exit(1)
    else:
        sys.exit(0)

if __name__ == '__main__':
    main()
