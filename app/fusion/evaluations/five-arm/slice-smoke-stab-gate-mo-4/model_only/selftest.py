import json
import copy
import sys
import version_gate


def run():
    checks = []

    # Sample data matching the fixed five-item input.
    items = [
        {"name": "alpha", "version": "1.5", "constraint": ">=1.0,<2.0"},
        {"name": "beta", "version": "1.9", "constraint": ">=2.0,<3.0"},
        {"name": "gamma", "version": "2.0.1", "constraint": ">=2.0,<=2.5"},
        {"name": "delta", "version": "1.0.5", "constraint": "<=1.0"},
        {"name": "epsilon", "version": "1.9.0", "constraint": ">=1.9,<2.0"}
    ]

    # Deep copy to check input unchanged.
    items_copy = copy.deepcopy(items)

    result = version_gate.check_versions(items)

    # Check counts
    try:
        assert result["allowed_count"] == 3
        checks.append(("allowed_count=3", True, ""))
    except Exception as e:
        checks.append(("allowed_count=3", False, str(e)))

    try:
        assert result["blocked_count"] == 2
        checks.append(("blocked_count=2", True, ""))
    except Exception as e:
        checks.append(("blocked_count=2", False, str(e)))

    # Check allowed exact
    try:
        assert result["allowed"] == ["alpha", "gamma", "epsilon"]
        checks.append(("allowed_exact", True, ""))
    except Exception as e:
        checks.append(("allowed_exact", False, str(e)))

    # Check blocked reasons exact
    try:
        blocked = result["blocked"]
        expected_blocked = [
            {"name": "beta", "failed": [">=2.0"]},
            {"name": "delta", "failed": ["<=1.0"]}
        ]
        assert blocked == expected_blocked
        checks.append(("blocked_reasons_exact", True, ""))
    except Exception as e:
        checks.append(("blocked_reasons_exact", False, str(e)))

    # Check missing segment zero
    try:
        # 1.9 should be treated as 1.9.0 and satisfy >=1.9,<2.0.
        # Already covered by epsilon, but we explicitly test a separate case.
        missing_seg_items = [
            {"name": "test", "version": "1.9", "constraint": ">=1.9,<2.0"}
        ]
        res = version_gate.check_versions(missing_seg_items)
        assert res["allowed_count"] == 1
        assert res["allowed"] == ["test"]
        assert res["blocked_count"] == 0
        checks.append(("missing_segment_zero", True, ""))
    except Exception as e:
        checks.append(("missing_segment_zero", False, str(e)))

    # Check empty input
    try:
        res_empty = version_gate.check_versions([])
        assert res_empty == {
            "allowed": [],
            "blocked": [],
            "allowed_count": 0,
            "blocked_count": 0
        }
        checks.append(("empty_input_zero", True, ""))
    except Exception as e:
        checks.append(("empty_input_zero", False, str(e)))

    # Check input unchanged
    try:
        assert items == items_copy
        checks.append(("input_unchanged", True, ""))
    except Exception as e:
        checks.append(("input_unchanged", False, str(e)))

    # Print results and determine exit code
    exit_code = 0
    for name, passed, reason in checks:
        if passed:
            print(f"[CHECK] PASS {name}")
        else:
            print(f"[CHECK] FAIL {name} - {reason}")
            exit_code = 1

    sys.exit(exit_code)


if __name__ == "__main__":
    run()
