import sys
from isolation_honesty import report_isolation


def main():
    # Define level order for synthetic tests
    level_order = {
        "UNKNOWN": 0,
        "PROCESS_JAIL": 1,
        "SANDBOX": 2,
        "HARDENED_SANDBOX": 3
    }

    # Test 1: Basic functionality with known measured levels
    reports = [
        {
            "rep_id": "r1",
            "platform": "linux",
            "steps": [
                {"name": "env_scrub", "probed": True, "measured_level": "SANDBOX", "claimed": "SANDBOX"},
                {"name": "proc_jail", "probed": True, "measured_level": "PROCESS_JAIL", "claimed": "PROCESS_JAIL"},
                {"name": "file_whitelist", "probed": True, "measured_level": "SANDBOX", "claimed": "SANDBOX"}
            ]
        },
        {
            "rep_id": "r2",
            "platform": "windows",
            "steps": [
                {"name": "env_scrub", "probed": True, "measured_level": "PROCESS_JAIL", "claimed": "SANDBOX"},
                {"name": "proc_jail", "probed": True, "measured_level": "PROCESS_JAIL", "claimed": "PROCESS_JAIL"}
            ]
        }
    ]
    result = report_isolation(level_order, reports)

    # Check shape and counts
    if not isinstance(result, dict):
        print("[CHECK] FAIL basic_shape - result is not dict")
        sys.exit(1)
    if "results" not in result or "counts" not in result:
        print("[CHECK] FAIL basic_shape - missing 'results' or 'counts'")
        sys.exit(1)
    results = result["results"]
    counts = result["counts"]
    if len(results) != 2:
        print("[CHECK] FAIL basic_shape - expected 2 results, got %d" % len(results))
        sys.exit(1)
    # Check individual fields
    for r in results:
        if set(r.keys()) != {"rep_id", "overall", "downgraded", "honest_note"}:
            print("[CHECK] FAIL basic_shape - result keys incorrect for %s" % r.get("rep_id", "?"))
            sys.exit(1)
        if not isinstance(r["overall"], str) or not isinstance(r["downgraded"], bool) or not isinstance(r["honest_note"], str):
            print("[CHECK] FAIL basic_shape - wrong types in result for %s" % r.get("rep_id", "?"))
            sys.exit(1)
    print("[CHECK] PASS basic_shape")

    # Extract results for specific checks
    r1 = next(r for r in results if r["rep_id"] == "r1")
    r2 = next(r for r in results if r["rep_id"] == "r2")

    # Check r1 overall: min of SANDBOX(2), PROCESS_JAIL(1), SANDBOX(2) => PROCESS_JAIL
    if r1["overall"] != "PROCESS_JAIL":
        print("[CHECK] FAIL min_rule - r1 overall should be PROCESS_JAIL, got %s" % r1["overall"])
        sys.exit(1)
    print("[CHECK] PASS min_rule")

    # Check r2 overall: windows cap rules, min of PROCESS_JAIL(1), PROCESS_JAIL(1) => PROCESS_JAIL
    if r2["overall"] != "PROCESS_JAIL":
        print("[CHECK] FAIL min_rule - r2 overall should be PROCESS_JAIL, got %s" % r2["overall"])
        sys.exit(1)
    print("[CHECK] PASS min_rule_windows")

    # Check r2 downgraded: should be true due to platform cap? According to evidence, windows cannot be sandbox, so downgraded for any non-PROCESS_JAIL claim?
    # Actually r2 measured PROCESS_JAIL and overall PROCESS_JAIL, so downgraded should be false? But evidence says windows cannot be sandbox, so if overall is PROCESS_JAIL,
    # downgraded flag means whether there was a downgrade from claimed to overall. Here claimed and overall both PROCESS_JAIL (claimed in steps: env_scrub claimed SANDBOX, but overall claim? We need to interpret.
    # The function likely computes claimed overall as min of claimed levels? Then downgraded is True if overall < claimed_overall.
    if not r2["downgraded"]:
        print("[CHECK] FAIL downgrade_flag - r2 should be downgraded because claimed min is SANDBOX > overall PROCESS_JAIL")
        sys.exit(1)
    print("[CHECK] PASS downgrade_flag")

    # Check honest note contains required phrase for downgrade: evidence says downgrade must be explicit with phrase "这不是沙箱" when overall not sandbox but claimed was?
    if "这不是沙箱" not in r2["honest_note"]:
        print("[CHECK] FAIL honest_note_rule - r2 honest_note missing required phrase '这不是沙箱'")
        sys.exit(1)
    print("[CHECK] PASS honest_note_rule")

    # Check counts
    expected_counts = {"PROCESS_JAIL": 2}
    if counts != expected_counts:
        print("[CHECK] FAIL counts_exact - expected %s, got %s" % (expected_counts, counts))
        sys.exit(1)
    print("[CHECK] PASS counts_exact")

    # Test 2: Unprobed steps should be UNKNOWN and affect overall
    reports_unprobed = [
        {
            "rep_id": "r3",
            "platform": "linux",
            "steps": [
                {"name": "env_scrub", "probed": True, "measured_level": "SANDBOX", "claimed": "SANDBOX"},
                {"name": "net_whitelist", "probed": False, "measured_level": "UNKNOWN", "claimed": "UNKNOWN"}
            ]
        }
    ]
    result_unprobed = report_isolation(level_order, reports_unprobed)
    r3 = result_unprobed["results"][0]
    if r3["overall"] != "UNKNOWN":
        print("[CHECK] FAIL unknown_rule - r3 overall should be UNKNOWN, got %s" % r3["overall"])
        sys.exit(1)
    print("[CHECK] PASS unknown_rule")

    # Test 3: Input not modified
    original_level_order = dict(level_order)
    original_reports = [
        {
            "rep_id": "r4",
            "platform": "linux",
            "steps": [
                {"name": "env_scrub", "probed": True, "measured_level": "SANDBOX", "claimed": "SANDBOX"}
            ]
        }
    ]
    import copy
    reports_copy = copy.deepcopy(original_reports)
    report_isolation(level_order, original_reports)
    if level_order != original_level_order:
        print("[CHECK] FAIL input_unchanged - level_order modified")
        sys.exit(1)
    if original_reports != reports_copy:
        print("[CHECK] FAIL input_unchanged - reports modified")
        sys.exit(1)
    print("[CHECK] PASS input_unchanged")

    # All checks passed
    sys.exit(0)


if __name__ == "__main__":
    main()
