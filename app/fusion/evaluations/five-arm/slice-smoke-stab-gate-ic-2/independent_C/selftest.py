import copy
import sys

from version_gate import check_versions, satisfies


def run_check(name, condition, failure_reason):
    if condition:
        print(f"[CHECK] PASS {name}")
    else:
        print(f"[CHECK] FAIL {name} - {failure_reason}")
        sys.exit(1)


def main():
    # Fixed five-item input per contract
    items = [
        {"name": "alpha", "version": "1.5", "constraint": ">=1.0,<2.0"},
        {"name": "beta", "version": "1.9", "constraint": ">=2.0"},
        {"name": "gamma", "version": "2.3", "constraint": ">=1.5,<3.0"},
        {"name": "delta", "version": "1.2", "constraint": ">1.0,<=1.2"},
        {"name": "epsilon", "version": "3.0.1", "constraint": ">=3.0.1"}
    ]
    original_items = copy.deepcopy(items)

    result = check_versions(items)

    # allowed_count = 3
    run_check(
        "allowed_count",
        result["allowed_count"] == 3,
        f"expected 3, got {result['allowed_count']}"
    )

    # blocked_count = 2
    run_check(
        "blocked_count",
        result["blocked_count"] == 2,
        f"expected 2, got {result['blocked_count']}"
    )

    # allowed exact [alpha, gamma, epsilon]
    run_check(
        "allowed_exact",
        result["allowed"] == ["alpha", "gamma", "epsilon"],
        f"expected ['alpha', 'gamma', 'epsilon'], got {result['allowed']}"
    )

    # blocked reasons exact
    expected_blocked = [
        {"name": "beta", "failed": [">=2.0"]},
        {"name": "delta", "failed": [">1.0"]}
    ]
    run_check(
        "blocked_reasons_exact",
        result["blocked"] == expected_blocked,
        f"expected {expected_blocked}, got {result['blocked']}"
    )

    # missing segment zero: version 1.9 == 1.9.0, constraint >=2.0 should fail for beta
    # Directly test satisfies for missing segments
    run_check(
        "missing_segment_zero_satisfies",
        satisfies((1, 9, 0), ">=2.0") is False,
        "1.9.0 should not satisfy >=2.0"
    )
    # Also test that 1.9 == 1.9.0 (both should behave the same)
    run_check(
        "missing_segment_zero_equality",
        satisfies((1, 9), "==1.9.0") is True,
        "1.9 should satisfy ==1.9.0"
    )

    # empty input returns all zero
    empty_result = check_versions([])
    run_check(
        "empty_input_zero",
        empty_result == {
            "allowed": [],
            "blocked": [],
            "allowed_count": 0,
            "blocked_count": 0
        },
        f"unexpected result: {empty_result}"
    )

    # input unchanged
    run_check(
        "input_unchanged",
        items == original_items,
        "input list or elements were modified"
    )

    # Additional check: comparator parsing with spaces and multiple failures order
    # Ensure blocked failures are listed in constraint order
    test_items = [
        {"name": "test", "version": "1.0", "constraint": ">=2.0,<3.0,!=2.5"}
    ]
    test_result = check_versions(test_items)
    run_check(
        "blocked_failure_order",
        test_result["blocked"] == [{"name": "test", "failed": [">=2.0", "<3.0"]}],
        f"expected failure order ['>=2.0', '<3.0'], got {test_result['blocked']}"
    )


if __name__ == "__main__":
    main()
    sys.exit(0)
