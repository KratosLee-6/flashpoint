import copy
import json
import sys

import version_gate


def _check_empty_input():
    result = version_gate.check_versions([])
    if result != {
        "allowed": [],
        "blocked": [],
        "allowed_count": 0,
        "blocked_count": 0,
    }:
        return False, f"empty input result mismatch: {result}"
    return True, ""


def _check_fixed_five():
    items = [
        {"name": "alpha", "version": "1.5", "constraint": ">=1.0,<2.0"},
        {"name": "beta", "version": "1.9", "constraint": ">=2.0"},
        {"name": "gamma", "version": "2.0", "constraint": ">=2.0"},
        {"name": "delta", "version": "1.5", "constraint": "<=1.0"},
        {"name": "epsilon", "version": "1.0", "constraint": "==1.0"},
    ]
    original = copy.deepcopy(items)
    result = version_gate.check_versions(items)
    if items != original:
        return False, "input was modified"

    if result["allowed_count"] != 3:
        return False, f"allowed_count mismatch: {result['allowed_count']}"
    if result["blocked_count"] != 2:
        return False, f"blocked_count mismatch: {result['blocked_count']}"

    if result["allowed"] != ["alpha", "gamma", "epsilon"]:
        return False, f"allowed list mismatch: {result['allowed']}"

    expected_blocked = [
        {"name": "beta", "failed": [">=2.0"]},
        {"name": "delta", "failed": ["<=1.0"]},
    ]
    if result["blocked"] != expected_blocked:
        return False, f"blocked list mismatch: {result['blocked']}"

    return True, ""


def _check_missing_segment_zero():
    items = [
        {"name": "test1", "version": "1.9", "constraint": "==1.9.0"},
        {"name": "test2", "version": "1.9.0", "constraint": "==1.9"},
    ]
    result = version_gate.check_versions(items)
    if result["allowed_count"] != 2:
        return False, f"missing segment zero: allowed_count {result['allowed_count']}"
    if result["blocked_count"] != 0:
        return False, f"missing segment zero: blocked_count {result['blocked_count']}"
    if result["allowed"] != ["test1", "test2"]:
        return False, f"missing segment zero allowed list: {result['allowed']}"
    return True, ""


def run_checks():
    checks = [
        ("empty_input_zero", _check_empty_input),
        ("fixed_five_criteria", _check_fixed_five),
        ("missing_segment_zero", _check_missing_segment_zero),
    ]

    all_passed = True
    for name, check_fn in checks:
        passed, reason = check_fn()
        if passed:
            print(f"[CHECK] PASS {name}")
        else:
            all_passed = False
            print(f"[CHECK] FAIL {name} - {reason}")
    return all_passed


if __name__ == "__main__":
    if run_checks():
        sys.exit(0)
    else:
        sys.exit(1)
