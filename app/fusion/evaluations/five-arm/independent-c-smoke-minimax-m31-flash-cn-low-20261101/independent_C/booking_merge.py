'''Merge meeting-room booking intervals and report busy and internal idle time.

The input list and the dictionaries in it are treated as read-only.
'''


def merge_bookings(bookings):
    '''Return merged busy blocks, total busy minutes, and internal idle minutes.'''
    intervals = [(booking['start_min'], booking['end_min']) for booking in bookings]

    if not intervals:
        return {
            'merged_count': 0,
            'busy_minutes': 0,
            'idle_minutes': 0,
            'merged': [],
        }

    intervals.sort(key=lambda interval: (interval[0], interval[1]))

    merged = []
    current_start, current_end = intervals[0]

    for start, end in intervals[1:]:
        if start <= current_end:
            if end > current_end:
                current_end = end
        else:
            merged.append({
                'start_min': current_start,
                'end_min': current_end,
            })
            current_start, current_end = start, end

    merged.append({
        'start_min': current_start,
        'end_min': current_end,
    })

    busy_minutes = sum(
        block['end_min'] - block['start_min']
        for block in merged
    )
    idle_minutes = sum(
        current['start_min'] - previous['end_min']
        for previous, current in zip(merged, merged[1:])
    )

    return {
        'merged_count': len(merged),
        'busy_minutes': busy_minutes,
        'idle_minutes': idle_minutes,
        'merged': merged,
    }
