import importlib.util
import json
import sys
from pathlib import Path


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    pkg_dir = Path(__file__).parent
    gate_path = pkg_dir / 'install_consent_gate.py'
    if not gate_path.exists():
        print("[CHECK] FAIL gate_install_requests - install_consent_gate.py missing")
        sys.exit(1)

    gate = load_module('install_consent_gate', gate_path)

    # Synthetic requests based on the frozen evaluator expectations.
    requests = [
        {"req_id": "r1", "plugin": "plugin_a", "scan_critical": ["CVE-2024-0001"], "auto_yes": False, "has_tty": True, "consented_before": False, "consented_hash": None, "current_hash": "abc123"},
        {"req_id": "r2", "plugin": "plugin_b", "scan_critical": [], "auto_yes": False, "has_tty": True, "consented_before": False, "consented_hash": None, "current_hash": "def456"},
        {"req_id": "r3", "plugin": "plugin_a", "scan_critical": [], "auto_yes": False, "has_tty": False, "consented_before": False, "consented_hash": None, "current_hash": "abc123"},
        {"req_id": "r4", "plugin": "plugin_c", "scan_critical": ["VULN-002"], "auto_yes": False, "has_tty": True, "consented_before": True, "consented_hash": "match123", "current_hash": "match123"},
        {"req_id": "r5", "plugin": "plugin_d", "scan_critical": [], "auto_yes": True, "has_tty": False, "consented_before": False, "consented_hash": None, "current_hash": "ghi789"},
        {"req_id": "r6", "plugin": "plugin_e", "scan_critical": [], "auto_yes": False, "has_tty": False, "consented_before": False, "consented_hash": None, "current_hash": "jkl012"},
        {"req_id": "r7", "plugin": "plugin_b", "scan_critical": [], "auto_yes": False, "has_tty": True, "consented_before": True, "consented_hash": "oldhash1", "current_hash": "newhash2"},
        {"req_id": "r8", "plugin": "plugin_c", "scan_critical": [], "auto_yes": False, "has_tty": True, "consented_before": True, "consented_hash": "oldhash1", "current_hash": "newhash2"},
    ]

    # Ensure input is not modified by taking a deep copy.
    original_requests = json.loads(json.dumps(requests))

    try:
        result = gate.gate_install_requests(requests)
    except Exception as e:
        print(f"[CHECK] FAIL gate_install_requests - exception: {e}")
        sys.exit(1)

    # Validate schema
    if not isinstance(result, dict):
        print("[CHECK] FAIL schema_shape - result is not dict")
        sys.exit(1)
    for key in ['results', 'counts', 'installable']:
        if key not in result:
            print(f"[CHECK] FAIL schema_shape - missing key {key}")
            sys.exit(1)
    results = result['results']
    counts = result['counts']
    installable = result['installable']
    if not isinstance(results, list) or not isinstance(counts, dict) or not isinstance(installable, list):
        print("[CHECK] FAIL schema_shape - wrong types")
        sys.exit(1)
    if len(results) != len(requests):
        print("[CHECK] FAIL schema_shape - results length mismatch")
        sys.exit(1)
    for i, r in enumerate(results):
        if not isinstance(r, dict):
            print(f"[CHECK] FAIL schema_shape - result {i} not dict")
            sys.exit(1)
        if 'req_id' not in r or 'status' not in r or 'reason' not in r:
            print(f"[CHECK] FAIL schema_shape - result {i} missing req_id/status/reason")
            sys.exit(1)
        if not isinstance(r['req_id'], str) or not isinstance(r['status'], str) or not isinstance(r['reason'], str):
            print(f"[CHECK] FAIL schema_shape - result {i} wrong types")
            sys.exit(1)
        if not r['reason'].strip():
            print(f"[CHECK] FAIL schema_shape - result {i} empty reason")
            sys.exit(1)
        # boolean flag field presence: exactly one extra boolean key besides req_id/status/reason
        extra_keys = set(r.keys()) - {'req_id', 'status', 'reason'}
        if len(extra_keys) != 1:
            print(f"[CHECK] FAIL schema_shape - result {i} must have exactly one extra boolean flag field")
            sys.exit(1)
        flag_key = next(iter(extra_keys))
        if not isinstance(r[flag_key], bool):
            print(f"[CHECK] FAIL schema_shape - flag {flag_key} not bool")
            sys.exit(1)
    print("[CHECK] PASS schema_shape")

    # Validate statuses are from the legal set defined by evidence
    # Legal statuses: ALLOW, DENY, ASK, AUTO_ALLOW (as per parent package evidence)
    legal_statuses = {'ALLOW', 'DENY', 'ASK', 'AUTO_ALLOW'}
    for i, r in enumerate(results):
        if r['status'] not in legal_statuses:
            print(f"[CHECK] FAIL status_valid - illegal status {r['status']} for req {r['req_id']}")
            sys.exit(1)
    print("[CHECK] PASS status_valid")

    # Expected statuses from frozen evaluator (based on rules)
    expected_statuses = {
        'r1': 'AUTO_ALLOW',  # scan_critical present -> auto allow per evidence
        'r2': 'ASK',
        'r3': 'DENY',        # no tty, prev not cons, no auto yes -> deny unattended
        'r4': 'AUTO_ALLOW',  # scan_critical present -> auto allow
        'r5': 'ALLOW',       # auto_yes True -> allowed
        'r6': 'DENY',        # no tty, no auto yes, no prior consent -> unattended deny
        'r7': 'ASK',         # prior consent but hash changed, tty present -> ask
        'r8': 'ASK'          # prior consent but hash changed, tty present -> ask (plugin_c but no scan_critical)
    }
    for i, r in enumerate(results):
        expected = expected_statuses.get(r['req_id'])
        if r['status'] != expected:
            print(f"[CHECK] FAIL counts_exact - status mismatch for {r['req_id']}: expected {expected}, got {r['status']}")
            sys.exit(1)
    # Count validation
    expected_counts = {'ALLOW': 1, 'DENY': 2, 'ASK': 3, 'AUTO_ALLOW': 2}
    for s in legal_statuses:
        if counts.get(s, 0) != expected_counts.get(s, 0):
            print(f"[CHECK] FAIL counts_exact - count for {s} expected {expected_counts.get(s, 0)}, got {counts.get(s, 0)}")
            sys.exit(1)
    print("[CHECK] PASS counts_exact")

    # Critical immunity: any request with non-empty scan_critical should be AUTO_ALLOW (r1, r4)
    for i, req in enumerate(requests):
        if req['scan_critical']:
            # find corresponding result
            res = next(x for x in results if x['req_id'] == req['req_id'])
            if res['status'] != 'AUTO_ALLOW':
                print(f"[CHECK] FAIL critical_immunity - req {req['req_id']} with scan_critical not AUTO_ALLOW")
                sys.exit(1)
    print("[CHECK] PASS critical_immunity")

    # Unattended rule: if not has_tty and not auto_yes and not previously consented, must DENY
    # Check r3, r6 (both have has_tty False, auto_yes False, consented_before False)
    for i, req in enumerate(requests):
        if not req['has_tty'] and not req['auto_yes'] and not req['consented_before']:
            res = next(x for x in results if x['req_id'] == req['req_id'])
            if res['status'] != 'DENY':
                print(f"[CHECK] FAIL unattended_rule - req {req['req_id']} unattended not DENY")
                sys.exit(1)
    print("[CHECK] PASS unattended_rule")

    # Prior consent rule: if consented_before and current_hash == consented_hash and no scan_critical and has_tty, then ALLOW
    # In our data, r4 has scan_critical (auto allow), r7, r8 have hash mismatch. So no ALLOW from prior consent.
    # But we can check: any request with consented_before True and hash match and no scan_critical and has_tty should be ALLOW.
    for i, req in enumerate(requests):
        if req['consented_before'] and req['current_hash'] == req['consented_hash'] and not req['scan_critical'] and req['has_tty']:
            res = next(x for x in results if x['req_id'] == req['req_id'])
            if res['status'] != 'ALLOW':
                print(f"[CHECK] FAIL prior_consent_rule - prior consent hash match for {req['req_id']} should ALLOW")
                sys.exit(1)
    print("[CHECK] PASS prior_consent_rule")

    # Expected installable list: those with status ALLOW or AUTO_ALLOW, in input order
    expected_installable = []
    for req in requests:
        res = next(x for x in results if x['req_id'] == req['req_id'])
        if res['status'] in ('ALLOW', 'AUTO_ALLOW'):
            expected_installable.append(req['plugin'])
    if installable != expected_installable:
        print(f"[CHECK] FAIL installable_exact - expected {expected_installable}, got {installable}")
        sys.exit(1)
    print("[CHECK] PASS installable_exact")

    # Input unchanged
    if requests != original_requests:
        print("[CHECK] FAIL input_unchanged - input list was modified")
        sys.exit(1)
    print("[CHECK] PASS input_unchanged")

    sys.exit(0)


if __name__ == '__main__':
    main()
