"""Self-tests for booking_merge.py."""

import copy

try:
    from booking_merge import merge_bookings
except Exception as exc:
    merge_bookings = None
    IMPORT_ERROR = "{0}: {1}".format(type(exc).__name__, exc)
else:
    IMPORT_ERROR = None


BOOKINGS = [
    {"start_min": 720, "end_min": 800},
    {"start_min": 120, "end_min": 180},
    {"start_min": 600, "end_min": 660},
    {"start_min": 180, "end_min": 260},
    {"start_min": 540, "end_min": 600},
    {"start_min": 800, "end_min": 840},
]

EXPECTED_MERGED = [
    {"start_min": 120, "end_min": 260},
    {"start_min": 540, "end_min": 660},
    {"start_min": 720, "end_min": 840},
]

EXPECTED_EMPTY = {
    "merged_count": 0,
    "busy_minutes": 0,
    "idle_minutes": 0,
    "merged": [],
}


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _single_line(reason):
    text = " ".join(str(reason).splitlines())
    return text or "unknown error"


def _run_check(name, check):
    try:
        reason = check()
    except Exception as exc:
        reason = "{0}: {1}".format(type(exc).__name__, exc)

    if reason is None:
        print("[CHECK] PASS {0}".format(name))
        return True

    print("[CHECK] FAIL {0} - {1}".format(name, _single_line(reason)))
    return False


def main():
    original_bookings = copy.deepcopy(BOOKINGS)
    result = None
    call_error = None

    if merge_bookings is None:
        call_error = IMPORT_ERROR or "booking_merge could not be imported"
    else:
        try:
            result = merge_bookings(BOOKINGS)
        except Exception as exc:
            call_error = "{0}: {1}".format(type(exc).__name__, exc)

    def check_merged_count():
        if call_error is not None:
            return call_error
        if not isinstance(result, dict):
            return "result is {0}, expected dict".format(type(result).__name__)
        value = result.get("merged_count")
        if not _is_int(value):
            return "merged_count is {0!r}, expected int".format(value)
        if value != 3:
            return "expected merged_count 3, got {0!r}".format(value)
        return None

    def check_busy_minutes():
        if call_error is not None:
            return call_error
        if not isinstance(result, dict):
            return "result is {0}, expected dict".format(type(result).__name__)
        value = result.get("busy_minutes")
        if not _is_int(value):
            return "busy_minutes is {0!r}, expected int".format(value)
        if value != 380:
            return "expected busy_minutes 380, got {0!r}".format(value)
        return None

    def check_idle_minutes():
        if call_error is not None:
            return call_error
        if not isinstance(result, dict):
            return "result is {0}, expected dict".format(type(result).__name__)
        value = result.get("idle_minutes")
        if not _is_int(value):
            return "idle_minutes is {0!r}, expected int".format(value)
        if value != 340:
            return "expected idle_minutes 340, got {0!r}".format(value)
        return None

    def check_merged_blocks_exact():
        if call_error is not None:
            return call_error
        if not isinstance(result, dict):
            return "result is {0}, expected dict".format(type(result).__name__)
        merged = result.get("merged")
        if merged != EXPECTED_MERGED:
            return "expected {0!r}, got {1!r}".format(EXPECTED_MERGED, merged)
        return None

    def check_merged_sorted():
        if call_error is not None:
            return call_error
        if not isinstance(result, dict):
            return "result is {0}, expected dict".format(type(result).__name__)
        merged = result.get("merged")
        if not isinstance(merged, list):
            return "merged is {0!r}, expected list".format(merged)

        starts = []
        for index, block in enumerate(merged):
            if not isinstance(block, dict):
                return "merged[{0}] is not an object".format(index)
            start = block.get("start_min")
            if not _is_int(start):
                return "merged[{0}].start_min is {1!r}, expected int".format(index, start)
            starts.append(start)

        if starts != sorted(starts):
            return "start_min values are not sorted: {0!r}".format(starts)
        return None

    def check_empty_input_zero():
        if merge_bookings is None:
            return IMPORT_ERROR or "booking_merge could not be imported"

        empty_result = merge_bookings([])
        if not isinstance(empty_result, dict):
            return "empty result is {0}, expected dict".format(type(empty_result).__name__)
        if empty_result != EXPECTED_EMPTY:
            return "expected {0!r}, got {1!r}".format(EXPECTED_EMPTY, empty_result)
        for key in ("merged_count", "busy_minutes", "idle_minutes"):
            value = empty_result.get(key)
            if not _is_int(value):
                return "empty result {0} is {1!r}, expected int".format(key, value)
        return None

    def check_input_unchanged():
        if BOOKINGS != original_bookings:
            return "input changed: before {0!r}, after {1!r}".format(original_bookings, BOOKINGS)
        return None

    checks = (
        ("merged_count=3", check_merged_count),
        ("busy_minutes=380", check_busy_minutes),
        ("idle_minutes=340", check_idle_minutes),
        ("merged_blocks_exact", check_merged_blocks_exact),
        ("merged_sorted", check_merged_sorted),
        ("empty_input_zero", check_empty_input_zero),
        ("input_unchanged", check_input_unchanged),
    )

    all_passed = True
    for name, check in checks:
        if not _run_check(name, check):
            all_passed = False

    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
