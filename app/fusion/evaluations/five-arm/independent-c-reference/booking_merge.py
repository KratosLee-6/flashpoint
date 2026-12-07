"""参考实现：会议室预订区间合并（独立 C 切片 booking-merge-window-v1）。

仅用于判分器可执行门槛：冻结判分器必须在这个真实可运行的包上
真的执行过全部 check，才算「会测」。
"""
from __future__ import annotations


def merge_bookings(bookings):
    items = sorted(
        ((int(b["start_min"]), int(b["end_min"])) for b in bookings),
        key=lambda pair: (pair[0], pair[1]))
    merged = []
    for start, end in items:
        if merged and start <= merged[-1][1]:
            if end > merged[-1][1]:
                merged[-1][1] = end
        else:
            merged.append([start, end])
    busy = sum(end - start for start, end in merged)
    idle = sum(merged[i + 1][0] - merged[i][1] for i in range(len(merged) - 1))
    return {
        "merged_count": len(merged),
        "busy_minutes": busy,
        "idle_minutes": idle,
        "merged": [{"start_min": s, "end_min": e} for s, e in merged],
    }
