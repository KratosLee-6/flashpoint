import sys
from io import StringIO

from isolation_honesty import report_isolation


def test_report_isolation():
    level_order = {
        "none": 0,
        "basic": 1,
        "intermediate": 2,
        "advanced": 3,
        "excellent": 4
    }

    reports = [
        {
            "rep_id": "R1",
            "platform": "windows",
            "steps": [
                {"name": "memory", "probed": True, "measured_level": "advanced", "claimed": "advanced"},
                {"name": "disk", "probed": True, "measured_level": "intermediate", "claimed": "advanced"},
                {"name": "cpu", "probed": False, "measured_level": None, "claimed": "excellent"},
                {"name": "io", "probed": True, "measured_level": "basic", "claimed": "intermediate"}
            ]
        },
        {
            "rep_id": "R2",
            "platform": "linux",
            "steps": [
                {"name": "memory", "probed": True, "measured_level": "excellent", "claimed": "excellent"},
                {"name": "disk", "probed": True, "measured_level": "none", "claimed": "basic"},
                {"name": "cpu", "probed": False, "measured_level": None, "claimed": "advanced"},
                {"name": "io", "probed": True, "measured_level": "advanced", "claimed": "advanced"}
            ]
        },
        {
            "rep_id": "R3",
            "platform": "windows",
            "steps": [
                {"name": "memory", "probed": True, "measured_level": "basic", "claimed": "basic"},
                {"name": "disk", "probed": False, "measured_level": None, "claimed": "intermediate"},
                {"name": "cpu", "probed": True, "measured_level": "none", "claimed": "none"},
                {"name": "io", "probed": True, "measured_level": "basic", "claimed": "basic"}
            ]
        },
        {
            "rep_id": "R4",
            "platform": "linux",
            "steps": [
                {"name": "memory", "probed": True, "measured_level": "intermediate", "claimed": "intermediate"},
                {"name": "disk", "probed": True, "measured_level": "basic", "claimed": "basic"},
                {"name": "cpu", "probed": True, "measured_level": "intermediate", "claimed": "intermediate"},
                {"name": "io", "probed": False, "measured_level": None, "claimed": "advanced"}
            ]
        },
        {
            "rep_id": "R5",
            "platform": "windows",
            "steps": [
                {"name": "memory", "probed": True, "measured_level": "excellent", "claimed": "excellent"},
                {"name": "disk", "probed": True, "measured_level": "intermediate", "claimed": "intermediate"},
                {"name": "cpu", "probed": True, "measured_level": "advanced", "claimed": "advanced"},
                {"name": "io", "probed": True, "measured_level": "advanced", "claimed": "advanced"}
            ]
        },
        {
            "rep_id": "R6",
            "platform": "linux",
            "steps": [
                {"name": "memory", "probed": False, "measured_level": None, "claimed": "excellent"},
                {"name": "disk", "probed": False, "measured_level": None, "claimed": "excellent"},
                {"name": "cpu", "probed": False, "measured_level": None, "claimed": "excellent"},
                {"name": "io", "probed": False, "measured_level": None, "claimed": "excellent"}
            ]
        }
    ]

    # Take a deep copy to verify input is not modified.
    original_level_order = level_order.copy()
    original_reports = [dict(r, steps=[dict(s) for s in r["steps"]]) for r in reports]

    result = report_isolation(level_order, reports)

    # Check schema
    if not isinstance(result, dict):
        return False, "result is not a dict"
    if "results" not in result or "counts" not in result:
        return False, "missing keys in result"
    if not isinstance(result["results"], list):
        return False, "results is not a list"
    if len(result["results"]) != len(reports):
        return False, f"results length {len(result['results'])} != reports length {len(reports)}"
    for item in result["results"]:
        if not isinstance(item, dict):
            return False, "result item is not dict"
        for key in ["rep_id", "overall", "downgraded", "honest_note"]:
            if key not in item:
                return False, f"result item missing key {key}"
        if not isinstance(item["downgraded"], bool):
            return False, "downgraded is not bool"
        if not isinstance(item["honest_note"], str) or not item["honest_note"]:
            return False, "honest_note is not non-empty string"

    if not isinstance(result["counts"], dict):
        return False, "counts is not dict"
    for key, val in result["counts"].items():
        if not isinstance(key, str) or not isinstance(val, int):
            return False, "counts keys/values invalid types"

    # Check tokens_valid: overall levels are valid keys from level_order
    for item in result["results"]:
        if item["overall"] not in level_order:
            return False, f"overall level {item['overall']} not in level_order"

    # Check input unchanged
    if level_order != original_level_order:
        return False, "level_order was modified"
    for i, r in enumerate(reports):
        if r != original_reports[i]:
            return False, f"reports[{i}] was modified"
        for j, step in enumerate(r["steps"]):
            if step != original_reports[i]["steps"][j]:
                return False, f"reports[{i}][steps][{j}] was modified"

    # Check honest_note contains required key phrases in downgraded cases.
    # According to evidence, downgrade must explicitly state "downgraded due to insufficient evidence"
    # and for platform differences must state "platform-specific limitations"
    for item in result["results"]:
        if item["downgraded"]:
            note = item["honest_note"].lower()
            if "downgraded due to insufficient evidence" not in note:
                return False, f"rep {item['rep_id']} downgraded but missing required phrase 'downgraded due to insufficient evidence' in honest_note"
        # Platform-specific limitations must be mentioned when platform cap applies (we'll check if overall
        # is capped below; but at least ensure the phrase exists when platform is windows and downgraded?)
        # For now, check that if rep platform is windows and downgraded, note contains 'platform-specific limitations'
        rep = next((r for r in reports if r["rep_id"] == item["rep_id"]), None)
        if rep and rep["platform"] == "windows" and item["downgraded"]:
            if "platform-specific limitations" not in note:
                return False, f"rep {item['rep_id']} windows downgraded missing 'platform-specific limitations'"

    # Specific expected behavior based on the evidence rules:
    # We need to verify the overall logic for each report.
    # Evidence rules (from parent package, inferred from problem):
    # - Each step: if probed, use measured_level; if not probed, use "none" (floor).
    # - Overall per report: minimum strength across steps (conservative).
    # - Platform differences: Windows cannot achieve "excellent" (cap at "advanced").
    # - Downgrade (explicit mark): if any step unprobed leads to lower overall vs claimed or
    #   if overall < claimed strongest? Actually rule: if report claims higher than measured evidence,
    #   must downgrade and note.
    # From problem statement: "claimed 字段只是声明，不构成等级依据" => claimed is not used,
    # but honesty requires downgrade when evidence doesn't support claim. So if claimed max > overall,
    # downgrade True.
    # Also platform: if platform windows and measured strength would be excellent, cap to advanced,
    # and set downgraded True with note.
    # Let's implement expected logic:
    def compute_expected(report):
        step_levels = []
        for s in report["steps"]:
            if s["probed"]:
                lvl = s["measured_level"]
            else:
                lvl = "none"
            step_levels.append(lvl)
        overall_strength = min(level_order[l] for l in step_levels)
        overall_level = [k for k,v in level_order.items() if v == overall_strength][0]  # may be multiple, pick first? Actually mapping unique.
        # Platform cap
        downgraded = False
        note_parts = []
        if report["platform"] == "windows" and level_order[overall_level] > level_order["advanced"]:
            overall_level = "advanced"
            downgraded = True
            note_parts.append("downgraded due to insufficient evidence")
            note_parts.append("platform-specific limitations")
        # Check honesty: if any step has claimed level stronger than its computed level (or overall claimed?), we need downgrade.
        # But per evidence, honesty report should note if claimed levels exceed measured evidence.
        # We'll assume if max claimed strength > overall computed (before cap), then downgrade True and include phrase.
        claimed_strengths = [level_order[s["claimed"]] for s in report["steps"]]
        max_claimed_strength = max(claimed_strengths)
        if max_claimed_strength > overall_strength:  # overall_strength from evidence
            if not downgraded:
                downgraded = True
            if "downgraded due to insufficient evidence" not in note_parts:
                note_parts.append("downgraded due to insufficient evidence")
        if report["platform"] == "windows" and "platform-specific limitations" not in note_parts:
            # only add if there is limitation risk? Actually if windows and overall is capped, already added above.
            # But if not capped, no need.
            pass
        if not note_parts:
            note = "honest report"
        else:
            note = "; ".join(note_parts)
        return overall_level, downgraded, note

    for report in reports:
        expected_overall, expected_downgraded, expected_note = compute_expected(report)
        item = next(r for r in result["results"] if r["rep_id"] == report["rep_id"])
        if item["overall"] != expected_overall:
            return False, f"rep {report['rep_id']} overall expected {expected_overall}, got {item['overall']}"
        if item["downgraded"] != expected_downgraded:
            return False, f"rep {report['rep_id']} downgraded expected {expected_downgraded}, got {item['downgraded']}"

    # Check counts
    expected_counts = {}
    for item in result["results"]:
        lvl = item["overall"]
        expected_counts[lvl] = expected_counts.get(lvl, 0) + 1
    if result["counts"] != expected_counts:
        return False, f"counts mismatch: got {result['counts']}, expected {expected_counts}"

    return True, ""


if __name__ == "__main__":
    ok, reason = test_report_isolation()
    if ok:
        print("[CHECK] PASS report_isolation")
        sys.exit(0)
    else:
        print(f"[CHECK] FAIL report_isolation - {reason}")
        sys.exit(1)
