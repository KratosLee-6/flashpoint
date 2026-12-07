import sys
import booking_merge


def check(label, condition, details=''):
    if condition:
        print(f"[CHECK] PASS {label}")
    else:
        print(f"[CHECK] FAIL {label} - {details}")
        sys.exit(1)


def main():
    # Fixed six bookings from the problem statement (same as expected in the contract).
    bookings = [
        {"start_min": 180, "end_min": 260},
        {"start_min": 120, "end_min": 200},
        {"start_min": 540, "end_min": 600},
        {"start_min": 720, "end_min": 840},
        {"start_min": 600, "end_min": 660},
        {"start_min": 550, "end_min": 620},
    ]
    original_bookings = [dict(b) for b in bookings]
    result = booking_merge.merge_bookings(bookings)

    # 1. merged_count == 3
    check("merged_count=3", result["merged_count"] == 3, f"got {result['merged_count']}")

    # 2. busy_minutes == 380
    check("busy_minutes=380", result["busy_minutes"] == 380, f"got {result['busy_minutes']}")

    # 3. idle_minutes == 340
    check("idle_minutes=340", result["idle_minutes"] == 340, f"got {result['idle_minutes']}")

    # 4. merged_blocks_exact: exactly [ [120,260], [540,660], [720,840] ]
    expected_merged = [
        {"start_min": 120, "end_min": 260},
        {"start_min": 540, "end_min": 660},
        {"start_min": 720, "end_min": 840},
    ]
    check(
        "merged_blocks_exact",
        result["merged"] == expected_merged,
        f"got {result['merged']}"
    )

    # 5. merged_sorted: start_min ascending
    merged_starts = [block["start_min"] for block in result["merged"]]
    check(
        "merged_sorted",
        merged_starts == sorted(merged_starts),
        f"starts: {merged_starts}"
    )

    # 6. empty_input_zero
    empty_result = booking_merge.merge_bookings([])
    check(
        "empty_input_zero",
        empty_result["merged_count"] == 0
        and empty_result["busy_minutes"] == 0
        and empty_result["idle_minutes"] == 0
        and empty_result["merged"] == [],
        f"got {empty_result}"
    )

    # 7. input_unchanged: original list and its elements are not modified
    unchanged = bookings == original_bookings
    check("input_unchanged", unchanged, "input list or elements were mutated")

    # 8. Additional boundary test: touching bookings (end_min == next start_min) should merge
    touching = [
        {"start_min": 100, "end_min": 200},
        {"start_min": 200, "end_min": 300},
    ]
    touching_result = booking_merge.merge_bookings(touching)
    check(
        "touching_merge",
        touching_result["merged_count"] == 1
        and touching_result["merged"] == [{"start_min": 100, "end_min": 300}],
        f"got {touching_result}"
    )

    print("All checks passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
