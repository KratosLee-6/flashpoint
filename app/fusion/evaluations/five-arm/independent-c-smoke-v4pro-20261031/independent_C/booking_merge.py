import copy

def merge_bookings(bookings):
    """
    Merge overlapping or adjacent booking intervals and compute busy/idle minutes.

    Args:
        bookings: List of dicts with integer keys 'start_min' and 'end_min'
                  (0 <= start_min < end_min <= 1440). Order arbitrary.

    Returns:
        dict with keys:
            merged_count (int): number of merged blocks
            busy_minutes (int): total busy minutes
            idle_minutes (int): total idle minutes between busy blocks (excluding edges)
            merged (list of dict): merged blocks [{'start_min': int, 'end_min': int}]
                                   sorted by start_min

        Empty input returns merged_count=0, busy_minutes=0, idle_minutes=0, merged=[]

        Does not modify input list or its elements.
    """
    if not bookings:
        return {
            "merged_count": 0,
            "busy_minutes": 0,
            "idle_minutes": 0,
            "merged": []
        }

    # Create a shallow copy of the list and sort by start_min, then end_min.
    # Sorting a copy doesn't modify the original list or its elements.
    sorted_bookings = sorted(bookings, key=lambda b: (b['start_min'], b['end_min']))

    merged = []
    current_start = sorted_bookings[0]['start_min']
    current_end = sorted_bookings[0]['end_min']

    for booking in sorted_bookings[1:]:
        start = booking['start_min']
        end = booking['end_min']

        # Merge if overlapping or adjacent (including equal start/end)
        if start <= current_end:
            if end > current_end:
                current_end = end
        else:
            merged.append({'start_min': current_start, 'end_min': current_end})
            current_start = start
            current_end = end

    merged.append({'start_min': current_start, 'end_min': current_end})

    # Compute busy and idle minutes
    busy_minutes = sum(block['end_min'] - block['start_min'] for block in merged)
    idle_minutes = 0
    for i in range(1, len(merged)):
        idle_minutes += merged[i]['start_min'] - merged[i-1]['end_min']

    return {
        "merged_count": len(merged),
        "busy_minutes": busy_minutes,
        "idle_minutes": idle_minutes,
        "merged": merged
    }