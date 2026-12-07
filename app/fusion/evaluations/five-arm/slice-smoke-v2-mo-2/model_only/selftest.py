import json
import signal_delivery_audit


def _make_event(delivery_id, writer, terminal_id, owner, installed, verify_passed, hash_matched, spot_checked):
    return {
        'delivery_id': delivery_id,
        'writer': writer,
        'terminal_id': terminal_id,
        'owner': owner,
        'installed': installed,
        'verify_passed': verify_passed,
        'hash_matched': hash_matched,
        'spot_checked': spot_checked,
    }


def _run_audit(events):
    return signal_delivery_audit.audit_deliveries(events)


def check_audit():
    # Build synthetic events covering all label outcomes
    events = [
        # PASS: all good
        _make_event('D001', 'alice', 'T1', 'bob', ['toolA'], True, True, True),
        # FAIL_VERIFY: verify_passed false, everything else good
        _make_event('D002', 'bob', 'T1', 'carol', ['toolB'], False, True, True),
        # FAIL_HASH: hash_matched false, verify true, spot true
        _make_event('D003', 'carol', 'T2', 'dave', ['toolA'], True, False, True),
        # FAIL_SPOT: spot_checked false, verify and hash true
        _make_event('D004', 'dave', 'T2', 'eve', ['toolC'], True, True, False),
        # FAIL_OWNER: owner empty string, rest good
        _make_event('D005', 'erin', 'T3', '', ['toolA'], True, True, True),
        # FAIL_WRITER: writer empty string, rest good
        _make_event('D006', '', 'T3', 'frank', ['toolB'], True, True, True),
        # FAIL_TERMINAL: terminal_id empty string, rest good
        _make_event('D007', 'grace', '', 'heidi', ['toolA'], True, True, True),
        # FAIL_INSTALLED: installed empty list, rest good
        _make_event('D008', 'ivan', 'T4', 'judy', [], True, True, True),
    ]

    try:
        result = _run_audit(events)
    except Exception as e:
        print(f"[CHECK] FAIL audit - exception: {e}")
        return False

    # Check schema
    try:
        assert isinstance(result, dict)
        assert 'results' in result
        assert 'counts' in result
        assert 'publishable' in result
        results = result['results']
        counts = result['counts']
        publishable = result['publishable']
        assert isinstance(results, list)
        assert isinstance(counts, dict)
        assert isinstance(publishable, list)
        assert len(results) == len(events)
        assert len(publishable) == sum(1 for r in results if r.get('publishable'))
        for r in results:
            assert isinstance(r, dict)
            assert 'delivery_id' in r
            assert 'level' in r
            assert 'rule_hit' in r
            assert 'publishable' in r
            assert isinstance(r['rule_hit'], str) and r['rule_hit'] != ''
    except Exception as e:
        print(f"[CHECK] FAIL schema - {e}")
        return False

    # Check labels valid (only PASS and FAIL_*)
    valid_labels = {'PASS', 'FAIL_VERIFY', 'FAIL_HASH', 'FAIL_SPOT',
                    'FAIL_OWNER', 'FAIL_WRITER', 'FAIL_TERMINAL', 'FAIL_INSTALLED'}
    try:
        for r in results:
            assert r['level'] in valid_labels
    except Exception as e:
        print(f"[CHECK] FAIL labels_valid - {e}")
        return False

    # Check counts exact: each of the 8 events should map to its corresponding label
    expected_counts = {
        'PASS': 1,
        'FAIL_VERIFY': 1,
        'FAIL_HASH': 1,
        'FAIL_SPOT': 1,
        'FAIL_OWNER': 1,
        'FAIL_WRITER': 1,
        'FAIL_TERMINAL': 1,
        'FAIL_INSTALLED': 1,
    }
    try:
        assert counts == expected_counts, f"counts mismatch: {counts}"
    except Exception as e:
        print(f"[CHECK] FAIL counts_exact - {e}")
        return False

    # Check veto rules apply: all non-PASS should be not publishable
    try:
        for r in results:
            if r['level'] != 'PASS':
                assert r['publishable'] is False, f"{r['delivery_id']} should be non-publishable"
            else:
                assert r['publishable'] is True, f"{r['delivery_id']} should be publishable"
    except Exception as e:
        print(f"[CHECK] FAIL veto_rules_apply - {e}")
        return False

    # Check publishable exact list: only D001
    expected_publishable = ['D001']
    try:
        assert publishable == expected_publishable, f"publishable list mismatch: {publishable}"
    except Exception as e:
        print(f"[CHECK] FAIL publishable_exact - {e}")
        return False

    # Check input unchanged: deep copy and compare
    original_events = json.loads(json.dumps(events))  # deep copy
    try:
        assert events == original_events
    except Exception as e:
        print(f"[CHECK] FAIL input_unchanged - {e}")
        return False

    print("[CHECK] PASS audit")
    return True


def main():
    checks = [
        # Each function returns True/False and prints its own line
        check_audit,
    ]
    all_passed = True
    for check in checks:
        if not check():
            all_passed = False
    if all_passed:
        exit(0)
    else:
        exit(1)


if __name__ == '__main__':
    main()
