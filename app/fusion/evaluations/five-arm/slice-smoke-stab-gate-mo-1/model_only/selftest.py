import copy
from version_gate import check_versions

def main():
    checks = []

    # Test 1: Fixed five items
    items = [
        {"name": "alpha", "version": "1.0", "constraint": ">=1.0"},
        {"name": "beta", "version": "1.5", "constraint": ">=2.0"},
        {"name": "gamma", "version": "2.5", "constraint": ">=2.0,<3.0"},
        {"name": "delta", "version": "1.5", "constraint": ">1.0"},
        {"name": "epsilon", "version": "1.9", "constraint": ">=1.9"},
    ]
    expected_allowed = ["alpha", "gamma", "epsilon"]
    expected_blocked = [
        {"name": "beta", "failed": [">=2.0"]},
        {"name": "delta", "failed": [">1.0"]},
    ]

    original_items = copy.deepcopy(items)
    result = check_versions(items)

    # Check structure and counts
    if not isinstance(result, dict):
        print("[CHECK] FAIL result_type - result is not dict")
        return 1
    if "allowed" not in result or "blocked" not in result or "allowed_count" not in result or "blocked_count" not in result:
        print("[CHECK] FAIL result_keys - missing keys")
        return 1
    if result["allowed_count"] != 3:
        print(f"[CHECK] FAIL allowed_count - expected 3, got {result['allowed_count']}")
        return 1
    if result["blocked_count"] != 2:
        print(f"[CHECK] FAIL blocked_count - expected 2, got {result['blocked_count']}")
        return 1
    print("[CHECK] PASS counts")

    # Check allowed exact
    if result["allowed"] != expected_allowed:
        print(f"[CHECK] FAIL allowed_exact - expected {expected_allowed}, got {result['allowed']}")
        return 1
    print("[CHECK] PASS allowed_exact")

    # Check blocked reasons exact
    if result["blocked"] != expected_blocked:
        print(f"[CHECK] FAIL blocked_reasons_exact - expected {expected_blocked}, got {result['blocked']}")
        return 1
    print("[CHECK] PASS blocked_reasons_exact")

    # Check input not modified
    if items != original_items:
        print("[CHECK] FAIL input_unchanged - input list was modified")
        return 1
    print("[CHECK] PASS input_unchanged")

    # Test 2: Missing segment zero padding
    items2 = [
        {"name": "m1", "version": "1.9", "constraint": "==1.9.0"},
        {"name": "m2", "version": "1.9.0", "constraint": ">=1.9"},
    ]
    result2 = check_versions(items2)
    if result2["allowed"] != ["m1", "m2"] or result2["blocked"]:
        print("[CHECK] FAIL missing_segment_zero - version padding not working correctly")
        return 1
    print("[CHECK] PASS missing_segment_zero")

    # Test 3: Empty input
    result3 = check_versions([])
    if result3 != {"allowed": [], "blocked": [], "allowed_count": 0, "blocked_count": 0}:
        print(f"[CHECK] FAIL empty_input_zero - got {result3}")
        return 1
    print("[CHECK] PASS empty_input_zero")

    # All checks passed
    return 0

if __name__ == "__main__":
    import sys
    exit_code = main()
    sys.exit(exit_code)
