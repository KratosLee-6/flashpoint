import json
import sys
import copy
from version_gate import check_versions


def check(label, condition, reason=""):
    if condition:
        print(f"[CHECK] PASS {label}")
    else:
        print(f"[CHECK] FAIL {label} - {reason}")
        sys.exit(1)


def main():
    # Fixed five-item input from the contract
    items = [
        {"name": "alpha", "version": "1.5.0", "constraint": ">=1.0,<2.0"},
        {"name": "beta", "version": "1.9.5", "constraint": ">=2.0"},
        {"name": "gamma", "version": "2.3.1", "constraint": ">=1.0,<3.0"},
        {"name": "delta", "version": "1.0.5", "constraint": "<=1.0"},
        {"name": "epsilon", "version": "1.9", "constraint": "==1.9"},
    ]
    original_items = copy.deepcopy(items)

    result = check_versions(items)

    # 1. allowed_count == 3
    check("allowed_count=3", result.get("allowed_count") == 3,
          f"expected 3, got {result.get('allowed_count')}")

    # 2. blocked_count == 2
    check("blocked_count=2", result.get("blocked_count") == 2,
          f"expected 2, got {result.get('blocked_count')}")

    # 3. allowed exact list
    expected_allowed = ["alpha", "gamma", "epsilon"]
    check("allowed_exact", result.get("allowed") == expected_allowed,
          f"expected {expected_allowed}, got {result.get('allowed')}")

    # 4. blocked reasons exact
    expected_blocked = [
        {"name": "beta", "failed": [">=2.0"]},
        {"name": "delta", "failed": ["<=1.0"]},
    ]
    blocked = result.get("blocked", [])
    check("blocked_reasons_exact", blocked == expected_blocked,
          f"expected {expected_blocked}, got {blocked}")

    # 5. missing segment zero fill (1.9 == 1.9.0) already covered by epsilon, but add extra check
    items_missing = [
        {"name": "m1", "version": "1.9", "constraint": "==1.9.0"},
        {"name": "m2", "version": "1.9.0", "constraint": "==1.9"},
    ]
    res_missing = check_versions(items_missing)
    check("missing_segment_zero",
          res_missing["allowed_count"] == 2 and res_missing["blocked_count"] == 0,
          f"expected both allowed, got allowed={res_missing['allowed_count']}, blocked={res_missing['blocked_count']}")

    # 6. empty input returns all zeros
    res_empty = check_versions([])
    check("empty_input_zero",
          res_empty == {"allowed": [], "blocked": [], "allowed_count": 0, "blocked_count": 0},
          f"unexpected result: {res_empty}")

    # 7. input unchanged
    check("input_unchanged", items == original_items,
          "input list or its elements were modified")

    print("All checks passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
