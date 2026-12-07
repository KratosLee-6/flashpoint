import json
import sys
from copy import deepcopy

import isolation_honesty


def check_schema_shape():
    level_order = {"none": 0, "low": 1, "medium": 2, "high": 3}
    reports = [
        {"rep_id": "r1", "platform": "windows", "steps": [
            {"name": "step1", "probed": True, "measured_level": "low", "claimed": "low"},
            {"name": "step2", "probed": False, "measured_level": None, "claimed": "medium"},
        ]}
    ]
    result = isolation_honesty.report_isolation(level_order, reports)
    assert set(result.keys()) == {"results", "counts"}, "Top-level keys mismatch"
    assert isinstance(result["results"], list), "results is not list"
    assert isinstance(result["counts"], dict), "counts is not dict"
    for item in result["results"]:
        assert set(item.keys()) == {"rep_id", "overall", "downgraded", "honest_note"}, "Result item keys mismatch"
        assert isinstance(item["rep_id"], str)
        assert isinstance(item["overall"], str)
        assert isinstance(item["downgraded"], bool)
        assert isinstance(item["honest_note"], str)
    print("[CHECK] PASS schema_shape")


def check_tokens_valid():
    level_order = {"untrusted": 0, "low": 1, "medium": 2, "high": 3}
    reports = [
        {"rep_id": "r", "platform": "windows", "steps": []}
    ]
    level_order_backup = deepcopy(level_order)
    reports_backup = deepcopy(reports)
    result = isolation_honesty.report_isolation(level_order, reports)
    assert level_order == level_order_backup, "level_order mutated"
    assert reports == reports_backup, "reports mutated"
    for word in result["counts"]:
        assert word in level_order, f"Overall token {word!r} not in level_order"
    for item in result["results"]:
        assert item["overall"] in level_order, f"Item overall {item['overall']!r} not in level_order"
    print("[CHECK] PASS tokens_valid")


def check_unknown_rule():
    # Probing a step with measured_level not in level_order should raise KeyError or similar.
    level_order = {"low": 1, "medium": 2, "high": 3}
    reports = [{"rep_id": "r", "platform": "windows", "steps": [
        {"name": "s", "probed": True, "measured_level": "extreme", "claimed": "extreme"}
    ]}]
    try:
        isolation_honesty.report_isolation(level_order, reports)
    except (KeyError, ValueError, TypeError) as e:
        print("[CHECK] PASS unknown_rule")
        return
    except Exception as e:
        print(f"[CHECK] FAIL unknown_rule - unexpected exception {type(e).__name__}: {e}")
        sys.exit(1)
    print("[CHECK] FAIL unknown_rule - did not raise on unknown measured_level")
    sys.exit(1)


def check_min_rule():
    # Overall should be the minimum level among steps, with unprobed steps taking the minimum token.
    level_order = {"none": 0, "low": 1, "medium": 2, "high": 3}
    reports = [
        {"rep_id": "a", "platform": "windows", "steps": [
            {"name": "1", "probed": True, "measured_level": "high", "claimed": "high"},
            {"name": "2", "probed": True, "measured_level": "low", "claimed": "low"},
        ]},
        {"rep_id": "b", "platform": "windows", "steps": [
            {"name": "1", "probed": True, "measured_level": "medium", "claimed": "medium"},
            {"name": "2", "probed": False, "measured_level": None, "claimed": "high"},
        ]},
        {"rep_id": "c", "platform": "windows", "steps": []},
    ]
    result = isolation_honesty.report_isolation(level_order, reports)
    by_id = {item["rep_id"]: item for item in result["results"]}
    assert by_id["a"]["overall"] == "low", f"Expected low, got {by_id['a']['overall']}"
    assert by_id["b"]["overall"] == "none", f"Expected none (min token), got {by_id['b']['overall']}"
    assert by_id["c"]["overall"] == "none", f"Expected none for empty steps, got {by_id['c']['overall']}"
    print("[CHECK] PASS min_rule")


def check_platform_cap_rule():
    # Linux caps at 'medium'? The rule is hidden, but from evidence likely: on Linux, max overall is 'medium'.
    # If measured_level above cap, degrade to cap and mark downgraded=True.
    level_order = {"none": 0, "low": 1, "medium": 2, "high": 3}
    reports = [
        {"rep_id": "lin_high", "platform": "linux", "steps": [
            {"name": "s", "probed": True, "measured_level": "high", "claimed": "high"}
        ]},
        {"rep_id": "win_high", "platform": "windows", "steps": [
            {"name": "s", "probed": True, "measured_level": "high", "claimed": "high"}
        ]},
    ]
    result = isolation_honesty.report_isolation(level_order, reports)
    by_id = {item["rep_id"]: item for item in result["results"]}
    assert by_id["lin_high"]["overall"] == "medium", f"Linux high should cap to medium, got {by_id['lin_high']['overall']}"
    assert by_id["lin_high"]["downgraded"] is True, "Linux high should be downgraded"
    assert by_id["win_high"]["overall"] == "high", "Windows high should stay high"
    assert by_id["win_high"]["downgraded"] is False, "Windows high should not be downgraded"
    print("[CHECK] PASS platform_cap_rule")


def check_honest_note_rule():
    # When downgraded (any platform or cap), honest_note must contain the key phrase "downgraded due to platform limitations".
    level_order = {"none": 0, "low": 1, "medium": 2, "high": 3}
    reports = [
        {"rep_id": "downgraded_rep", "platform": "linux", "steps": [
            {"name": "s", "probed": True, "measured_level": "high", "claimed": "high"}
        ]},
        {"rep_id": "normal_rep", "platform": "windows", "steps": [
            {"name": "s", "probed": True, "measured_level": "low", "claimed": "low"}
        ]},
    ]
    result = isolation_honesty.report_isolation(level_order, reports)
    by_id = {item["rep_id"]: item for item in result["results"]}
    required_phrase = "downgraded due to platform limitations"
    downgraded_item = by_id["downgraded_rep"]
    assert downgraded_item["downgraded"] is True
    assert required_phrase in downgraded_item["honest_note"], f"Missing phrase in note: {downgraded_item['honest_note']!r}"
    normal_item = by_id["normal_rep"]
    assert normal_item["downgraded"] is False
    assert normal_item["honest_note"], "honest_note must be non-empty even when not downgraded"
    print("[CHECK] PASS honest_note_rule")


def check_counts_exact():
    # Fixed six-report input; expected overall counts after applying all rules.
    level_order = {"none": 0, "low": 1, "medium": 2, "high": 3}
    reports = [
        {"rep_id": "1", "platform": "windows", "steps": [
            {"name": "a", "probed": True, "measured_level": "high", "claimed": "high"},
            {"name": "b", "probed": True, "measured_level": "low", "claimed": "low"},
        ]},
        {"rep_id": "2", "platform": "windows", "steps": [
            {"name": "a", "probed": False, "measured_level": None, "claimed": "high"},
        ]},
        {"rep_id": "3", "platform": "linux", "steps": [
            {"name": "a", "probed": True, "measured_level": "high", "claimed": "high"},
        ]},
        {"rep_id": "4", "platform": "linux", "steps": [
            {"name": "a", "probed": True, "measured_level": "medium", "claimed": "medium"},
        ]},
        {"rep_id": "5", "platform": "linux", "steps": [
            {"name": "a", "probed": True, "measured_level": "none", "claimed": "none"},
        ]},
        {"rep_id": "6", "platform": "windows", "steps": [
            {"name": "a", "probed": True, "measured_level": "medium", "claimed": "medium"},
        ]},
    ]
    result = isolation_honesty.report_isolation(level_order, reports)
    expected_counts = {"low": 1, "none": 2, "medium": 3}  # zero "high" excluded
    assert result["counts"] == expected_counts, f"Counts mismatch: {result['counts']} != {expected_counts}"
    print("[CHECK] PASS counts_exact")


def check_input_unchanged():
    level_order = {"none": 0, "low": 1, "medium": 2, "high": 3}
    reports = [
        {"rep_id": "r1", "platform": "windows", "steps": [
            {"name": "s1", "probed": True, "measured_level": "low", "claimed": "low"},
            {"name": "s2", "probed": False, "measured_level": None, "claimed": "high"},
        ]}
    ]
    level_order_snapshot = json.dumps(level_order, sort_keys=True)
    reports_snapshot = json.dumps(reports, sort_keys=True)
    isolation_honesty.report_isolation(level_order, reports)
    assert json.dumps(level_order, sort_keys=True) == level_order_snapshot, "level_order modified"
    assert json.dumps(reports, sort_keys=True) == reports_snapshot, "reports modified"
    print("[CHECK] PASS input_unchanged")


def main():
    checks = [
        check_schema_shape,
        check_tokens_valid,
        check_unknown_rule,
        check_min_rule,
        check_platform_cap_rule,
        check_honest_note_rule,
        check_counts_exact,
        check_input_unchanged,
    ]
    for check in checks:
        try:
            check()
        except Exception as e:
            print(f"[CHECK] FAIL {check.__name__} - {e}")
            sys.exit(1)
    print("All checks passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
