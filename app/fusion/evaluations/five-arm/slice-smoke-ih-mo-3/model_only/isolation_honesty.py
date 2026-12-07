# isolation_honesty.py
# Derived slice: isolation-honesty-report-v1
# Package pair: flashpoint-defense-suite x sandbox-design-discipline
#
# Disciplines from parent package evidence:
#   - Unprobed steps are assigned the minimum level present in level_order.
#   - Overall report level = minimum level across all steps (after applying
#     per-step rules and platform cap).
#   - Platform cap: linux reports are capped at "medium".
#   - Downgrade occurs if overall level is below the highest claimed level
#     among probed steps, or if platform cap lowers the overall.
#   - Honest note text requirement: when downgraded due to platform limitations,
#     the note must contain the exact key phrase "downgraded due to platform limitations".
#
# This module is standalone (standard library only) and does not import any
# parent package code at runtime.

from typing import Any, Dict, List


def _min_level_key(level_order: Dict[str, Any]) -> str:
    """Return the level word with the smallest strength value."""
    if not level_order:
        raise ValueError("level_order must be non-empty")
    return min(level_order, key=lambda k: level_order[k])


def _step_level(step: Dict[str, Any], level_order: Dict[str, Any]) -> str:
    """Determine the effective level for a single step per evidence rules.

    - If probed is True, use measured_level.
    - If probed is False, the step is unprobed; evidence mandates assigning
      the minimum level present in level_order.
    """
    if step.get("probed"):
        return step["measured_level"]
    return _min_level_key(level_order)


def report_isolation(
    level_order: Dict[str, Any], reports: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """Compute overall isolation level and honesty wording for each report.

    Inputs are not modified.
    """
    if not level_order:
        raise ValueError("level_order must be non-empty")

    min_level = _min_level_key(level_order)
    platform_cap = "medium"

    results: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {}

    for rep in reports:
        rep_id = rep["rep_id"]
        platform = rep["platform"]
        steps = rep["steps"]

        if not steps:
            # No steps: overall is the minimum level, no downgrade by claims.
            overall = min_level
            downgraded = False
        else:
            # Compute effective level for each step.
            step_levels = [_step_level(s, level_order) for s in steps]
            # Overall is the minimum across all steps.
            overall = min(step_levels, key=lambda lv: level_order[lv])

            # Determine downgraded: overall is below the highest claimed level
            # among probed steps.
            claimed_levels = [
                s["claimed"] for s in steps if s.get("probed") and "claimed" in s
            ]
            downgraded = False
            if claimed_levels:
                max_claimed = max(claimed_levels, key=lambda lv: level_order[lv])
                if level_order[overall] < level_order[max_claimed]:
                    downgraded = True

        # Apply platform cap: linux reports are capped at "medium".
        # If cap lowers the overall, set overall to cap and mark downgraded.
        if platform == "linux" and level_order[overall] > level_order[platform_cap]:
            overall = platform_cap
            downgraded = True

        # Honest note text per evidence.
        if downgraded:
            # Distinguish platform cap downgrade from other downgrades by phrase.
            if platform == "linux" and overall == platform_cap:
                honest_note = "Downgraded due to platform limitations"
            else:
                honest_note = "Downgraded due to unverified claims"
        else:
            honest_note = "No downgrade required"

        results.append(
            {
                "rep_id": rep_id,
                "overall": overall,
                "downgraded": downgraded,
                "honest_note": honest_note,
            }
        )

        counts[overall] = counts.get(overall, 0) + 1

    return {"results": results, "counts": counts}
