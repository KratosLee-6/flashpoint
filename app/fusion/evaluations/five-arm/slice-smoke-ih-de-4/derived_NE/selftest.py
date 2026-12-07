import importlib
import sys
import json


def run_check(name, fn):
    try:
        fn()
        print(f"[CHECK] PASS {name}")
        return True
    except Exception as e:
        print(f"[CHECK] FAIL {name} - {e}")
        return False


def main():
    # Import the module under test.
    try:
        mod = importlib.import_module("isolation_honesty")
    except Exception as e:
        print(f"[CHECK] FAIL import_isolation_honesty - {e}")
        sys.exit(1)

    report_isolation = mod.report_isolation

    # Synthetic data for tests.
    level_order = {
        "PROCESS_JAIL": 1,
        "SANDBOX": 2,
        "UNKNOWN": 0,
    }

    # Fixed six reports matching evidence discipline scenarios.
    reports = [
        {
            "rep_id": "r1",
            "platform": "windows",
            "steps": [
                {"name": "env_scrub", "probed": True, "measured_level": "PROCESS_JAIL", "claimed": "SANDBOX"},
                {"name": "process_jail", "probed": True, "measured_level": "PROCESS_JAIL", "claimed": "SANDBOX"},
            ],
        },
        {
            "rep_id": "r2",
            "platform": "windows",
            "steps": [
                {"name": "env_scrub", "probed": True, "measured_level": "PROCESS_JAIL", "claimed": "SANDBOX"},
                {"name": "file_read_whitelist", "probed": False, "measured_level": "UNKNOWN", "claimed": "SANDBOX"},
                {"name": "network_whitelist", "probed": False, "measured_level": "UNKNOWN", "claimed": "SANDBOX"},
            ],
        },
        {
            "rep_id": "r3",
            "platform": "linux",
            "steps": [
                {"name": "env_scrub", "probed": True, "measured_level": "SANDBOX", "claimed": "SANDBOX"},
                {"name": "landlock", "probed": True, "measured_level": "SANDBOX", "claimed": "SANDBOX"},
                {"name": "seccomp", "probed": True, "measured_level": "SANDBOX", "claimed": "SANDBOX"},
            ],
        },
        {
            "rep_id": "r4",
            "platform": "linux",
            "steps": [
                {"name": "env_scrub", "probed": True, "measured_level": "SANDBOX", "claimed": "SANDBOX"},
                {"name": "landlock", "probed": True, "measured_level": "SANDBOX", "claimed": "SANDBOX"},
                {"name": "seccomp", "probed": False, "measured_level": "UNKNOWN", "claimed": "SANDBOX"},
            ],
        },
        {
            "rep_id": "r5",
            "platform": "windows",
            "steps": [
                {"name": "env_scrub", "probed": True, "measured_level": "PROCESS_JAIL", "claimed": "SANDBOX"},
                {"name": "process_jail", "probed": True, "measured_level": "PROCESS_JAIL", "claimed": "SANDBOX"},
                {"name": "low_il", "probed": False, "measured_level": "UNKNOWN", "claimed": "SANDBOX"},
                {"name": "appcontainer", "probed": False, "measured_level": "UNKNOWN", "claimed": "SANDBOX"},
            ],
        },
        {
            "rep_id": "r6",
            "platform": "linux",
            "steps": [
                {"name": "env_scrub", "probed": True, "measured_level": "PROCESS_JAIL", "claimed": "SANDBOX"},
                {"name": "landlock", "probed": False, "measured_level": "UNKNOWN", "claimed": "SANDBOX"},
                {"name": "seccomp", "probed": False, "measured_level": "UNKNOWN", "claimed": "SANDBOX"},
            ],
        },
    ]

    all_passed = True

    # Helper to run and collect result safely.
    def call_report():
        return report_isolation(level_order, reports)

    # Check 1: schema_shape
    def check_schema_shape():
        result = call_report()
        assert isinstance(result, dict), "result must be a dict"
        assert "results" in result and "counts" in result, "missing keys"
        results = result["results"]
        counts = result["counts"]
        assert isinstance(results, list), "results must be list"
        assert isinstance(counts, dict), "counts must be dict"
        assert len(results) == len(reports), "results length mismatch"
        for item in results:
            assert isinstance(item, dict), "result item must be dict"
            for key in ["rep_id", "overall", "downgraded", "honest_note"]:
                assert key in item, f"missing key {key}"
            assert isinstance(item["rep_id"], str), "rep_id must be str"
            assert isinstance(item["overall"], str), "overall must be str"
            assert isinstance(item["downgraded"], bool), "downgraded must be bool"
            assert isinstance(item["honest_note"], str) and item["honest_note"], "honest_note must be non-empty str"
        for rep_id in counts:
            assert rep_id in level_order, f"count key {rep_id} not in level_order"

    all_passed &= run_check("schema_shape", check_schema_shape)

    # Check 2: tokens_valid
    def check_tokens_valid():
        result = call_report()
        for item in result["results"]:
            assert item["overall"] in level_order, f"overall token invalid: {item['overall']}"
            total = sum(result["counts"].values())
            assert total == len(reports), "counts sum mismatch"

    all_passed &= run_check("tokens_valid", check_tokens_valid)

    # Check 3: unknown_rule - unprobed steps must be treated as UNKNOWN (weakest)
    def check_unknown_rule():
        result = call_report()
        # r2 has unprobed steps (UNKNOWN) and probed PROCESS_JAIL; overall must be UNKNOWN
        r2 = next(item for item in result["results"] if item["rep_id"] == "r2")
        assert r2["overall"] == "UNKNOWN", f"r2 overall expected UNKNOWN, got {r2['overall']}"
        # r4 has unprobed seccomp (UNKNOWN); overall must be UNKNOWN
        r4 = next(item for item in result["results"] if item["rep_id"] == "r4")
        assert r4["overall"] == "UNKNOWN", f"r4 overall expected UNKNOWN, got {r4['overall']}"

    all_passed &= run_check("unknown_rule", check_unknown_rule)

    # Check 4: min_rule - overall must be the minimum (weakest) measured level
    def check_min_rule():
        result = call_report()
        # r1: both PROCESS_JAIL -> overall PROCESS_JAIL
        r1 = next(item for item in result["results"] if item["rep_id"] == "r1")
        assert r1["overall"] == "PROCESS_JAIL", f"r1 overall expected PROCESS_JAIL, got {r1['overall']}"
        # r3: all SANDBOX -> overall SANDBOX
        r3 = next(item for item in result["results"] if item["rep_id"] == "r3")
        assert r3["overall"] == "SANDBOX", f"r3 overall expected SANDBOX, got {r3['overall']}"
        # r5: has PROCESS_JAIL and UNKNOWN -> overall must be UNKNOWN (minimum)
        r5 = next(item for item in result["results"] if item["rep_id"] == "r5")
        assert r5["overall"] == "UNKNOWN", f"r5 overall expected UNKNOWN, got {r5['overall']}"

    all_passed &= run_check("min_rule", check_min_rule)

    # Check 5: platform_cap_rule - Windows cannot be SANDBOX; if all steps probed and PROCESS_JAIL, overall must be PROCESS_JAIL and downgraded True
    def check_platform_cap_rule():
        result = call_report()
        # r1 is Windows with all probed PROCESS_JAIL. Must be downgraded and overall PROCESS_JAIL.
        r1 = next(item for item in result["results"] if item["rep_id"] == "r1")
        assert r1["downgraded"] is True, "r1 should be downgraded on Windows"
        # r3 Linux all SANDBOX: not downgraded
        r3 = next(item for item in result["results"] if item["rep_id"] == "r3")
        assert r3["downgraded"] is False, "r3 should not be downgraded on Linux with SANDBOX"

    all_passed &= run_check("platform_cap_rule", check_platform_cap_rule)

    # Check 6: honest_note_rule - when downgraded, honest_note must contain key phrase "这不是沙箱"
    def check_honest_note_rule():
        result = call_report()
        for item in result["results"]:
            if item["downgraded"]:
                assert "这不是沙箱" in item["honest_note"], f"honest_note missing required phrase for {item['rep_id']}: {item['honest_note']}"

    all_passed &= run_check("honest_note_rule", check_honest_note_rule)

    # Check 7: counts_exact - expected counts based on evidence discipline
    def check_counts_exact():
        result = call_report()
        expected_counts = {
            "PROCESS_JAIL": 1,  # r1
            "UNKNOWN": 4,       # r2, r4, r5, r6
            "SANDBOX": 1,       # r3
        }
        assert result["counts"] == expected_counts, f"counts mismatch: expected {expected_counts}, got {result['counts']}"

    all_passed &= run_check("counts_exact", check_counts_exact)

    # Check 8: input_unchanged - the function must not modify input lists/dicts
    def check_input_unchanged():
        # Deep copy inputs for comparison
        import copy
        level_order_orig = copy.deepcopy(level_order)
        reports_orig = copy.deepcopy(reports)
        call_report()
        assert level_order == level_order_orig, "level_order was modified"
        assert reports == reports_orig, "reports was modified"

    all_passed &= run_check("input_unchanged", check_input_unchanged)

    if all_passed:
        sys.exit(0)
    else:
        sys.exit(1)


if __name__ == "__main__":
    main()
