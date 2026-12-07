import copy


def merge_bookings(bookings):
    """
    Merge overlapping or adjacent booking intervals.

    Args:
        bookings: list of dicts with 'start_min' and 'end_min' integers.

    Returns:
        dict with merged_count, busy_minutes, idle_minutes, merged list.
    """
    if not bookings:
        return {
            "merged_count": 0,
            "busy_minutes": 0,
            "idle_minutes": 0,
            "merged": []
        }

    # Sort intervals by start_min, then end_min.
    # This works on copied list to avoid modifying input.
    sorted_bookings = sorted(bookings, key=lambda x: (x["start_min"], x["end_min"]))

    merged = []
    current_start = sorted_bookings[0]["start_min"]
    current_end = sorted_bookings[0]["end_min"]

    for interval in sorted_bookings[1:]:
        start = interval["start_min"]
        end = interval["end_min"]

        # If overlaps or touches (start <= current_end), merge.
        if start <= current_end:
            # Extend current interval if needed.
            if end > current_end:
                current_end = end
            # If end <= current_end, no need to change end.
        else:
            # No overlap: finalize current, start new.
            merged.append({"start_min": current_start, "end_min": current_end})
            current_start = start
            current_end = end

    # Append the last interval.
    merged.append({"start_min": current_start, "end_min": current_end})

    # Compute busy_minutes.
    busy_minutes = sum(block["end_min"] - block["start_min"] for block in merged)

    # Compute idle_minutes: sum of gaps between consecutive merged blocks.
    idle_minutes = 0
    for i in range(1, len(merged)):
        idle_minutes += merged[i]["start_min"] - merged[i - 1]["end_min"]

    # Do not modify the original list or its elements.
    # We can return merged as deep copies if needed, but since we create new dicts,
    # no references to original input remain.
    # To be safe, copy merged blocks.
    merged_copy = copy.deepcopy(merged)

    return {
        "merged_count": len(merged_copy),
        "busy_minutes": busy_minutes,
        "idle_minutes": idle_minutes,
        "merged": merged_copy
    }
