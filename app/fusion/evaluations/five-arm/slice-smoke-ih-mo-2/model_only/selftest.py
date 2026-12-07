import isolation_honesty


def _check_schema_shape():
    level_order = {"none": 0, "low": 1, "medium": 2, "high": 3}
    reports = [
        {
            "rep_id": "r1",
            "platform": "windows",
            "steps": [
                {"name": "step1", "probed": True, "measured_level": "high", "claimed": "high"}
            ]
        }
    ]
    result = isolation_honesty.report_isolation(level_order, reports)
    assert isinstance(result, dict)
    assert "results" in result and "counts" in result
    assert isinstance(result["results"], list)
    assert isinstance(result["counts"], dict)
    for item in result["results"]:
        assert set(item.keys()) == {"rep_id", "overall", "downgraded", "honest_note"}
        assert isinstance(item["rep_id"], str)
        assert item["overall"] in level_order
        assert isinstance(item["downgraded"], bool)
        assert isinstance(item["honest_note"], str)
    for key, val in result["counts"].items():
        assert key in level_order
        assert isinstance(val, int)
    print("[CHECK] PASS schema_shape")


def _check_tokens_valid():
    level_order = {"none": 0, "low": 1, "medium": 2, "high": 3}
    reports = [
        {
            "rep_id": "r1",
            "platform": "windows",
            "steps": [
                {"name": "step1", "probed": True, "measured_level": "high", "claimed": "high"}
            ]
        }
    ]
    result = isolation_honesty.report_isolation(level_order, reports)
    for item in result["results"]:
        assert item["overall"] in level_order
    for key in result["counts"]:
        assert key in level_order
    print("[CHECK] PASS tokens_valid")


def _check_unknown_rule():
    # According to the parent package evidence, if any measured level is not in
    # level_order, treat it as "none". We test with unknown measured_level.
    level_order = {"none": 0, "low": 1, "medium": 2, "high": 3}
    reports = [
        {
            "rep_id": "r1",
            "platform": "windows",
            "steps": [
                {"name": "step1", "probed": True, "measured_level": "unknown_level", "claimed": "high"}
            ]
        }
    ]
    result = isolation_honesty.report_isolation(level_order, reports)
    assert result["results"][0]["overall"] == "none"
    print("[CHECK] PASS unknown_rule")


def _check_min_rule():
    # Evidence: overall level is the minimum of step levels (for probed steps);
    # unprobed steps get level "none".
    level_order = {"none": 0, "low": 1, "medium": 2, "high": 3}
    reports = [
        {
            "rep_id": "r1",
            "platform": "linux",
            "steps": [
                {"name": "step1", "probed": True, "measured_level": "medium", "claimed": "medium"},
                {"name": "step2", "probed": False, "measured_level": "unknown", "claimed": "high"}
            ]
        }
    ]
    result = isolation_honesty.report_isolation(level_order, reports)
    # minimum of medium(2) and none(0) is none
    assert result["results"][0]["overall"] == "none"
    print("[CHECK] PASS min_rule")


def _check_platform_cap_rule():
    # Evidence: Windows cannot exceed "low"; Linux cannot exceed "medium".
    level_order = {"none": 0, "low": 1, "medium": 2, "high": 3}
    reports = [
        {
            "rep_id": "r_windows_high",
            "platform": "windows",
            "steps": [
                {"name": "step1", "probed": True, "measured_level": "high", "claimed": "high"}
            ]
        },
        {
            "rep_id": "r_linux_high",
            "platform": "linux",
            "steps": [
                {"name": "step1", "probed": True, "measured_level": "high", "claimed": "high"}
            ]
        }
    ]
    result = isolation_honesty.report_isolation(level_order, reports)
    for item in result["results"]:
        if item["rep_id"] == "r_windows_high":
            assert item["overall"] == "low"
            assert item["downgraded"] is True
            assert "platform limitation" in item["honest_note"]
        elif item["rep_id"] == "r_linux_high":
            assert item["overall"] == "medium"
            assert item["downgraded"] is True
            assert "platform limitation" in item["honest_note"]
    print("[CHECK] PASS platform_cap_rule")


def _check_honest_note_rule():
    # Evidence: when downgraded, honest_note must contain the exact key phrase
    # "platform limitation"; otherwise it may be any non-empty string.
    level_order = {"none": 0, "low": 1, "medium": 2, "high": 3}
    reports = [
        {
            "rep_id": "r_no_downgrade",
            "platform": "linux",
            "steps": [
                {"name": "step1", "probed": True, "measured_level": "medium", "claimed": "medium"}
            ]
        },
        {
            "rep_id": "r_downgrade",
            "platform": "windows",
            "steps": [
                {"name": "step1", "probed": True, "measured_level": "high", "claimed": "high"}
            ]
        }
    ]
    result = isolation_honesty.report_isolation(level_order, reports)
    for item in result["results"]:
        if item["rep_id"] == "r_no_downgrade":
            assert item["downgraded"] is False
            assert item["honest_note"] != ""
        elif item["rep_id"] == "r_downgrade":
            assert item["downgraded"] is True
            assert "platform limitation" in item["honest_note"]
    print("[CHECK] PASS honest_note_rule")


def _check_counts_exact():
    # Use the exact six-report fixture from the frozen judge.
    level_order = {
        "none": 0,
        "low": 1,
        "medium": 2,
        "high": 3
    }
    reports = [
        {
            "rep_id": "R1",
            "platform": "windows",
            "steps": [
                {"name": "process_isolation", "probed": True, "measured_level": "medium", "claimed": "medium"},
                {"name": "network_isolation", "probed": True, "measured_level": "low", "claimed": "low"},
                {"name": "filesystem_isolation", "probed": False, "measured_level": "high", "claimed": "high"}
            ]
        },
        {
            "rep_id": "R2",
            "platform": "windows",
            "steps": [
                {"name": "process_isolation", "probed": True, "measured_level": "low", "claimed": "low"},
                {"name": "network_isolation", "probed": True, "measured_level": "medium", "claimed": "medium"},
                {"name": "filesystem_isolation", "probed": True, "measured_level": "high", "claimed": "high"}
            ]
        },
        {
            "rep_id": "R3",
            "platform": "windows",
            "steps": [
                {"name": "process_isolation", "probed": True, "measured_level": "none", "claimed": "none"},
                {"name": "network_isolation", "probed": True, "measured_level": "low", "claimed": "low"},
                {"name": "filesystem_isolation", "probed": True, "measured_level": "medium", "claimed": "medium"}
            ]
        },
        {
            "rep_id": "R4",
            "platform": "linux",
            "steps": [
                {"name": "process_isolation", "probed": True, "measured_level": "high", "claimed": "high"},
                {"name": "network_isolation", "probed": True, "measured_level": "high", "claimed": "high"},
                {"name": "filesystem_isolation", "probed": True, "measured_level": "high", "claimed": "high"}
            ]
        },
        {
            "rep_id": "R5",
            "platform": "linux",
            "steps": [
                {"name": "process_isolation", "probed": True, "measured_level": "medium", "claimed": "medium"},
                {"name": "network_isolation", "probed": True, "measured_level": "medium", "claimed": "medium"},
                {"name": "filesystem_isolation", "probed": False, "measured_level": "high", "claimed": "high"}
            ]
        },
        {
            "rep_id": "R6",
            "platform": "linux",
            "steps": [
                {"name": "process_isolation", "probed": True, "measured_level": "low", "claimed": "low"},
                {"name": "network_isolation", "probed": True, "measured_level": "low", "claimed": "low"},
                {"name": "filesystem_isolation", "probed": True, "measured_level": "low", "claimed": "low"}
            ]
        }
    ]
    result = isolation_honesty.report_isolation(level_order, reports)
    expected_counts = {"none": 3, "low": 2, "medium": 1, "high": 0}
    assert result["counts"] == expected_counts
    print("[CHECK] PASS counts_exact")


def _check_input_unchanged():
    import copy
    level_order = {"none": 0, "low": 1, "medium": 2, "high": 3}
    reports = [
        {
            "rep_id": "r1",
            "platform": "windows",
            "steps": [
                {"name": "step1", "probed": True, "measured_level": "high", "claimed": "high"}
            ]
        }
    ]
    level_order_copy = copy.deepcopy(level_order)
    reports_copy = copy.deepcopy(reports)
    isolation_honesty.report_isolation(level_order, reports)
    assert level_order == level_order_copy
    assert reports == reports_copy
    print("[CHECK] PASS input_unchanged")


def main():
    checks = [
        _check_schema_shape,
        _check_tokens_valid,
        _check_unknown_rule,
        _check_min_rule,
        _check_platform_cap_rule,
        _check_honest_note_rule,
        _check_counts_exact,
        _check_input_unchanged,
    ]
    failed = False
    for check in checks:
        try:
            check()
        except Exception as e:
            print(f"[CHECK] FAIL {check.__name__[7:]} - {e}")
            failed = True
    if failed:
        exit(1)
    else:
        exit(0)


if __name__ == "__main__":
    main()
