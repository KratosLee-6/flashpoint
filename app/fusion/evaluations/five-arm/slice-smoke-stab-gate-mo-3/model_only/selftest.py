import copy
import json

import version_gate


def _check(predicate, name, reason=""):
    if not predicate:
        print(f"[CHECK] FAIL {name} - {reason}")
        return False
    print(f"[CHECK] PASS {name}")
    return True


def main():
    success = True

    # Test parse_version
    success &= _check(version_gate.parse_version("1.2.3") == [1, 2, 3], "parse_version_basic")
    success &= _check(version_gate.parse_version("1.2") == [1, 2, 0], "parse_version_two_segments")
    success &= _check(version_gate.parse_version("1") == [1, 0, 0], "parse_version_one_segment")

    # Test compare_versions
    success &= _check(version_gate.compare_versions([1, 0, 0], [1, 0, 0]) == 0, "compare_equal")
    success &= _check(version_gate.compare_versions([1, 1, 0], [1, 0, 0]) > 0, "compare_greater")
    success &= _check(version_gate.compare_versions([1, 0, 0], [1, 1, 0]) < 0, "compare_less")
    success &= _check(version_gate.compare_versions([1, 0, 0], [1, 0]) == 0, "compare_padded_equal")

    # Test parse_constraint
    constraints = version_gate.parse_constraint(">=1.0,<2.0")
    success &= _check(len(constraints) == 2, "parse_constraint_length")
    success &= _check(constraints[0] == (">=", [1, 0, 0]), "parse_constraint_first")
    success &= _check(constraints[1] == ("<", [2, 0, 0]), "parse_constraint_second")

    # Test check_version_against_constraint
    success &= _check(version_gate.check_version_against_constraint("1.5.0", ">=1.0,<2.0"), "check_version_ok")
    success &= _check(not version_gate.check_version_against_constraint("2.0.0", ">=1.0,<2.0"), "check_version_low")
    success &= _check(not version_gate.check_version_against_constraint("0.9.9", ">=1.0,<2.0"), "check_version_high")

    # Prepare fixed input for full test
    items = [
        {"name": "alpha", "version": "1.5.0", "constraint": ">=1.0,<2.0"},
        {"name": "beta", "version": "1.9.0", "constraint": ">=2.0"},
        {"name": "gamma", "version": "2.1.0", "constraint": ">=2.0,<3.0"},
        {"name": "delta", "version": "1.5.0", "constraint": ">1.0"},
        {"name": "epsilon", "version": "1.9", "constraint": ">=1.9.0"},
    ]
    items_before = copy.deepcopy(items)

    # Test check_versions
    result = version_gate.check_versions(items)

    success &= _check(result["allowed_count"] == 3, "allowed_count", f"expected 3, got {result['allowed_count']}")
    success &= _check(result["blocked_count"] == 2, "blocked_count", f"expected 2, got {result['blocked_count']}")
    success &= _check(result["allowed"] == ["alpha", "gamma", "epsilon"], "allowed_exact",
                      f"expected ['alpha','gamma','epsilon'], got {result['allowed']}")

    blocked_dict = {b["name"]: b["failed"] for b in result["blocked"]}
    success &= _check("beta" in blocked_dict and blocked_dict["beta"] == [">=2.0"], "blocked_beta_reason",
                      f"beta failed: {blocked_dict.get('beta')}")
    success &= _check("delta" in blocked_dict and blocked_dict["delta"] == [">1.0"], "blocked_delta_reason",
                      f"delta failed: {blocked_dict.get('delta')}")

    # Check missing segment zero padding
    success &= _check("epsilon" in result["allowed"], "missing_segment_zero",
                      "epsilon should be allowed with version 1.9 == 1.9.0")

    # Test empty input
    empty_result = version_gate.check_versions([])
    success &= _check(empty_result["allowed_count"] == 0 and empty_result["blocked_count"] == 0,
                      "empty_input_zero", "expected all zero for empty input")

    # Test input unmodified
    success &= _check(items == items_before, "input_unchanged", "input list should not be modified")

    exit(0 if success else 1)


if __name__ == "__main__":
    main()
