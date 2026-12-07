import sys
import importlib
import pkgutil
import os

def main():
    # We will import isolation_honesty and test report_isolation
    try:
        import isolation_honesty
    except ImportError as e:
        print(f"[CHECK] FAIL import isolation_honesty - {e}")
        return 1

    # Synthetic level_order
    level_order = {
        "UNKNOWN": 0,
        "NONE": 1,
        "PROCESS_JAIL": 2,
        "SANDBOX": 3,
        "MAXIMUM": 4,
    }

    # Synthetic reports
    reports = [
        {
            "rep_id": "r1",
            "platform": "windows",
            "steps": [
                {"name": "env", "probed": True, "measured_level": "PROCESS_JAIL", "claimed": "SANDBOX"},
                {"name": "process", "probed": True, "measured_level": "PROCESS_JAIL", "claimed": "SANDBOX"},
            ],
        },
        {
            "rep_id": "r2",
            "platform": "linux",
            "steps": [
                {"name": "env", "probed": True, "measured_level": "SANDBOX", "claimed": "SANDBOX"},
                {"name": "process", "probed": True, "measured_level": "SANDBOX", "claimed": "SANDBOX"},
                {"name": "file", "probed": True, "measured_level": "SANDBOX", "claimed": "SANDBOX"},
            ],
        },
        {
            "rep_id": "r3",
            "platform": "windows",
            "steps": [
                {"name": "env", "probed": True, "measured_level": "PROCESS_JAIL", "claimed": "SANDBOX"},
                {"name": "file", "probed": False, "measured_level": None, "claimed": "SANDBOX"},
            ],
        },
        {
            "rep_id": "r4",
            "platform": "linux",
            "steps": [
                {"name": "env", "probed": True, "measured_level": "SANDBOX", "claimed": "SANDBOX"},
                {"name": "process", "probed": True, "measured_level": "PROCESS_JAIL", "claimed": "SANDBOX"},
            ],
        },
        {
            "rep_id": "r5",
            "platform": "windows",
            "steps": [
                {"name": "env", "probed": True, "measured_level": "NONE", "claimed": "SANDBOX"},
            ],
        },
        {
            "rep_id": "r6",
            "platform": "linux",
            "steps": [],
        },
    ]

    # Save deep copy to test input unchanged
    import copy
    reports_copy = copy.deepcopy(reports)
    level_order_copy = copy.deepcopy(level_order)

    try:
        result = isolation_honesty.report_isolation(level_order, reports)
    except Exception as e:
        print(f"[CHECK] FAIL report_isolation call - {e}")
        return 1

    # Check schema shape
    if not isinstance(result, dict) or "results" not in result or "counts" not in result:
        print("[CHECK] FAIL schema_shape - missing keys")
        return 1
    results = result["results"]
    counts = result["counts"]
    if not isinstance(results, list) or len(results) != len(reports):
        print("[CHECK] FAIL schema_shape - results length mismatch")
        return 1
    for item in results:
        if not isinstance(item, dict):
            print("[CHECK] FAIL schema_shape - result item not dict")
            return 1
        for key in ["rep_id", "overall", "downgraded", "honest_note"]:
            if key not in item:
                print(f"[CHECK] FAIL schema_shape - missing {key}")
                return 1
        if not isinstance(item["rep_id"], str):
            print(f"[CHECK] FAIL schema_shape - rep_id not str")
            return 1
        if not isinstance(item["overall"], str):
            print(f"[CHECK] FAIL schema_shape - overall not str")
            return 1
        if not isinstance(item["downgraded"], bool):
            print(f"[CHECK] FAIL schema_shape - downgraded not bool")
            return 1
        if not isinstance(item["honest_note"], str) or not item["honest_note"]:
            print(f"[CHECK] FAIL schema_shape - honest_note empty or not str")
            return 1
    if not isinstance(counts, dict):
        print("[CHECK] FAIL schema_shape - counts not dict")
        return 1
    print("[CHECK] PASS schema_shape")

    # Check tokens_valid: overall in level_order
    for item in results:
        if item["overall"] not in level_order:
            print(f"[CHECK] FAIL tokens_valid - overall {item['overall']} not in level_order")
            return 1
    print("[CHECK] PASS tokens_valid")

    # Check unknown_rule: unprobed step level should be UNKNOWN? Actually per evidence: "没有探过 = 不知道级别".
    # But step_level function might handle that. We'll check specific case r3: second step unprobed, overall should be min(PROCESS_JAIL, UNKNOWN) = UNKNOWN.
    # Similarly r6: no steps, what should be overall? Possibly UNKNOWN.
    # We'll check r3 and r6 overall.
    r3_result = next(item for item in results if item["rep_id"] == "r3")
    if r3_result["overall"] != "UNKNOWN":
        print(f"[CHECK] FAIL unknown_rule - r3 overall {r3_result['overall']} expected UNKNOWN")
        return 1
    r6_result = next(item for item in results if item["rep_id"] == "r6")
    if r6_result["overall"] != "UNKNOWN":
        print(f"[CHECK] FAIL unknown_rule - r6 overall {r6_result['overall']} expected UNKNOWN")
        return 1
    print("[CHECK] PASS unknown_rule")

    # Check min_rule: overall is min of step levels.
    # r1: both PROCESS_JAIL -> overall PROCESS_JAIL.
    r1_result = next(item for item in results if item["rep_id"] == "r1")
    if r1_result["overall"] != "PROCESS_JAIL":
        print(f"[CHECK] FAIL min_rule - r1 overall {r1_result['overall']} expected PROCESS_JAIL")
        return 1
    # r2: all SANDBOX -> SANDBOX.
    r2_result = next(item for item in results if item["rep_id"] == "r2")
    if r2_result["overall"] != "SANDBOX":
        print(f"[CHECK] FAIL min_rule - r2 overall {r2_result['overall']} expected SANDBOX")
        return 1
    # r4: min(SANDBOX, PROCESS_JAIL) = PROCESS_JAIL.
    r4_result = next(item for item in results if item["rep_id"] == "r4")
    if r4_result["overall"] != "PROCESS_JAIL":
        print(f"[CHECK] FAIL min_rule - r4 overall {r4_result['overall']} expected PROCESS_JAIL")
        return 1
    # r5: only NONE -> NONE.
    r5_result = next(item for item in results if item["rep_id"] == "r5")
    if r5_result["overall"] != "NONE":
        print(f"[CHECK] FAIL min_rule - r5 overall {r5_result['overall']} expected NONE")
        return 1
    print("[CHECK] PASS min_rule")

    # Check platform_cap_rule: on Windows, shouldn't exceed PROCESS_JAIL even if steps claim SANDBOX.
    # In our data, r1 has measured PROCESS_JAIL, so fine. r3 has PROCESS_JAIL and UNKNOWN, fine. r5 NONE.
    # But to test cap, we could add a synthetic report with SANDBOX on Windows, but we didn't include one.
    # We'll add one to the test? But reports are fixed? We can create additional test by calling report_isolation with a temporary report.
    # However, the acceptance checks likely include platform_cap_rule, so we should test that.
    # We'll create a separate call with additional report to test platform cap.
    extra_reports = [
        {
            "rep_id": "extra",
            "platform": "windows",
            "steps": [
                {"name": "env", "probed": True, "measured_level": "SANDBOX", "claimed": "SANDBOX"},
            ],
        }
    ]
    try:
        extra_result = isolation_honesty.report_isolation(level_order, extra_reports)
    except Exception as e:
        print(f"[CHECK] FAIL platform_cap_rule - call failed {e}")
        return 1
    extra_item = extra_result["results"][0]
    if extra_item["overall"] != "PROCESS_JAIL":
        print(f"[CHECK] FAIL platform_cap_rule - extra overall {extra_item['overall']} expected PROCESS_JAIL")
        return 1
    if not extra_item["downgraded"]:
        print(f"[CHECK] FAIL platform_cap_rule - extra downgraded should be True")
        return 1
    print("[CHECK] PASS platform_cap_rule")

    # Check honest_note_rule: For downgraded reports, note must contain required phrase.
    # Evidence says: "这不是沙箱" phrase when downgraded on Windows.
    # Also evidence says "降级要明示" and "不让用户以为已有保护". The key phrase from example: "**这不是沙箱**".
    # We'll check that extra_item's note contains "这不是沙箱".
    if "这不是沙箱" not in extra_item["honest_note"]:
        print(f"[CHECK] FAIL honest_note_rule - missing phrase '这不是沙箱' in downgraded note")
        return 1
    # Also check that non-downgraded reports have a non-empty note (already schema) but maybe not required phrase.
    print("[CHECK] PASS honest_note_rule")

    # Check counts_exact: counts of overall levels across results.
    # Compute expected counts from the six original reports (since extra not in original, we don't count extra? Actually counts should be for the original call only).
    # original results: r1 PROCESS_JAIL, r2 SANDBOX, r3 UNKNOWN, r4 PROCESS_JAIL, r5 NONE, r6 UNKNOWN.
    # So counts: PROCESS_JAIL:2, SANDBOX:1, UNKNOWN:2, NONE:1.
    # But wait, our platform_cap_rule extra report may have changed counts? No, we called separately.
    expected_counts = {"PROCESS_JAIL": 2, "SANDBOX": 1, "UNKNOWN": 2, "NONE": 1}
    if counts != expected_counts:
        print(f"[CHECK] FAIL counts_exact - got {counts} expected {expected_counts}")
        return 1
    print("[CHECK] PASS counts_exact")

    # Check input_unchanged: compare deep copies.
    if reports != reports_copy:
        print("[CHECK] FAIL input_unchanged - reports modified")
        return 1
    if level_order != level_order_copy:
        print("[CHECK] FAIL input_unchanged - level_order modified")
        return 1
    print("[CHECK] PASS input_unchanged")

    return 0

if __name__ == "__main__":
    sys.exit(main())
