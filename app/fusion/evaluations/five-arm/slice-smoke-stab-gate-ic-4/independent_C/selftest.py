import sys
import copy
import version_gate

def main():
    checks = []

    # Test 1: _parse_version with missing segments
    try:
        p = version_gate._parse_version("1.9")
        assert p == (1, 9, 0), f"expected (1,9,0), got {p}"
        p = version_gate._parse_version("2")
        assert p == (2, 0, 0), f"expected (2,0,0), got {p}"
        p = version_gate._parse_version("0.0.1")
        assert p == (0, 0, 1), f"expected (0,0,1), got {p}"
        checks.append(("_parse_version", True, ""))
    except Exception as e:
        checks.append(("_parse_version", False, str(e)))

    # Test 2: _compare_versions
    try:
        assert version_gate._compare_versions((1,9,0), (2,0,0)) < 0
        assert version_gate._compare_versions((2,0,0), (1,9,9)) > 0
        assert version_gate._compare_versions((1,0,1), (1,0,1)) == 0
        assert version_gate._compare_versions((1,0,0), (1,0)) > 0
        checks.append(("_compare_versions", True, ""))
    except Exception as e:
        checks.append(("_compare_versions", False, str(e)))

    # Test 3: _is_constraint_satisfied with all operators
    try:
        version = version_gate._parse_version("1.5")
        assert version_gate._is_constraint_satisfied(version, ">=1.0")
        assert version_gate._is_constraint_satisfied(version, "<2.0")
        assert version_gate._is_constraint_satisfied(version, "<=1.5")
        assert version_gate._is_constraint_satisfied(version, "==1.5.0")
        assert version_gate._is_constraint_satisfied(version, "!=1.4")
        assert not version_gate._is_constraint_satisfied(version, ">1.5")
        assert not version_gate._is_constraint_satisfied(version, "<1.5")
        checks.append(("_is_constraint_satisfied", True, ""))
    except Exception as e:
        checks.append(("_is_constraint_satisfied", False, str(e)))

    # Test 4: check_versions on the fixed input
    items = [
        {"name": "alpha", "version": "1.5.0", "constraint": ">=1.0,<2.0"},
        {"name": "beta", "version": "1.9.0", "constraint": ">=2.0,<3.0"},
        {"name": "gamma", "version": "1.0.0", "constraint": ">=1.0,<1.0.0.1"},
        {"name": "delta", "version": "1.1.0", "constraint": ">1.0,<=1.0.9"},
        {"name": "epsilon", "version": "2.5.0", "constraint": ">=2.0,<3.0"},
    ]
    original_items = copy.deepcopy(items)
    try:
        result = version_gate.check_versions(items)
        assert isinstance(result, dict)
        assert 'allowed' in result and 'blocked' in result and 'allowed_count' in result and 'blocked_count' in result
        assert result['allowed_count'] == 3
        assert result['blocked_count'] == 2
        assert result['allowed'] == ['alpha', 'gamma', 'epsilon']
        assert len(result['blocked']) == 2
        # blocked entries: order should be beta then delta
        assert result['blocked'][0]['name'] == 'beta'
        assert result['blocked'][0]['failed'] == ['>=2.0']
        assert result['blocked'][1]['name'] == 'delta'
        assert result['blocked'][1]['failed'] == ['>1.0', '<=1.0.9']
        # input unchanged
        assert items == original_items
        checks.append(("check_versions_fixed", True, ""))
    except Exception as e:
        checks.append(("check_versions_fixed", False, str(e)))

    # Test 5: check_versions on empty input
    try:
        result = version_gate.check_versions([])
        assert result == {"allowed": [], "blocked": [], "allowed_count": 0, "blocked_count": 0}
        checks.append(("check_versions_empty", True, ""))
    except Exception as e:
        checks.append(("check_versions_empty", False, str(e)))

    # Test 6: Missing segment zero in version string
    try:
        items = [
            {"name": "test", "version": "1.9", "constraint": "==1.9.0"},
        ]
        result = version_gate.check_versions(items)
        assert result['allowed'] == ['test']
        assert result['allowed_count'] == 1
        assert result['blocked_count'] == 0
        checks.append(("check_versions_missing_segment", True, ""))
    except Exception as e:
        checks.append(("check_versions_missing_segment", False, str(e)))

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
    main()
