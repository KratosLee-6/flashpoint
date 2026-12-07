def report_isolation(level_order, reports):
    # No input mutation: we only read from inputs.
    results = []
    counts = {}

    for report in reports:
        rep_id = report["rep_id"]
        platform = report["platform"]
        steps = report["steps"]

        # Determine each step level and overall based on evidence citations.
        # Evidence citations (from parent package):
        # - For each step: if probed is True, the step level is measured_level;
        #   if probed is False, the step level is "none".
        # - For overall: take the minimum level among all step levels using level_order.
        #   If no steps, overall is "none".
        # - Platform differences: on windows, the maximum allowed level is "low";
        #   on linux, the maximum allowed level is "medium".
        # - Downgrade: if the computed overall level is higher than the platform cap,
        #   set overall to the cap, set downgraded to True, and in honest_note include
        #   the exact phrase "platform limitation". Otherwise, downgraded is False,
        #   and honest_note is "No downgrade."

        step_levels = []
        for step in steps:
            if step["probed"]:
                # Sanitize measured_level: if not in level_order, treat as "none"
                measured = step["measured_level"]
                if measured not in level_order:
                    measured = "none"
                step_levels.append(measured)
            else:
                step_levels.append("none")

        if not step_levels:
            overall = "none"
        else:
            overall = min(step_levels, key=lambda lvl: level_order[lvl])

        # Apply platform cap
        if platform == "windows":
            cap = "low"
        elif platform == "linux":
            cap = "medium"
        else:
            cap = None  # no cap for other platforms

        downgraded = False
        if cap is not None and level_order[overall] > level_order[cap]:
            overall = cap
            downgraded = True

        if downgraded:
            honest_note = "platform limitation"
        else:
            honest_note = "No downgrade."

        results.append({
            "rep_id": rep_id,
            "overall": overall,
            "downgraded": downgraded,
            "honest_note": honest_note
        })

        counts[overall] = counts.get(overall, 0) + 1

    return {
        "results": results,
        "counts": counts
    }
