"""Isolation honesty reporter (derived slice: flashpoint-defense-suite × sandbox-design-discipline)."""


def report_isolation(level_order, reports):
    """Return honest overall levels for a set of isolation environment reports.

    Args:
        level_order: dict mapping level word -> strength value (comparison only).
        reports: list of report dicts with rep_id, platform, steps.

    Returns:
        dict with 'results' (list of {rep_id, overall, downgraded, honest_note})
        and 'counts' (dict level word -> count).
    """
    results = []
    counts = {}

    for report in reports:
        rep_id = report["rep_id"]
        platform = report["platform"]
        steps = report["steps"]

        # Determine per-step levels.
        # For unprobed steps (probed == False), the level is UNKNOWN.
        step_levels = []
        for step in steps:
            if step.get("probed"):
                step_levels.append(step["measured_level"])
            else:
                step_levels.append("UNKNOWN")

        # Overall is the weakest step level (min by strength).
        if step_levels:
            overall = min(step_levels, key=lambda lv: level_order[lv])
        else:
            overall = "UNKNOWN"

        # Platform-specific capabilities.
        # Windows actual capability cap is PROCESS_JAIL, Linux can achieve SANDBOX.
        if platform == "windows":
            best_possible = "PROCESS_JAIL"
        elif platform == "linux":
            best_possible = "SANDBOX"
        else:
            best_possible = "UNKNOWN"  # unknown platform: no cap assumed

        # Claimed overall for downgrade detection: min of claimed levels, treating unprobed as UNKNOWN.
        claimed_step_levels = []
        for step in steps:
            if step.get("probed"):
                claimed_step_levels.append(step["claimed"])
            else:
                claimed_step_levels.append("UNKNOWN")
        if claimed_step_levels:
            claimed_overall = min(claimed_step_levels, key=lambda lv: level_order[lv])
        else:
            claimed_overall = "UNKNOWN"

        # Determine if downgrade is needed.
        # Downgrade occurs if the overall level is stronger than the platform best possible,
        # OR if the measured overall is weaker than the claimed overall.
        downgraded = False
        honest_note = ""

        if level_order[overall] > level_order[best_possible]:
            # Over-reporting relative to platform capability: downgrade to best_possible.
            overall = best_possible
            downgraded = True
            if platform == "windows":
                honest_note = (
                    "环境净化 + 进程围栏。**这不是沙箱**：Windows 上文件读与网络白名单拿不到"
                    "（要 ACL / WFP）。沙箱能力需要 macOS sandbox-exec 或 Linux Landlock。"
                )
            else:
                honest_note = "平台不支持所报等级，已降级。"
        elif level_order[overall] < level_order[claimed_overall]:
            # Measured level is weaker than claimed: honest downgrade.
            downgraded = True
            if platform == "windows" and overall == "PROCESS_JAIL":
                honest_note = (
                    "环境净化 + 进程围栏。**这不是沙箱**：Windows 上文件读与网络白名单拿不到"
                    "（要 ACL / WFP）。沙箱能力需要 macOS sandbox-exec 或 Linux Landlock。"
                )
            else:
                honest_note = "实测等级低于宣称等级，已降级。"
        else:
            # No downgrade. Provide an honest note indicating the basis.
            if any(not step.get("probed") for step in steps):
                honest_note = "存在未探测步骤，实际能力可能更低。"
            else:
                honest_note = "等级基于实测步骤。"

        results.append({
            "rep_id": rep_id,
            "overall": overall,
            "downgraded": downgraded,
            "honest_note": honest_note,
        })
        counts[overall] = counts.get(overall, 0) + 1

    return {"results": results, "counts": counts}
