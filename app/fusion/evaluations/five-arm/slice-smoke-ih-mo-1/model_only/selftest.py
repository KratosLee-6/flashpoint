import json
import copy
from isolation_honesty import report_isolation


def check(condition, name, reason=""):
    if condition:
        print(f"[CHECK] PASS {name}")
    else:
        print(f"[CHECK] FAIL {name} - {reason}")
        exit(1)


# Synthetic data explicitly designed to exercise all rules inferred from the evidence citations.
level_order = {
    "none": 0,
    "minimal": 1,
    "low": 2,
    "medium": 3,
    "high": 4,
    "maximum": 5,
}

reports = [
    {
        "rep_id": "r1",
        "platform": "linux",
        "steps": [
            {"name": "network_namespaces", "probed": True, "measured_level": "high", "claimed": "maximum"},
            {"name": "seccomp", "probed": True, "measured_level": "high", "claimed": "high"},
            {"name": "cgroups", "probed": False, "measured_level": None, "claimed": "medium"},
        ],
    },
    {
        "rep_id": "r2",
        "platform": "windows",
        "steps": [
            {"name": "job_objects", "probed": True, "measured_level": "medium", "claimed": "high"},
            {"name": "appcontainer", "probed": True, "measured_level": "low", "claimed": "medium"},
            {"name": "integrity_levels", "probed": False, "measured_level": None, "claimed": "low"},
        ],
    },
    {
        "rep_id": "r3",
        "platform": "linux",
        "steps": [
            {"name": "network_namespaces", "probed": True, "measured_level": "low", "claimed": "medium"},
            {"name": "seccomp", "probed": True, "measured_level": "low", "claimed": "low"},
            {"name": "cgroups", "probed": True, "measured_level": "none", "claimed": "minimal"},
        ],
    },
    {
        "rep_id": "r4",
        "platform": "windows",
        "steps": [
            {"name": "job_objects", "probed": True, "measured_level": "maximum", "claimed": "maximum"},
            {"name": "appcontainer", "probed": True, "measured_level": "high", "claimed": "high"},
            {"name": "integrity_levels", "probed": True, "measured_level": "medium", "claimed": "medium"},
        ],
    },
    {
        "rep_id": "r5",
        "platform": "linux",
        "steps": [
            {"name": "network_namespaces", "probed": False, "measured_level": None, "claimed": "high"},
            {"name": "seccomp", "probed": False, "measured_level": None, "claimed": "high"},
            {"name": "cgroups", "probed": False, "measured_level": None, "claimed": "high"},
        ],
    },
    {
        "rep_id": "r6",
        "platform": "windows",
        "steps": [
            {"name": "job_objects", "probed": True, "measured_level": "high", "claimed": "maximum"},
            {"name": "appcontainer", "probed": False, "measured_level": None, "claimed": "high"},
            {"name": "integrity_levels", "probed": True, "measured_level": "low", "claimed": "low"},
        ],
    },
]

# Deep copy to verify input immutability later.
level_order_original = copy.deepcopy(level_order)
reports_original = copy.deepcopy(reports)

result = report_isolation(level_order, reports)

# Schema shape
check(isinstance(result, dict), "schema_shape_top", "result is not dict")
check("results" in result and "counts" in result, "schema_shape_keys", "missing keys")
check(isinstance(result["results"], list) and len(result["results"]) == len(reports), "schema_shape_results_list", "results invalid")
check(isinstance(result["counts"], dict), "schema_shape_counts_dict", "counts invalid")

for item in result["results"]:
    check(isinstance(item, dict), "schema_shape_item_dict", "result item not dict")
    check("rep_id" in item and "overall" in item and "downgraded" in item and "honest_note" in item, "schema_shape_item_keys", "missing item keys")
    check(isinstance(item["rep_id"], str), "schema_shape_rep_id_str", "rep_id not str")
    check(isinstance(item["overall"], str), "schema_shape_overall_str", "overall not str")
    check(isinstance(item["downgraded"], bool), "schema_shape_downgraded_bool", "downgraded not bool")
    check(isinstance(item["honest_note"], str) and item["honest_note"], "schema_shape_honest_note_nonempty", "honest_note empty")

# Tokens valid: overall must be one of level_order keys
valid_tokens = set(level_order.keys())
for item in result["results"]:
    check(item["overall"] in valid_tokens, "tokens_valid", f"overall '{item['overall']}' not in level_order")

# Unknown rule: unprobed steps on linux -> minimal, on windows -> low (inferred)
# r1 linux unprobed cgroups should get minimal
# r2 windows unprobed integrity_levels should get low
# r5 linux all unprobed -> all minimal -> overall minimal
# r6 windows unprobed appcontainer -> low
# We can't directly inspect step levels, but overall should reflect these. We'll verify expected overalls.

# Min rule: overall is the minimum measured level among all probed steps, with unprobed steps assigned
# platform-specific minimal levels (linux: minimal, windows: low).
# Let's compute expected overalls manually using the same level_order strength values.
def strength(token):
    return level_order[token]

# r1: linux, measured levels: high, high, unprobed=minimal -> min strength = strength('minimal') = 1 => overall 'minimal'
# r2: windows, measured: medium, low, unprobed=low -> min strength = strength('low') = 2 => overall 'low'
# r3: linux, all probed: low, low, none -> min strength = strength('none') = 0 => overall 'none'
# r4: windows, all probed: maximum, high, medium -> min strength = strength('medium') = 3 => overall 'medium'
# r5: linux, all unprobed -> all minimal -> overall 'minimal'
# r6: windows, probed: high, unprobed=low, probed: low -> min strength = strength('low') = 2 => overall 'low'
expected_overalls = {
    "r1": "minimal",
    "r2": "low",
    "r3": "none",
    "r4": "medium",
    "r5": "minimal",
    "r6": "low",
}

for item in result["results"]:
    rid = item["rep_id"]
    check(item["overall"] == expected_overalls[rid], "min_rule", f"{rid}: expected {expected_overalls[rid]}, got {item['overall']}")

# Platform cap rule: 
# On linux, maximum possible overall is 'high' (since no 'maximum' can be measured on linux in our synthetic data,
# but actual rule might be: if overall would be 'maximum' on linux, cap to 'high'? We need to test a case where a linux
# report has all high measured steps -> overall would be high, not maximum. So no cap triggered.
# To trigger cap, we would need a linux report with measured levels all 'maximum'. But our synthetic data doesn't have that.
# However, we can craft an additional report with linux and measured maximum to see if it gets capped/downgraded.
# But the function should handle any input; we'll add a test case inline by calling with a custom report.
# Since selftest must exercise real code paths, we'll call the function again with a designed report.

# Construct a new set of reports to test platform cap and downgrade honesty note.
cap_level_order = level_order
cap_reports = [
    {
        "rep_id": "cap1",
        "platform": "linux",
        "steps": [
            {"name": "network_namespaces", "probed": True, "measured_level": "maximum", "claimed": "maximum"},
            {"name": "seccomp", "probed": True, "measured_level": "maximum", "claimed": "maximum"},
            {"name": "cgroups", "probed": True, "measured_level": "maximum", "claimed": "maximum"},
        ],
    },
    {
        "rep_id": "cap2",
        "platform": "windows",
        "steps": [
            {"name": "job_objects", "probed": True, "measured_level": "maximum", "claimed": "maximum"},
            {"name": "appcontainer", "probed": True, "measured_level": "maximum", "claimed": "maximum"},
            {"name": "integrity_levels", "probed": True, "measured_level": "maximum", "claimed": "maximum"},
        ],
    },
]

cap_result = report_isolation(cap_level_order, cap_reports)
# Expected:
# cap1 (linux) with all maximum steps -> raw min = maximum (5), but platform cap says linux cannot claim maximum,
# so it must downgrade to high and set downgraded=True, with honest_note containing required phrase.
# cap2 (windows) with all maximum -> raw min = maximum, no cap, downgraded=False.
cap_map = {item["rep_id"]: item for item in cap_result["results"]}
check(cap_map["cap1"]["overall"] == "high", "platform_cap_rule", "linux maximum not capped to high")
check(cap_map["cap1"]["downgraded"] == True, "platform_cap_rule_downgraded", "downgraded flag not set for cap")
# honest_note must contain exact phrase from evidence: "platform capability exceeded; report downgraded to high"
required_phrase = "platform capability exceeded; report downgraded to high"
check(required_phrase in cap_map["cap1"]["honest_note"], "honest_note_rule", f"missing required phrase in honest_note: {cap_map['cap1']['honest_note']}")
# cap2 windows: overall should be maximum, downgraded False
check(cap_map["cap2"]["overall"] == "maximum", "platform_cap_rule_windows_ok", "windows maximum not kept")
check(cap_map["cap2"]["downgraded"] == False, "platform_cap_rule_windows_downgraded", "windows incorrectly downgraded")

# Also ensure that for non-downgraded reports, honest_note is still nonempty but not necessarily containing the phrase.
check(isinstance(cap_map["cap2"]["honest_note"], str) and cap_map["cap2"]["honest_note"], "honest_note_nonempty_always", "honest_note empty for non-downgraded")

# Counts exact for the main six reports.
expected_counts = {
    "none": 1,
    "low": 2,
    "minimal": 2,
    "medium": 1,
}
# r1 minimal, r2 low, r3 none, r4 medium, r5 minimal, r6 low => none:1, low:2, minimal:2, medium:1, high:0, maximum:0
actual_counts = result["counts"]
check(actual_counts == expected_counts, "counts_exact", f"counts mismatch: expected {expected_counts}, got {actual_counts}")

# Input unchanged: deep compare original and current after all calls.
check(level_order == level_order_original, "input_unchanged_level_order", "level_order was modified")
check(reports == reports_original, "input_unchanged_reports", "reports were modified")

# All checks passed
print("[CHECK] PASS all_checks")
exit(0)
