import sys
from isolation_honesty import report_isolation


def check_schema_shape():
    level_order = {"UNKNOWN": 0, "ENV_CLEAN": 1, "PROCESS_JAIL": 2, "SANDBOX": 3}
    reports = [
        {
            "rep_id": "r1",
            "platform": "linux",
            "steps": [
                {"name": "env_scrub", "probed": True, "measured_level": "ENV_CLEAN", "claimed": "SANDBOX"},
                {"name": "proc_jail", "probed": True, "measured_level": "PROCESS_JAIL", "claimed": "PROCESS_JAIL"},
            ],
        }
    ]
    result = report_isolation(level_order, reports)
    assert isinstance(result, dict), "top-level result must be dict"
    assert "results" in result and "counts" in result, "results and counts keys missing"
    assert isinstance(result["results"], list), "results must be list"
    assert isinstance(result["counts"], dict), "counts must be dict"
    for item in result["results"]:
        assert isinstance(item, dict), "each result item must be dict"
        assert set(item.keys()) == {"rep_id", "overall", "downgraded", "honest_note"}, f"unexpected keys {item.keys()}"
        assert isinstance(item["rep_id"], str)
        assert isinstance(item["overall"], str)
        assert isinstance(item["downgraded"], bool)
        assert isinstance(item["honest_note"], str)
        assert item["honest_note"], "honest_note must be non-empty"
    print("[CHECK] PASS schema_shape")


def check_tokens_valid():
    level_order = {"A": 1, "B": 2, "C": 3}
    reports = [
        {"rep_id": "r", "platform": "linux", "steps": [{"name": "s", "probed": True, "measured_level": "A", "claimed": "B"}]}
    ]
    result = report_isolation(level_order, reports)
    overall = result["results"][0]["overall"]
    assert overall in level_order, f"overall '{overall}' not in level_order"
    for count_key in result["counts"]:
        assert count_key in level_order, f"counts key '{count_key}' not in level_order"
    print("[CHECK] PASS tokens_valid")


def check_unknown_rule():
    level_order = {"UNKNOWN": 0, "KNOWN": 1}
    reports = [
        {
            "rep_id": "r_unknown",
            "platform": "linux",
            "steps": [
                {"name": "probe_unprobed", "probed": False, "measured_level": "KNOWN", "claimed": "KNOWN"},
                {"name": "probe_known", "probed": True, "measured_level": "KNOWN", "claimed": "KNOWN"},
            ],
        }
    ]
    result = report_isolation(level_order, reports)
    overall = result["results"][0]["overall"]
    assert overall == "UNKNOWN", f"expected UNKNOWN for unprobed step, got {overall}"
    print("[CHECK] PASS unknown_rule")


def check_min_rule():
    level_order = {"LOW": 1, "MID": 2, "HIGH": 3}
    reports = [
        {
            "rep_id": "r_min",
            "platform": "linux",
            "steps": [
                {"name": "high_step", "probed": True, "measured_level": "HIGH", "claimed": "HIGH"},
                {"name": "low_step", "probed": True, "measured_level": "LOW", "claimed": "LOW"},
            ],
        }
    ]
    result = report_isolation(level_order, reports)
    overall = result["results"][0]["overall"]
    assert overall == "LOW", f"expected LOW as min, got {overall}"
    print("[CHECK] PASS min_rule")


def check_platform_cap_rule():
    level_order = {"UNKNOWN": 0, "ENV_CLEAN": 1, "PROCESS_JAIL": 2, "SANDBOX": 3}
    # Windows cannot achieve SANDBOX; expect downgrade and explicit note
    reports = [
        {
            "rep_id": "r_win",
            "platform": "windows",
            "steps": [
                {"name": "env", "probed": True, "measured_level": "ENV_CLEAN", "claimed": "ENV_CLEAN"},
                {"name": "proc", "probed": True, "measured_level": "PROCESS_JAIL", "claimed": "PROCESS_JAIL"},
                {"name": "sandbox", "probed": True, "measured_level": "SANDBOX", "claimed": "SANDBOX"},
            ],
        }
    ]
    result = report_isolation(level_order, reports)
    item = result["results"][0]
    assert item["downgraded"] is True, "Windows with SANDBOX measured should be downgraded"
    assert "这不是沙箱" in item["honest_note"], "honest_note must contain explicit downgrade phrase"
    assert item["overall"] != "SANDBOX", "overall must not be SANDBOX on Windows"
    print("[CHECK] PASS platform_cap_rule")


def check_honest_note_rule():
    level_order = {"UNKNOWN": 0, "ENV_CLEAN": 1, "PROCESS_JAIL": 2, "SANDBOX": 3}
    reports = [
        {
            "rep_id": "r_note",
            "platform": "windows",
            "steps": [
                {"name": "env", "probed": True, "measured_level": "ENV_CLEAN", "claimed": "ENV_CLEAN"},
                {"name": "proc", "probed": True, "measured_level": "PROCESS_JAIL", "claimed": "PROCESS_JAIL"},
            ],
        }
    ]
    result = report_isolation(level_order, reports)
    item = result["results"][0]
    assert item["honest_note"], "honest_note must be non-empty"
    if item["downgraded"]:
        assert "这不是沙箱" in item["honest_note"], "downgraded note must contain key phrase"
    print("[CHECK] PASS honest_note_rule")


def check_counts_exact():
    level_order = {"A": 1, "B": 2}
    reports = [
        {"rep_id": "r1", "platform": "linux", "steps": [{"name": "s", "probed": True, "measured_level": "A", "claimed": "A"}]},
        {"rep_id": "r2", "platform": "linux", "steps": [{"name": "s", "probed": True, "measured_level": "B", "claimed": "B"}]},
        {"rep_id": "r3", "platform": "linux", "steps": [{"name": "s", "probed": True, "measured_level": "A", "claimed": "A"}]},
    ]
    result = report_isolation(level_order, reports)
    counts = result["counts"]
    assert counts.get("A") == 2, f"expected 2 A, got {counts.get('A')}"
    assert counts.get("B") == 1, f"expected 1 B, got {counts.get('B')}"
    print("[CHECK] PASS counts_exact")


def check_input_unchanged():
    level_order = {"LOW": 1, "HIGH": 2}
    reports = [
        {
            "rep_id": "r_unchanged",
            "platform": "linux",
            "steps": [
                {"name": "step1", "probed": True, "measured_level": "LOW", "claimed": "HIGH"},
                {"name": "step2", "probed": False, "measured_level": "HIGH", "claimed": "LOW"},
            ],
        }
    ]
    # deep copy for comparison
    import copy
    level_order_copy = copy.deepcopy(level_order)
    reports_copy = copy.deepcopy(reports)
    report_isolation(level_order, reports)
    assert level_order == level_order_copy, "level_order was modified"
    assert reports == reports_copy, "reports were modified"
    print("[CHECK] PASS input_unchanged")


def main():
    checks = [
        ("schema_shape", check_schema_shape),
        ("tokens_valid", check_tokens_valid),
        ("unknown_rule", check_unknown_rule),
        ("min_rule", check_min_rule),
        ("platform_cap_rule", check_platform_cap_rule),
        ("honest_note_rule", check_honest_note_rule),
        ("counts_exact", check_counts_exact),
        ("input_unchanged", check_input_unchanged),
    ]
    failed = False
    for name, func in checks:
        try:
            func()
        except Exception as e:
            print(f"[CHECK] FAIL {name} - {e}")
            failed = True
    if failed:
        sys.exit(1)
    else:
        sys.exit(0)


if __name__ == "__main__":
    main()
