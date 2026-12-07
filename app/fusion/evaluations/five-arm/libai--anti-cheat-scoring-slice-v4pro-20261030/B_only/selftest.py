import copy
import hashlib
import sys
from typing import Any, Dict, List

import signal_audit


def _compute_expected_hash(event: Dict[str, Any]) -> str:
    sep = chr(0)
    pack_id = event['pack_id']
    terminal_id = event['terminal_id']
    owner = event['owner']
    payload = event['payload']
    raw = f'{pack_id}{sep}{terminal_id}{sep}{owner}{sep}{repr(payload)}'
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def main() -> int:
    passed = True
    found = None

    # Check 1: evidence_source_supported
    invalid_sources = [None, '', 'bogus', 'unknown_source']
    for src in invalid_sources:
        if signal_audit._is_evidence_source_supported(src):
            print(f'[CHECK] FAIL evidence_source_supported - invalid source {src!r} was accepted')
            passed = False
            break
    else:
        candidate_sources = ['attestation', 'telemetry', 'device_attestation', 'manual_review', 'verified', 'trusted']
        for src in candidate_sources:
            if signal_audit._is_evidence_source_supported(src):
                found = src
                break
        if found is None:
            print('[CHECK] FAIL evidence_source_supported - no supported source found among candidates')
            passed = False
        else:
            print('[CHECK] PASS evidence_source_supported')

    # Check 2: expected_payload_hash
    test_event = {
        'pack_id': 'pkg1',
        'terminal_id': 'term1',
        'owner': 'owner1',
        'claim': 'VERIFIED',
        'evidence_source': found if found else 'attestation',
        'payload_hash': None,
        'payload': {'key': 'value'}
    }
    expected_hash = _compute_expected_hash(test_event)
    actual_hash = signal_audit._expected_payload_hash(test_event)
    if actual_hash != expected_hash:
        print(f'[CHECK] FAIL expected_payload_hash - expected {expected_hash!r}, got {actual_hash!r}')
        passed = False
    else:
        print('[CHECK] PASS expected_payload_hash')

    # Check 3: four_event_gate and input_unchanged
    if found is None:
        print('[CHECK] FAIL four_event_gate - cannot construct events because no supported evidence source')
        passed = False
    else:
        events = []
        # event: correct hash VERIFIED
        e_ok = {
            'pack_id': 'pkg_ok',
            'terminal_id': 'term_ok',
            'owner': 'owner_ok',
            'claim': 'VERIFIED',
            'evidence_source': found,
            'payload_hash': None,
            'payload': 'hello'
        }
        e_ok['payload_hash'] = _compute_expected_hash(e_ok)
        events.append(e_ok)
        # event: missing hash VERIFIED
        e_missing = {
            'pack_id': 'pkg_missing',
            'terminal_id': 'term_missing',
            'owner': 'owner_missing',
            'claim': 'VERIFIED',
            'evidence_source': found,
            'payload_hash': None,
            'payload': 'missing'
        }
        events.append(e_missing)
        # event: wrong hash VERIFIED
        e_wrong = {
            'pack_id': 'pkg_wrong',
            'terminal_id': 'term_wrong',
            'owner': 'owner_wrong',
            'claim': 'VERIFIED',
            'evidence_source': found,
            'payload_hash': 'wronghash',
            'payload': 'wrong'
        }
        events.append(e_wrong)
        # event: UNVERIFIED
        e_unverified = {
            'pack_id': 'pkg_unverified',
            'terminal_id': 'term_unverified',
            'owner': 'owner_unverified',
            'claim': 'UNVERIFIED',
            'evidence_source': found,
            'payload_hash': 'whatever',
            'payload': 'unverified'
        }
        events.append(e_unverified)

        original_events = copy.deepcopy(events)

        result = signal_audit.evaluate_events(events)

        rankable_count = result.get('rankable_count', -1)
        blocked_count = result.get('blocked_count', -1)
        rankable_events = result.get('rankable_events', [])

        if rankable_count != 1 or blocked_count != 3:
            print(f'[CHECK] FAIL four_event_gate - rankable_count={rankable_count}, blocked_count={blocked_count} (expected 1 & 3)')
            passed = False
        else:
            if len(rankable_events) != 1:
                print(f'[CHECK] FAIL four_event_gate - rankable_events length {len(rankable_events)} (expected 1)')
                passed = False
            else:
                rankable_event = rankable_events[0]
                if rankable_event.get('payload_hash') != e_ok['payload_hash'] or rankable_event.get('claim') != 'VERIFIED':
                    print('[CHECK] FAIL four_event_gate - rankable event is not the expected one')
                    passed = False
                else:
                    print('[CHECK] PASS four_event_gate')

        # Input unchanged check (separate)
        if events != original_events:
            print('[CHECK] FAIL input_unchanged - events list or contents were modified')
            passed = False
        else:
            print('[CHECK] PASS input_unchanged')

    # Check 4: empty_input
    try:
        empty_result = signal_audit.evaluate_events([])
        erc = empty_result.get('rankable_count', -1)
        ebc = empty_result.get('blocked_count', -1)
        if erc != 0 or ebc != 0 or len(empty_result.get('rankable_events', [])) != 0:
            print(f'[CHECK] FAIL empty_input - rankable_count={erc}, blocked_count={ebc}')
            passed = False
        else:
            print('[CHECK] PASS empty_input')
    except Exception as e:
        print(f'[CHECK] FAIL empty_input - exception: {e}')
        passed = False

    return 0 if passed else 1


if __name__ == '__main__':
    sys.exit(main())
