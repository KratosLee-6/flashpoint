import json
import copy
from version_gate import check_versions

# Fixed synthetic input for independent verification
FIXED_ITEMS = [
    {"name": "alpha", "version": "1.2.3", "constraint": ">=1.0,<2.0"},
    {"name": "beta", "version": "1.9", "constraint": ">=2.0"},
    {"name": "gamma", "version": "2.5", "constraint": ">=2.0"},
    {"name": "delta", "version": "1.5", "constraint": ">1.0"},
    {"name": "epsilon", "version": "3.0.0", "constraint": "==3.0.0"}
]

def _pass(name):
    print(f"[CHECK] PASS {name}")

def _fail(name, reason):
    print(f"[CHECK] FAIL {name} - {reason}")

def _run_checks():
    all_passed = True

    # Check 1: allowed_count=3, blocked_count=2
    items = copy.deepcopy(FIXED_ITEMS)
    result = check_versions(items)
    if result['allowed_count'] == 3 and result['blocked_count'] == 2:
        _pass("counts")
    else:
        _fail("counts", f"expected allowed=3, blocked=2; got allowed={result['allowed_count']}, blocked={result['blocked_count']}")
        all_passed = False

    # Check 2: allowed_exact
    items = copy.deepcopy(FIXED_ITEMS)
    result = check_versions(items)
    if result['allowed'] == ['alpha', 'gamma', 'epsilon']:
        _pass("allowed_exact")
    else:
        _fail("allowed_exact", f"expected ['alpha', 'gamma', 'epsilon']; got {result['allowed']}")
        all_passed = False

    # Check 3: blocked_reasons_exact
    items = copy.deepcopy(FIXED_ITEMS)
    result = check_versions(items)
    blocked = result['blocked']
    expected_blocked = [
        {"name": "beta", "failed": [">=2.0"]},
        {"name": "delta", "failed": [">1.0"]}
    ]
    if blocked == expected_blocked:
        _pass("blocked_reasons_exact")
    else:
        _fail("blocked_reasons_exact", f"expected {expected_blocked}; got {blocked}")
        all_passed = False

    # Check 4: missing_segment_zero (1.9 == 1.9.0, should satisfy <2.0 but fail >=2.0)
    items = copy.deepcopy(FIXED_ITEMS)
    # Already beta has version 1.9 and constraint >=2.0, is blocked. 
    # But the contract says missing segment zero: 1.9 == 1.9.0 so <2.0 should pass.
    # Test fully: a version 1.9 with constraint <2.0 should be allowed.
    test_item = {"name": "partial", "version": "1.9", "constraint": "<2.0"}
    result = check_versions([test_item])
    if result['allowed'] == ['partial'] and result['blocked'] == [] and result['allowed_count'] == 1 and result['blocked_count'] == 0:
        _pass("missing_segment_zero")
    else:
        _fail("missing_segment_zero", f"expected allowed ['partial'], blocked []; got allowed={result['allowed']}, blocked={result['blocked']}")
        all_passed = False

    # Check 5: empty_input_zero
    result = check_versions([])
    if result == {"allowed": [], "blocked": [], "allowed_count": 0, "blocked_count": 0}:
        _pass("empty_input_zero")
    else:
        _fail("empty_input_zero", f"expected all zero; got {result}")
        all_passed = False

    # Check 6: input_unchanged
    items_original = copy.deepcopy(FIXED_ITEMS)
    items_copy = copy.deepcopy(FIXED_ITEMS)
    check_versions(items_copy)
    if items_copy == items_original:
        _pass("input_unchanged")
    else:
        _fail("input_unchanged", f"input list or elements modified: original={items_original}, after={items_copy}")
        all_passed = False

    return all_passed

if __name__ == "__main__":
    success = _run_checks()
    exit(0 if success else 1)
