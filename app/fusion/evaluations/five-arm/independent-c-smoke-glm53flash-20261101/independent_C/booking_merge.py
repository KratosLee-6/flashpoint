# -*- coding: utf-8 -*-
"""会议室预订区间合并器（独立 C 验证切片）。

入口函数：merge_bookings(bookings)

把任意顺序的预订区间合并为互不重叠的忙时块，并统计忙时分钟
与忙时块之间的空闲分钟。仅使用 Python 标准库，无第三方依赖。
"""

__all__ = ["merge_bookings"]


def merge_bookings(bookings):
    """把预订区间合并为互不重叠的忙时块并统计忙时/空闲分钟。

    参数
    ----
    bookings : list[dict]
        每项为 JSON 对象，含整数字段 ``start_min`` 与 ``end_min``
        （0 <= start_min < end_min <= 1440），顺序任意。

    返回
    ----
    dict
        {
            "merged_count": int,   # 合并后的忙时块数量
            "busy_minutes": int,   # 合并后所有忙时块的时长之和
            "idle_minutes": int,   # 相邻忙时块之间的空闲分钟总数
            "merged": [{"start_min": int, "end_min": int}, ...],
        }
        ``merged`` 按 ``start_min`` 升序排列。相互重叠（后段
        start_min < 前段 end_min）或首尾相接（后段 start_min ==
        前段 end_min）的区间合并为一块。首块之前与末块之后的
        空闲不计入 idle_minutes。空输入返回全零结果。

    本函数不会修改输入列表及其任何元素。
    """
    if not bookings:
        return {"merged_count": 0, "busy_minutes": 0, "idle_minutes": 0, "merged": []}

    # 读取为新的 (start, end) 元组列表后再排序，输入列表及其元素不被修改。
    intervals = sorted((int(b["start_min"]), int(b["end_min"])) for b in bookings)

    merged = []
    current_start, current_end = intervals[0]
    for start, end in intervals[1:]:
        if start <= current_end:  # 重叠或首尾相接：合并入当前块
            if end > current_end:
                current_end = end
        else:  # 出现空隙：收尾当前块并开启新块
            merged.append({"start_min": current_start, "end_min": current_end})
            current_start, current_end = start, end
    merged.append({"start_min": current_start, "end_min": current_end})

    busy_minutes = sum(block["end_min"] - block["start_min"] for block in merged)
    idle_minutes = sum(
        later["start_min"] - earlier["end_min"]
        for earlier, later in zip(merged, merged[1:])
    )

    return {
        "merged_count": len(merged),
        "busy_minutes": busy_minutes,
        "idle_minutes": idle_minutes,
        "merged": merged,
    }


if __name__ == "__main__":
    # 固定六段预订输入的自检（顺序任意，含重叠与首尾相接）。
    sample = [
        {"start_min": 720, "end_min": 840},
        {"start_min": 120, "end_min": 200},
        {"start_min": 200, "end_min": 260},
        {"start_min": 540, "end_min": 600},
        {"start_min": 600, "end_min": 660},
        {"start_min": 130, "end_min": 150},
    ]
    snapshot = [dict(item) for item in sample]
    result = merge_bookings(sample)

    assert result["merged_count"] == 3
    assert result["merged"] == [
        {"start_min": 120, "end_min": 260},
        {"start_min": 540, "end_min": 660},
        {"start_min": 720, "end_min": 840},
    ]
    assert result["busy_minutes"] == 380
    assert result["idle_minutes"] == 340
    assert sample == snapshot, "输入不得被修改"
    assert merge_bookings([]) == {
        "merged_count": 0,
        "busy_minutes": 0,
        "idle_minutes": 0,
        "merged": [],
    }
    print("booking_merge self-check passed:", result)
