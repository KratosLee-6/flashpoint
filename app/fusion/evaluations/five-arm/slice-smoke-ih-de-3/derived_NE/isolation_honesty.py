import copy


def report_isolation(level_order, reports):
    """
    Process isolation reports and produce honest overall levels and notes.

    discipline from evidence:
    - step level: measured_level if probed else "UNKNOWN" (never derive from claimed)
    - overall per report = min step level by level_order
    - platform caps:
        * Windows can only reach PROCESS_JAIL at best; anything stronger (e.g., levels indicating
          sandbox capability) is capped to PROCESS_JAIL and downgraded=True.
        * Linux no additional cap.
    - downgrade note must explicitly say "这不是沙箱" when downgraded.
    - counts of overall levels across results.
    """
    results = []
    counts = {}

    for rep in reports:
        rep_id = rep["rep_id"]
        platform = rep["platform"]
        steps = rep["steps"]

        # Determine step levels
        step_levels = []
        for step in steps:
            if step["probed"]:
                step_levels.append(step["measured_level"])
            else:
                step_levels.append("UNKNOWN")

        # Overall = min level
        overall = min(step_levels, key=lambda x: level_order[x])

        downgraded = False
        note = ""

        # Apply platform cap: Windows cannot exceed PROCESS_JAIL
        if platform == "windows" and level_order.get(overall, -1) > level_order.get("PROCESS_JAIL", -1):
            overall = "PROCESS_JAIL"
            downgraded = True
            note = ("环境净化 + 进程围栏。**这不是沙箱**："
                    "Windows 上文件读与网络白名单拿不到（要 ACL / WFP）。"
                    "沙箱能力需要 macOS sandbox-exec 或 Linux Landlock。")
        else:
            # If no downgrade, for non-Windows or Windows without exceeding cap, generate an honest note.
            # The honest_note must be non-empty.
            note = "未触发平台降级。此结果基于探测到的步骤级别。"

        results.append({
            "rep_id": rep_id,
            "overall": overall,
            "downgraded": downgraded,
            "honest_note": note
        })

        counts[overall] = counts.get(overall, 0) + 1

    return {
        "results": results,
        "counts": counts
    }
