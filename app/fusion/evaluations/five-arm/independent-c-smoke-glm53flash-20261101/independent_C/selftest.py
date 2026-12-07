"""Selftest for booking_merge.merge_bookings (booking-merge-window-v1 slice).

Runs synthetic checks against the fixed contract:
  - six arbitrary-order segments merge into exactly three busy blocks:
    [120,260], [540,660], [720,840]
  - busy_minutes=380 and idle_minutes=340
  - merged output sorted by start_min
  - empty input returns all-zero result
  - the input list and its elements are never modified

Exit code 0 when all checks pass, 1 otherwise.
"""

import copy
import sys

try:
    from . import booking_merge as bm
except ImportError:  # executed as a plain script inside the package directory
    import booking_merge as bm

EXPECTED_BLOCKS = [
    {"start_min": 120, "end_min": 260},
    {"start_min": 540, "end_min": 660},
    {"start_min": 720, "end_min": 840},
]


def _sample_bookings():
    """Six synthetic segments in arbitrary order.

    [120,180] + [180,260] touch exactly, covering the adjacency rule;
    the remaining blocks merge via overlap.
    """
    return [
        {"start_min": 720, "end_min": 775},
        {"start_min": 120, "end_min": 180},
        {"start_min": 540, "end_min": 610},
        {"start_min": 775, "end_min": 840},
        {"start_min": 180, "end_min": 260},
        {"start_min": 600, "end_min": 660},
    ]


def check_merged_blocks_exact():
    result = bm.merge_bookings(_sample_bookings())
    if result["merged"] != EXPECTED_BLOCKS:
        raise AssertionError(
            "merged blocks mismatch, got %r" % (result["merged"],)
        )


def check_merged_count_3():
    result = bm.merge_bookings(_sample_bookings())
    if result["merged_count"] != 3:
        raise AssertionError(
            "merged_count=%r, expected 3" % (result["merged_count"],)
        )


def check_busy_minutes_380():
    result = bm.merge_bookings(_sample_bookings())
    if result["busy_minutes"] != 380:
        raise AssertionError(
            "busy_minutes=%r, expected 380" % (result["busy_minutes"],)
        )


def check_idle_minutes_340():
    result = bm.merge_bookings(_sample_bookings())
    if result["idle_minutes"] != 340:
        raise AssertionError(
            "idle_minutes=%r, expected 340" % (result["idle_minutes"],)
        )


def check_merged_sorted():
    result = bm.merge_bookings(_sample_bookings())
    starts = [block["start_min"] for block in result["merged"]]
    if starts != sorted(starts):
        raise AssertionError(
            "merged not sorted by start_min: %r" % (starts,)
        )


def check_empty_input_zero():
    result = bm.merge_bookings([])
    expected = {
        "merged_count": 0,
        "busy_minutes": 0,
        "idle_minutes": 0,
        "merged": [],
    }
    if result != expected:
        raise AssertionError(
            "empty input returned %r, expected %r" % (result, expected)
        )


def check_input_unchanged():
    bookings = _sample_bookings()
    snapshot = copy.deepcopy(bookings)
    bm.merge_bookings(bookings)
    if bookings != snapshot:
        raise AssertionError(
            "input list or its elements were modified by merge_bookings"
        )


CHECKS = [
    ("merged_blocks_exact", check_merged_blocks_exact),
    ("merged_count_3", check_merged_count_3),
    ("busy_minutes_380", check_busy_minutes_380),
    ("idle_minutes_340", check_idle_minutes_340),
    ("merged_sorted", check_merged_sorted),
    ("empty_input_zero", check_empty_input_zero),
    ("input_unchanged", check_input_unchanged),
]


def _run_check(name, func):
    try:
        func()
    except AssertionError as exc:
        print("[CHECK] FAIL %s - %s" % (name, exc))
        return False
    except Exception as exc:  # any unexpected error still fails the check
        print(
            "[CHECK] FAIL %s - unexpected %s: %s"
            % (name, type(exc).__name__, exc)
        )
        return False
    print("[CHECK] PASS %s" % name)
    return True


def main():
    all_passed = True
    for name, func in CHECKS:
        if not _run_check(name, func):
            all_passed = False
    if not all_passed:
        print("selftest: at least one check failed")
        return 1
    print("selftest: all %d checks passed" % len(CHECKS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
