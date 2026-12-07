import json
import sys
from version_gate import parse_version, compare_versions, check_version_against_constraint, check_versions


def _fatal(msg):
    print(f"[CHECK] FAIL {msg}")
    sys.exit(1)


def test_parse_version():
    cases = [
        ("1.9", (1, 9, 0)),
        ("1.9.0", (1, 9, 0)),
        ("2", (2, 0, 0)),
    ]
    for s, expected in cases:
        got = parse_version(s)
        if got != expected:
            _fatal(f"parse_version({s!r}) expected {expected}, got {got}")
    print("[CHECK] PASS parse_version")


def test_compare_versions():
    cases = [
        ((1, 9, 0), (1, 9, 0), 0),
        ((1, 9, 0), (2, 0, 0), -1),
        ((2, 0, 0), (1, 9, 0), 1),
        ((1, 0, 0), (1, 0, 1), -1),
    ]
    for v1, v2, expected in cases:
        got = compare_versions(v1, v2)
        if got != expected:
            _fatal(f"compare_versions({v1}, {v2}) expected {expected}, got {got}")
    print("[CHECK] PASS compare_versions")


def test_check_version_against_constraint():
    # Test individual comparators and multiple constraints
    version = (1, 9, 0)
    # True cases
    true_constraints = [">=1.0", "==1.9", "!=2.0", ">1.8", "<2.0", "<=1.9"]
    for c in true_constraints:
        if not check_version_against_constraint(version, c):
            _fatal(f"constraint {c!r} should pass for {version}")
    # False cases
    false_constraints = ["<1.9", ">=2.0", "==2.0", "!=1.9"]
    for c in false_constraints:
        if check_version_against_constraint(version, c):
            _fatal(f"constraint {c!r} should fail for {version}")
    print("[CHECK] PASS check_version_against_constraint")


def test_check_versions_full():
    items = [
        {"name": "alpha", "version": "1.5", "constraint": ">=1.0,<2.0"},
        {"name": "beta", "version": "1.9", "constraint": ">=2.0"},
        {"name": "gamma", "version": "2.0", "constraint": "==2.0"},
        {"name": "delta", "version": "1.5", "constraint": ">1.0,<1.5"},
        {"name": "epsilon", "version": "1.9.5", "constraint": ">=1.9,<2.0"},
    ]
    # Keep a deep copy to verify no mutation
    original = json.loads(json.dumps(items))
    result = check_versions(items)
    allowed = result["allowed"]
    blocked = result["blocked"]
    allowed_count = result["allowed_count"]
    blocked_count = result["blocked_count"]

    if allowed_count != 3:
        _fatal(f"allowed_count expected 3, got {allowed_count}")
    if blocked_count != 2:
        _fatal(f"blocked_count expected 2, got {blocked_count}")
    if allowed != ["alpha", "gamma", "epsilon"]:
        _fatal(f"allowed expected ['alpha', 'gamma', 'epsilon'], got {allowed}")

    # Check blocked details
    expected_blocked = [
        {"name": "beta", "failed": [">=2.0"]},
        {"name": "delta", "failed": [">1.0", "<1.5"]},
    ]
    if blocked != expected_blocked:
        _fatal(f"blocked expected {expected_blocked}, got {blocked}")

    # Verify input not modified
    if json.dumps(items) != json.dumps(original):
        _fatal("input items were modified")
    print("[CHECK] PASS check_versions_full")


def test_empty_input():
    result = check_versions([])
    if result != {"allowed": [], "blocked": [], "allowed_count": 0, "blocked_count": 0}:
        _fatal(f"empty input expected zero dict, got {result}")
    print("[CHECK] PASS empty_input")


def test_missing_segment():
    # 1.9 == 1.9.0, should be allowed by constraint ==1.9.0
    items = [{"name": "x", "version": "1.9", "constraint": "==1.9.0"}]
    result = check_versions(items)
    if result["allowed_count"] != 1 or result["blocked_count"] != 0:
        _fatal(f"missing segment zero: expected allowed, got {result}")
    print("[CHECK] PASS missing_segment_zero")


def main():
    tests = [
        test_parse_version,
        test_compare_versions,
        test_check_version_against_constraint,
        test_check_versions_full,
        test_empty_input,
        test_missing_segment,
    ]
    for t in tests:
        t()
    print("All checks passed.")


if __name__ == "__main__":
    main()
