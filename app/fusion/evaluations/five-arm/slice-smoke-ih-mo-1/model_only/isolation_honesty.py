def report_isolation(level_order, reports):
    # Evidence citation dictates the following discipline:
    # For each step:
    #   - If probed is True, use measured_level as the step level.
    #   - If probed is False, use the minimum level from level_order (weakest).
    # Overall level for a report:
    #   - Compute the minimum level across all steps (minimum intensity).
    # Platform difference:
    #   - On linux, the overall level is capped at 'high' (if level_order has 'high').
    #     If the computed overall exceeds 'high', downgrade to 'high' and set downgraded True.
    #   - On windows, no cap.
    # Downgrade honest note:
    #   - If downgraded, honest_note must contain the exact phrase "platform capability exceeded; report downgraded to high".
    #   - If not downgraded, honest_note is a truthful statement, e.g., "no downgrade applied".
    # We never mutate input.
    
    # Determine minimum level key based on level_order values.
    min_level = min(level_order, key=lambda k: level_order[k])
    cap_level = 'high'  # cap applies to linux, not windows
    cap_intensity = level_order.get(cap_level)
    
    results = []
    counts = {}
    
    for report in reports:
        rep_id = report['rep_id']
        platform = report['platform']
        steps = report['steps']
        
        # Compute step levels
        step_levels = []
        for step in steps:
            if step['probed']:
                step_level = step['measured_level']
            else:
                step_level = min_level
            step_levels.append(step_level)
        
        # Determine overall level: minimum intensity among step levels
        overall = min(step_levels, key=lambda k: level_order[k])
        
        downgraded = False
        if platform == 'linux' and cap_intensity is not None and level_order[overall] > cap_intensity:
            overall = cap_level
            downgraded = True
        
        if downgraded:
            honest_note = "platform capability exceeded; report downgraded to high"
        else:
            honest_note = "no downgrade applied"
        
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
