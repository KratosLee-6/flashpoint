import json
import sys
from version_gate import parse_version, compare_versions, evaluate_constraint, check_versions


def run_checks():
    # Check 1: parse_version basic
    if parse_version("1.2.3") != [1, 2, 3]:
        print("[CHECK] FAIL parse_version - expected [1, 2, 3]")
        return False
    print("[CHECK] PASS parse_version")

    # Check 2: parse_version with missing segments
    if parse_version("1.9") != [1, 9, 0]:
        print("[CHECK] FAIL parse_version_missing - expected [1, 9, 0]")
        return False
    print("[CHECK] PASS parse_version_missing")

    # Check 3: compare_versions equality
    if compare_versions([1, 2, 3], [1, 2, 3]) != 0:
        print("[CHECK] FAIL compare_versions_equal - expected 0")
        return False
    print("[CHECK] PASS compare_versions_equal")

    # Check 4: compare_versions greater
    if compare_versions([1, 9, 0], [1, 8, 4]) <= 0:
        print("[CHECK] FAIL compare_versions_greater - expected >0")
        return False
    print("[CHECK] PASS compare_versions_greater")

    # Check 5: evaluate_constraint basic
    if not evaluate_constraint("1.5", ">=1.0,<2.0"):
        print("[CHECK] FAIL evaluate_constraint_basic - expected True")
        return False
    print("[CHECK] PASS evaluate_constraint_basic")

    # Check 6: evaluate_constraint with equality
    if evaluate_constraint("1.0", "==2.0"):
        print("[CHECK] FAIL evaluate_constraint_equality - expected False")
        return False
    print("[CHECK] PASS evaluate_constraint_equality")

    # Define test items
    items = [
        {"name": "alpha", "version": "1.5", "constraint": ">=1.0,<2.0"},
        {"name": "beta", "version": "1.0", "constraint": ">=2.0"},
        {"name": "gamma", "version": "2.3", "constraint": ">2.0,<=3.0"},
        {"name": "delta", "version": "1.8", "constraint": ">1.0,==1.0"},
        {"name": "epsilon", "version": "3.2", "constraint": "!=3.1,>3.0"}
    ]
    original_items = json.loads(json.dumps(items))  # deep copy to check immutability

    # Call check_versions
    result = check_versions(items)

    # Check 7: allowed_count = 3
    if result["allowed_count"] != 3:
        print(f"[CHECK] FAIL allowed_count - expected 3, got {result['allowed_count']}")
        return False
    print("[CHECK] PASS allowed_count")

    # Check 8: blocked_count = 2
    if result["blocked_count"] != 2:
        print(f"[CHECK] FAIL blocked_count - expected 2, got {result['blocked_count']}")
        return False
    print("[CHECK] PASS blocked_count")

    # Check 9: allowed exact order ["alpha", "gamma", "epsilon"]
    expected_allowed = ["alpha", "gamma", "epsilon"]
    if result["allowed"] != expected_allowed:
        print(f"[CHECK] FAIL allowed_exact - expected {expected_allowed}, got {result['allowed']}")
        return False
    print("[CHECK] PASS allowed_exact")

    # Check 10: blocked reasons exact
    expected_blocked = [
        {"name": "beta", "failed": [">=2.0"]},
        {"name": "delta", "failed": ["==1.0"]}
    ]
    if result["blocked"] != expected_blocked:
        print(f"[CHECK] FAIL blocked_reasons_exact - expected {expected_blocked}, got {result['blocked']}")
        return False
    print("[CHECK] PASS blocked_reasons_exact")

    # Check 11: missing segment zero (1.9 == 1.9.0)
    missing_segment_item = {"name": "test", "version": "1.9", "constraint": "==1.9.0"}
    if not evaluate_constraint("1.9", "==1.9.0"):
        print("[CHECK] FAIL missing_segment_zero - 1.9 should equal 1.9.0")
        return False
    print("[CHECK] PASS missing_segment_zero")

    # Check 12: empty input returns all zero
    empty_result = check_versions([])
    expected_empty = {"allowed": [], "blocked": [], "allowed_count": 0, "blocked_count": 0}
    if empty_result != expected_empty:
        print(f"[CHECK] FAIL empty_input_zero - expected {expected_empty}, got {empty_result}")
        return False
    print("[CHECK] PASS empty_input_zero")

    # Check 13: input unchanged
    if items != original_items:
        print("[CHECK] FAIL input_unchanged - input list was modified")
        return False
    print("[CHECK] PASS input_unchanged")

    # All checks passed
    return True


if __name__ == "__main__":
    success = run_checks()
    if success:
        sys.exit(0)
    else:
        sys.exit(1)
