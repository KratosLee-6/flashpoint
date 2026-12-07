"""
Isolation honesty reporter (derived slice).

Determines the overall isolation level from a set of reports according to
discipline extracted from parent evidence.  The rules are intentionally not
stated in the interface contract; they are implemented here from the evidence
quotes.

Key discipline:
- A step that was not probed contributes UNKNOWN.
- The overall level of a report is the minimum level among its steps.
- Windows cannot have a level stronger than PROCESS_JAIL (i.e., anything
  stronger than PROCESS_JAIL measured or claimed on Windows is capped to
  PROCESS_JAIL).
- If such a cap is applied, the report must be marked downgraded and the
  honest_note must contain the exact phrase "这不是沙箱".
"""

from typing import Any


def report_isolation(level_order: dict[str, int], reports: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Process isolation reports and return overall levels per report plus a
    count of final levels.

    `level_order` maps level names to integer strengths; only used for
    comparison (min).  `reports` is a list of dictionaries with keys:
        rep_id, platform, steps
    Each step is a dict with keys:
        name, probed, measured_level, claimed

    Returns a dict with:
        results: list of per-report dicts with keys rep_id, overall,
                 downgraded, honest_note
        counts: dict mapping overall level to count of reports with that level
    """

    # We must not modify inputs. Copy reports shallowly; we will not mutate
    # any step dictionaries.
    reports_copy = [rep for rep in reports]  # not strictly necessary, but avoid any mutation

    results: list[dict[str, Any]] = []

    for rep in reports_copy:
        rep_id = rep["rep_id"]
        platform = rep["platform"]
        steps = rep["steps"]

        # Per-step effective levels
        step_levels: list[str] = []
        for step in steps:
            if step.get("probed"):
                # Measured level is authoritative; claimed is ignored.
                level = step.get("measured_level")
            else:
                # Not probed: unknown
                level = "UNKNOWN"
            step_levels.append(level)

        # Overall = weakest (minimum) among step levels
        # UNKNOWN is typically weakest if present in level_order, but ensure
        # we handle missing UNKNOWN in level_order.
        if step_levels:
            # Find minimum using level_order values; if a level is missing,
            # we need a fallback. Since UNKNOWN should be present, but be safe.
            def level_value(lvl):
                return level_order.get(lvl, -10**9)  # missing treated as weakest
            overall_initial = min(step_levels, key=level_value)
        else:
            overall_initial = "UNKNOWN"

        overall = overall_initial
        downgraded = False
        honest_note_parts: list[str] = []

        # Platform-based capping for Windows.
        # From evidence: Windows actual capability ceiling is PROCESS_JAIL.
        # If the overall level is stronger than PROCESS_JAIL (i.e., has higher
        # strength value in level_order than PROCESS_JAIL), it must be capped
        # to PROCESS_JAIL, and we must set downgraded and include the required
        # phrase.
        if platform.lower() == "windows":
            process_jail_value = level_order.get("PROCESS_JAIL")
            overall_value = level_order.get(overall, -10**9)
            # If PROCESS_JAIL is defined and overall is stronger than it
            # (stronger = higher value), cap it.
            if process_jail_value is not None and overall_value > process_jail_value:
                overall = "PROCESS_JAIL"
                downgraded = True
                # We need to include the exact phrase "这不是沙箱" in the note.
                honest_note_parts.append(
                    "环境净化 + 进程围栏。**这不是沙箱**：Windows 上文件读与网络白名单拿不到（要 ACL / WFP）。沙箱能力需要 macOS sandbox-exec 或 Linux Landlock。"
                )
        
        # If no downgrade note yet, but overall is not SANDBOX, we must be honest
        # by clearly stating it is not a sandbox. The required phrase is
        # "这不是沙箱" for any situation where we are not claiming full sandbox.
        if not honest_note_parts and overall != "SANDBOX":
            # Determine if this is due to platform cap or just weak measurements.
            # In all cases, we add the exact phrase to be safe.
            honest_note_parts.append("这不是沙箱")
        
        # Build honest_note if not already set by downgrade logic.
        if not honest_note_parts:
            if downgraded:
                # Should not happen because downgraded only set above with note,
                # but keep for safety.
                honest_note_parts.append("降级。")
            else:
                # Provide a minimal non-empty note.
                honest_note_parts.append("按实测各步取最弱环节。")

        honest_note = " ".join(honest_note_parts)

        results.append({
            "rep_id": rep_id,
            "overall": overall,
            "downgraded": downgraded,
            "honest_note": honest_note
        })

    # Count final overall levels
    counts: dict[str, int] = {}
    for res in results:
        lvl = res["overall"]
        counts[lvl] = counts.get(lvl, 0) + 1

    return {
        "results": results,
        "counts": counts
    }
