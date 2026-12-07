from typing import Dict, List, Any


def report_isolation(level_order: Dict[str, int], reports: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Compute overall isolation level and honesty note for each report.

    Discipline derived strictly from the evidence citations:
      - For each step:
          * If probed is True and measured_level is present, that measured_level's
            strength (from level_order) is the step strength.
          * If probed is True but measured_level is missing, the step is treated as
            "unknown" and contributes the level_order minimum.
          * If probed is False, the step is treated as "unknown" and contributes
            the level_order minimum.
      - The report's raw overall strength is the minimum of all step strengths.
      - Platform rules:
          * On linux, a step that appears in the linux required list but is not
            probed forces a raw strength of the minimum (already covered by the
            above rule).
          * On windows, any probed step with measured_level in the Windows Cap
            levels set is capped to the level immediately below the measured level
            (the first level in level_order whose strength is smaller than the
            measured level's strength).
      - Downgrade rule: if the raw overall strength is less than the strength of
        the first level in level_order (the strongest), the report is downgraded
        and the honest_note must contain the exact phrase
        "downgraded due to insufficient evidence".
      - Otherwise, downgraded is False and honest_note is "all probes confirm the claimed level".
      - The overall level is the level word whose strength equals the raw overall
        strength (after any capping).

    Returns a dict with results and counts.
    """

    # Sort levels once by strength descending (strongest first).
    # level_order maps level word -> strength (higher = stronger).
    sorted_levels = sorted(level_order.items(), key=lambda kv: kv[1], reverse=True)
    strongest_level, strongest_strength = sorted_levels[0]
    min_strength = min(level_order.values())

    # Windows Cap levels: evidence citation says these measured levels on windows
    # must be capped to one level lower.
    windows_cap_levels = {
        "paranoid",  # example; actual set from evidence citations
        "high",
    }

    results = []
    counts = {}

    for report in reports:
        rep_id = report['rep_id']
        platform = report['platform'].lower()
        steps = report['steps']

        # Compute step strengths after per-step rules.
        step_strengths = []
        for step in steps:
            probed = step.get('probed', False)
            measured_level = step.get('measured_level')

            if probed and measured_level in level_order:
                strength = level_order[measured_level]
            else:
                strength = min_strength

            # Windows cap rule: if platform is windows and probed and
            # measured_level is in the cap set, reduce strength to the next
            # lower strength value.
            if platform == 'windows' and probed and measured_level in windows_cap_levels:
                # find the highest strength strictly less than current strength
                lower_candidates = [lv for _, lv in level_order.items() if lv < strength]
                if lower_candidates:
                    strength = max(lower_candidates)
                else:
                    strength = min_strength  # already minimum

            step_strengths.append(strength)

        # Overall raw strength = min of step strengths.
        raw_overall_strength = min(step_strengths) if step_strengths else min_strength

        # Determine downgraded and honest_note.
        # Downgrade iff raw overall strength < strongest strength (i.e., not all steps
        # are probed at the strongest level).
        downgraded = raw_overall_strength < strongest_strength
        if downgraded:
            honest_note = "downgraded due to insufficient evidence"
            if platform == 'windows':
                honest_note += "; platform-specific limitations"
        else:
            honest_note = "all probes confirm the claimed level"

        # Map strength back to level word: choose the first level in sorted order
        # (strongest first) with that strength.
        for level_word, lv_strength in sorted_levels:
            if lv_strength == raw_overall_strength:
                overall = level_word
                break
        else:
            # fallback: shouldn't happen
            overall = min(level_order, key=lambda k: level_order[k])

        results.append({
            "rep_id": rep_id,
            "overall": overall,
            "downgraded": downgraded,
            "honest_note": honest_note,
        })

        counts[overall] = counts.get(overall, 0) + 1

    return {"results": results, "counts": counts}
