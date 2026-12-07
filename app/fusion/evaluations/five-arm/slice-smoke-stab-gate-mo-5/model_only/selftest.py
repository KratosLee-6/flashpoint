import json
import sys

from version_gate import check_versions

def run_check(name, condition, fail_reason=""):
    if condition:
        print(f"[CHECK] PASS {name}")
        return True
    else:
        print(f"[CHECK] FAIL {name} - {fail_reason}")
        return False

def check_input_unchanged(original_items, original_json):
    # Use deep copy comparison via json dumps to detect changes
    current_json = json.dumps(original_items, sort_keys=True)
    return current_json == original_json

def main():
    all_passed = True

    # Fixed five-item input from the contract
    items = [
        {"name": "alpha", "version": "1.5.0", "constraint": ">=1.0"},
        {"name": "beta", "version": "1.9", "constraint": ">=2.0"},
        {"name": "gamma", "version": "2.1", "constraint": ">1.0,<=3.0"},
        {"name": "delta", "version": "1.5.2", "constraint": ">=1.0,<1.0"},
        {"name": "epsilon", "version": "1.9.0", "constraint": "==1.9"}
    ]
    original_json = json.dumps(items, sort_keys=True)

    result = check_versions(items)

    # Check counts
    all_passed &= run_check("allowed_count=3", result["allowed_count"] == 3, f"got {result['allowed_count']}")
    all_passed &= run_check("blocked_count=2", result["blocked_count"] == 2, f"got {result['blocked_count']}")

    # Check allowed exact order
    all_passed &= run_check("allowed_exact", result["allowed"] == ["alpha", "gamma", "epsilon"], f"got {result['allowed']}")

    # Check blocked reasons exact
    expected_blocked = [
        {"name": "beta", "failed": [">=2.0"]},
        {"name": "delta", "failed": ["<1.0"]}
    ]
    # The contract says blocked list items have name and failed (list), order should be input order
    all_passed &= run_check("blocked_reasons_exact", result["blocked"] == expected_blocked, f"got {result['blocked']}")

    # Check missing segment zero padding: included in above via beta version 1.9 -> 1.9.0, which should fail >=2.0
    # But explicit check: use a separate small input to verify 1.9 == 1.9.0
    pad_items = [
        {"name": "test_pad", "version": "1.9", "constraint": "==1.9.0"}
    ]
    pad_result = check_versions(pad_items)
    all_passed &= run_check("missing_segment_zero", pad_result["allowed_count"] == 1 and pad_result["allowed"] == ["test_pad"], f"got allowed_count={pad_result['allowed_count']}, allowed={pad_result['allowed']}")

    # Check empty input
    empty_result = check_versions([])
    all_passed &= run_check(
        "empty_input_zero",
        empty_result == {"allowed": [], "blocked": [], "allowed_count": 0, "blocked_count": 0},
        f"got {empty_result}"
    )

    # Check input unchanged
    all_passed &= run_check(
        "input_unchanged",
        check_input_unchanged(items, original_json),
        "input list or its elements were modified"
    )

    sys.exit(0 if all_passed else 1)

if __name__ == "__main__":
    main()
