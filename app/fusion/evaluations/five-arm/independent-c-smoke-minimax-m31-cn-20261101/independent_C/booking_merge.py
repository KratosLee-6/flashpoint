"""Merge meeting-room booking intervals and calculate busy and idle minutes."""


def merge_bookings(bookings):
    """Return merged booking blocks and their busy/idle minute totals.

    Overlapping or touching intervals are merged. The input list and its
    dictionaries are not modified.
    """
    ordered = sorted(
        (dict(booking) for booking in bookings),
        key=lambda booking: (booking["start_min"], booking["end_min"]),
    )

    merged = []
    for booking in ordered:
        start = booking["start_min"]
        end = booking["end_min"]
        if not merged or start > merged[-1]["end_min"]:
            merged.append({"start_min": start, "end_min": end})
        elif end > merged[-1]["end_min"]:
            merged[-1]["end_min"] = end

    busy_minutes = sum(block["end_min"] - block["start_min"] for block in merged)
    idle_minutes = sum(
        merged[index]["start_min"] - merged[index - 1]["end_min"]
        for index in range(1, len(merged))
    )

    return {
        "merged_count": len(merged),
        "busy_minutes": busy_minutes,
        "idle_minutes": idle_minutes,
        "merged": merged,
    }
