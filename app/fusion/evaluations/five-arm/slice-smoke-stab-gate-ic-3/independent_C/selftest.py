import json
import sys
from typing import Any, Dict, List

import version_gate


def main() -> int:
    checks: List[tuple] = []

    # Check 1: allowed_count=3
    try:
        result = version_gate.check_versions([
            {"name": "alpha", "version": "1.5", "constraint": ">=1.0,<2.0"},
            {"name": "beta", "version": "1.0", "constraint": ">=2.0"},
            {"name": "gamma", "version": "2.0", "constraint": ">=1.5"},
            {"name": "delta", "version": "2.0", "constraint": "<=1.0"},
            {"name": "epsilon", "version": "1.9", "constraint": "==1.9.0"}
        ])
        assert result['allowed_count'] == 3, f"expected 3, got {result['allowed_count']}"
        checks.append(("allowed_count=3", True, ""))
    except Exception as e:
        checks.append(("allowed_count=3", False, str(e)))

    # Check 2: blocked_count=2
    try:
        result = version_gate.check_versions([
            {"name": "alpha", "version": "1.5", "constraint": ">=1.0,<2.0"},
            {"name": "beta", "version": "1.0", "constraint": ">=2.0"},
            {"name": "gamma", "version": "2.0", "constraint": ">=1.5"},
            {"name": "delta", "version": "2.0", "constraint": "<=1.0"},
            {"name": "epsilon", "version": "1.9", "constraint": "==1.9.0"}
        ])
        assert result['blocked_count'] == 2, f"expected 2, got {result['blocked_count']}"
        checks.append(("blocked_count=2", True, ""))
    except Exception as e:
        checks.append(("blocked_count=2", False, str(e)))

    # Check 3: allowed_exact
    try:
        result = version_gate.check_versions([
            {"name": "alpha", "version": "1.5", "constraint": ">=1.0,<2.0"},
            {"name": "beta", "version": "1.0", "constraint": ">=2.0"},
            {"name": "gamma", "version": "2.0", "constraint": ">=1.5"},
            {"name": "delta", "version": "2.0", "constraint": "<=1.0"},
            {"name": "epsilon", "version": "1.9", "constraint": "==1.9.0"}
        ])
        expected = ["alpha", "gamma", "epsilon"]
        assert result['allowed'] == expected, f"expected {expected}, got {result['allowed']}"
        checks.append(("allowed_exact", True, ""))
    except Exception as e:
        checks.append(("allowed_exact", False, str(e)))

    # Check 4: blocked_reasons_exact
    try:
        result = version_gate.check_versions([
            {"name": "alpha", "version": "1.5", "constraint": ">=1.0,<2.0"},
            {"name": "beta", "version": "1.0", "constraint": ">=2.0"},
            {"name": "gamma", "version": "2.0", "constraint": ">=1.5"},
            {"name": "delta", "version": "2.0", "constraint": "<=1.0"},
            {"name": "epsilon", "version": "1.9", "constraint": "==1.9.0"}
        ])
        blocked = result['blocked']
        expected_blocked = [
            {"name": "beta", "failed": [">=2.0"]},
            {"name": "delta", "failed": ["<=1.0"]}
        ]
        assert len(blocked) == 2, f"expected 2 blocked items, got {len(blocked)}"
        assert blocked[0] == expected_blocked[0], f"first blocked mismatch: {blocked[0]}"
        assert blocked[1] == expected_blocked[1], f"second blocked mismatch: {blocked[1]}"
        checks.append(("blocked_reasons_exact", True, ""))
    except Exception as e:
        checks.append(("blocked_reasons_exact", False, str(e)))

    # Check 5: missing_segment_zero
    try:
        result = version_gate.check_versions([
            {"name": "test", "version": "1.9", "constraint": "==1.9.0"}
        ])
        assert result['allowed'] == ["test"], f"expected ['test'], got {result['allowed']}"
        checks.append(("missing_segment_zero", True, ""))
    except Exception as e:
        checks.append(("missing_segment_zero", False, str(e)))

    # Check 6: empty_input_zero
    try:
        result = version_gate.check_versions([])
        assert result == {"allowed": [], "blocked": [], "allowed_count": 0, "blocked_count": 0}, f"unexpected result: {result}"
        checks.append(("empty_input_zero", True, ""))
    except Exception as e:
        checks.append(("empty_input_zero", False, str(e)))

    # Check 7: input_unchanged
    try:
        items = [
            {"name": "alpha", "version": "1.5", "constraint": ">=1.0,<2.0"},
            {"name": "beta", "version": "1.0", "constraint": ">=2.0"}
        ]
        original = json.loads(json.dumps(items))  # deep copy
        _ = version_gate.check_versions(items)
        assert items == original, "input list was modified"
        checks.append(("input_unchanged", True, ""))
    except Exception as e:
        checks.append(("input_unchanged", False, str(e)))

    # Output and exit code
    exit_code = 0
    for name, passed, reason in checks:
        if passed:
            print(f"[CHECK] PASS {name}")
        else:
            print(f"[CHECK] FAIL {name} - {reason}")
            exit_code = 1
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
