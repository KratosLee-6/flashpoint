import copy
import sys

try:
    from . import booking_merge
except ImportError:
    import booking_merge


def _synthetic_bookings():
    return [
        {'start_min': 540, 'end_min': 600},
        {'start_min': 180, 'end_min': 260},
        {'start_min': 720, 'end_min': 800},
        {'start_min': 120, 'end_min': 200},
        {'start_min': 600, 'end_min': 660},
        {'start_min': 800, 'end_min': 840},
    ]


def _expect_equal(actual, expected):
    if actual != expected:
        raise AssertionError(
            'expected {!r}, got {!r}'.format(expected, actual)
        )


def _expect_int(actual, expected):
    if type(actual) is not int:
        raise AssertionError(
            'expected int, got {}'.format(type(actual).__name__)
        )
    _expect_equal(actual, expected)


def _check_merged_sorted():
    result = booking_merge.merge_bookings(_synthetic_bookings())
    starts = [block['start_min'] for block in result['merged']]
    _expect_equal(starts, [120, 540, 720])
    _expect_equal(starts, sorted(starts))


def _check_empty_input_zero():
    result = booking_merge.merge_bookings([])
    _expect_equal(
        result,
        {
            'merged_count': 0,
            'busy_minutes': 0,
            'idle_minutes': 0,
            'merged': [],
        },
    )
    for key in ('merged_count', 'busy_minutes', 'idle_minutes'):
        if type(result[key]) is not int:
            raise AssertionError(
                '{} must be int, got {}'.format(
                    key, type(result[key]).__name__
                )
            )


def _check_input_unchanged():
    bookings = _synthetic_bookings()
    before = copy.deepcopy(bookings)
    before_ids = [id(item) for item in bookings]

    booking_merge.merge_bookings(bookings)

    if bookings != before:
        raise AssertionError('input list or one of its elements was modified')
    if [id(item) for item in bookings] != before_ids:
        raise AssertionError('input elements were replaced')


def _run_check(name, callback):
    try:
        callback()
    except Exception as exc:
        reason = ' '.join(str(exc).split()) or exc.__class__.__name__
        print('[CHECK] FAIL {} - {}'.format(name, reason))
        return False
    print('[CHECK] PASS {}'.format(name))
    return True


def main():
    checks = [
        (
            'merged_count',
            lambda: _expect_int(
                booking_merge.merge_bookings(
                    _synthetic_bookings()
                )['merged_count'],
                3,
            ),
        ),
        (
            'busy_minutes',
            lambda: _expect_int(
                booking_merge.merge_bookings(
                    _synthetic_bookings()
                )['busy_minutes'],
                380,
            ),
        ),
        (
            'idle_minutes',
            lambda: _expect_int(
                booking_merge.merge_bookings(
                    _synthetic_bookings()
                )['idle_minutes'],
                340,
            ),
        ),
        (
            'merged_blocks_exact',
            lambda: _expect_equal(
                booking_merge.merge_bookings(_synthetic_bookings())['merged'],
                [
                    {'start_min': 120, 'end_min': 260},
                    {'start_min': 540, 'end_min': 660},
                    {'start_min': 720, 'end_min': 840},
                ],
            ),
        ),
        ('merged_sorted', _check_merged_sorted),
        ('empty_input_zero', _check_empty_input_zero),
        ('input_unchanged', _check_input_unchanged),
    ]

    outcomes = []
    for name, callback in checks:
        outcomes.append(_run_check(name, callback))
    sys.exit(0 if all(outcomes) else 1)


if __name__ == '__main__':
    main()
