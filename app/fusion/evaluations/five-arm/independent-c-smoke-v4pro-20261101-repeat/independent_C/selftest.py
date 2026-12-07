import json
from booking_merge import merge_bookings


def check_merged_blocks_exact(result):
    expected = [
        {"start_min": 120, "end_min": 260},
        {"start_min": 540, "end_min": 660},
        {"start_min": 720, "end_min": 840},
    ]
    return result["merged"] == expected


def check_empty_input_zero(result):
    return (
        result["merged_count"] == 0
        and result["busy_minutes"] == 0
        and result["idle_minutes"] == 0
        and result["merged"] == []
    )


def check_input_unchanged(original, after):
    return original == after


def main():
    # Fixed input as per contract
    bookings = [
        {"start_min": 600, "end_min": 660},
        {"start_min": 120, "end_min": 180},
        {"start_min": 540, "end_min": 600},
        {"start_min": 180, "end_min": 240},
        {"start_min": 720, "end_min": 780},
        {"start_min": 240, "end_min": 260},
        {"start_min": 780, "end_min": 840},
    ]

    # Deep copy for input mutation check
    import copy
    original_bookings = copy.deepcopy(bookings)

    # Call the real function
    result = merge_bookings(bookings)

    # Checks
    checks = []

    # 1. merged_count
    if result["merged_count"] == 3:
        checks.append(("merged_count=3", True, ""))
    else:
        checks.append(("merged_count=3", False, f"got {result['merged_count']}"))

    # 2. busy_minutes
    if result["busy_minutes"] == 380:
        checks.append(("busy_minutes=380", True, ""))
    else:
        checks.append(("busy_minutes=380", False, f"got {result['busy_minutes']}"))

    # 3. idle_minutes
    if result["idle_minutes"] == 340:
        checks.append(("idle_minutes=340", True, ""))
    else:
        checks.append(("idle_minutes=340", False, f"got {result['idle_minutes']}"))

    # 4. merged blocks exact
    ok = check_merged_blocks_exact(result)
    if ok:
        checks.append(("merged_blocks_exact", True, ""))
    else:
        checks.append(("merged_blocks_exact", False, f"got {result['merged']}"))

    # 5. merged sorted
    merged = result["merged"]
    sorted_flag = all(merged[i]["start_min"] <= merged[i+1]["start_min"] for i in range(len(merged)-1))
    if sorted_flag:
        checks.append(("merged_sorted", True, ""))
    else:
        checks.append(("merged_sorted", False, "not sorted"))

    # 6. empty input
    empty_result = merge_bookings([])
    if check_empty_input_zero(empty_result):
        checks.append(("empty_input_zero", True, ""))
    else:
        checks.append(("empty_input_zero", False, f"got {empty_result}"))

    # 7. input unchanged
    if check_input_unchanged(original_bookings, bookings):
        checks.append(("input_unchanged", True, ""))
    else:
        checks.append(("input_unchanged", False, "input was modified"))

    # Print results
    exit_code = 0
    for name, passed, reason in checks:
        if passed:
            print(f"[CHECK] PASS {name}")
        else:
            print(f"[CHECK] FAIL {name} - {reason}")
            exit_code = 1

    return exit_code


if __name__ == "__main__":
    import sys
    sys.exit(main())
