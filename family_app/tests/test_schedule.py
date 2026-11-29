from __future__ import annotations

from datetime import date

import pytest

from family_app.schedule import (
    NO_DATE,
    Schedule,
    Window,
    add_months,
    catch_up,
    first_window,
    format_dates,
    parse_dates,
    parse_months,
    window_after,
)

D = date


def W(start: date, end: date | None = None) -> Window:
    return Window(start, end or start)


# ---- helpers ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("start", "n", "expected"),
    [
        (D(2026, 1, 31), 1, D(2026, 2, 28)),
        (D(2028, 1, 31), 1, D(2028, 2, 29)),  # leap year
        (D(2026, 12, 15), 1, D(2027, 1, 15)),
        (D(2026, 11, 30), 3, D(2027, 2, 28)),
        (D(2026, 3, 31), -1, D(2026, 2, 28)),
    ],
)
def test_add_months(start, n, expected):
    assert add_months(start, n) == expected


# ---- months ---------------------------------------------------------------------

LAWN = Schedule("months", months=(3, 5, 9))


def test_months_first_window_is_current_month_if_chosen():
    assert first_window(LAWN, D(2026, 3, 31)) == W(D(2026, 3, 1), D(2026, 3, 31))


def test_months_first_window_skips_to_next_chosen_month():
    assert first_window(LAWN, D(2026, 4, 2)) == W(D(2026, 5, 1), D(2026, 5, 31))
    assert first_window(LAWN, D(2026, 10, 1)) == W(D(2027, 3, 1), D(2027, 3, 31))


def test_months_sequence_wraps_year():
    w = W(D(2026, 9, 1), D(2026, 9, 30))
    assert window_after(LAWN, w) == W(D(2027, 3, 1), D(2027, 3, 31))
    assert window_after(LAWN, W(D(2027, 3, 1), D(2027, 3, 31))) == W(D(2027, 5, 1), D(2027, 5, 31))


def test_single_month_is_yearly():
    s = Schedule("months", months=(2,))
    assert window_after(s, W(D(2027, 2, 1), D(2027, 2, 28))) == W(D(2028, 2, 1), D(2028, 2, 29))


def test_months_done_early_does_not_matter():
    # Done on 2 March: next is still May.
    w = W(D(2026, 3, 1), D(2026, 3, 31))
    assert window_after(LAWN, w, closed_on=D(2026, 3, 2)).start == D(2026, 5, 1)


# ---- dates ----------------------------------------------------------------------

BOILER = Schedule("dates", dates=((4, 1), (10, 15)))


def test_dates_first_window_today_counts():
    assert first_window(BOILER, D(2026, 10, 15)) == W(D(2026, 10, 15))


def test_dates_first_window_next_year():
    assert first_window(BOILER, D(2026, 10, 16)) == W(D(2027, 4, 1))


def test_dates_sequence():
    assert window_after(BOILER, W(D(2026, 4, 1))) == W(D(2026, 10, 15))
    assert window_after(BOILER, W(D(2026, 10, 15))) == W(D(2027, 4, 1))


def test_dates_29_feb_falls_back_in_non_leap_years():
    s = Schedule("dates", dates=((2, 29),))
    assert first_window(s, D(2027, 1, 1)) == W(D(2027, 2, 28))
    assert window_after(s, W(D(2027, 2, 28))) == W(D(2028, 2, 29))
    assert window_after(s, W(D(2028, 2, 29))) == W(D(2029, 2, 28))


# ---- interval: floating -----------------------------------------------------------

BATHROOM = Schedule("interval", every=1, unit="month", start=D(2026, 5, 1))
SHEETS = Schedule("interval", every=2, unit="week", start=D(2026, 5, 1))


def test_interval_first_window_is_start_date():
    assert first_window(BATHROOM, D(2026, 4, 20)) == W(D(2026, 5, 1))


def test_floating_counts_from_when_done():
    # Due 1 May, done 11 May (late): next is 11 June.
    assert window_after(BATHROOM, W(D(2026, 5, 1)), closed_on=D(2026, 5, 11)) == W(D(2026, 6, 11))
    # Done early, on 25 April: next is 25 May.
    assert window_after(BATHROOM, W(D(2026, 5, 1)), closed_on=D(2026, 4, 25)) == W(D(2026, 5, 25))


def test_floating_weeks_and_days():
    assert window_after(SHEETS, W(D(2026, 5, 1)), closed_on=D(2026, 5, 3)) == W(D(2026, 5, 17))
    plants = Schedule("interval", every=3, unit="day", start=D(2026, 5, 1))
    assert window_after(plants, W(D(2026, 5, 1)), closed_on=D(2026, 5, 1)) == W(D(2026, 5, 4))


def test_floating_month_end_clamps():
    s = Schedule("interval", every=1, unit="month", start=D(2026, 1, 31))
    assert window_after(s, W(D(2026, 1, 31)), closed_on=D(2026, 1, 31)) == W(D(2026, 2, 28))


def test_floating_never_catches_up():
    # Overdue for months: stays the same window until done.
    w = W(D(2026, 1, 1))
    assert catch_up(BATHROOM, w, D(2026, 6, 1)) == w


# ---- interval: fixed --------------------------------------------------------------

FIXED_MONTHLY = Schedule("interval", every=1, unit="month", fixed=True, start=D(2026, 1, 31))
FIXED_FORTNIGHT = Schedule("interval", every=2, unit="week", fixed=True, start=D(2026, 5, 1))


def test_fixed_ignores_when_done():
    w = W(D(2026, 5, 1))
    assert window_after(FIXED_FORTNIGHT, w, closed_on=D(2026, 5, 10)) == W(D(2026, 5, 15))


def test_fixed_monthly_does_not_drift_after_short_month():
    w = W(D(2026, 1, 31))
    feb = window_after(FIXED_MONTHLY, w)
    assert feb == W(D(2026, 2, 28))
    assert window_after(FIXED_MONTHLY, feb) == W(D(2026, 3, 31))  # back to the 31st


def test_fixed_quarterly():
    s = Schedule("interval", every=3, unit="month", fixed=True, start=D(2026, 1, 15))
    assert window_after(s, W(D(2026, 1, 15))) == W(D(2026, 4, 15))
    assert window_after(s, W(D(2026, 10, 15))) == W(D(2027, 1, 15))


def test_fixed_catch_up_lands_on_latest_started_window():
    # Not opened since 1 May; today is 20 June. Fortnights: 1 May, 15 May, 29 May, 12 Jun, 26 Jun
    assert catch_up(FIXED_FORTNIGHT, W(D(2026, 5, 1)), D(2026, 6, 20)) == W(D(2026, 6, 12))


def test_months_catch_up():
    # March window, app not opened until October: September has started.
    w = W(D(2026, 3, 1), D(2026, 3, 31))
    assert catch_up(LAWN, w, D(2026, 10, 2)) == W(D(2026, 9, 1), D(2026, 9, 30))
    # No newer window started yet: unchanged.
    assert catch_up(LAWN, w, D(2026, 4, 30)) == w


# ---- once ---------------------------------------------------------------------------


def test_once_with_and_without_date():
    assert first_window(Schedule("once", start=D(2026, 6, 1)), D(2026, 5, 1)) == W(D(2026, 6, 1))
    assert first_window(Schedule("once"), D(2026, 5, 1)) == NO_DATE
    assert window_after(Schedule("once", start=D(2026, 6, 1)), W(D(2026, 6, 1))) is None


# ---- validation, parsing, describe ------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {"kind": "weekly"},
        {"kind": "months"},
        {"kind": "dates"},
        {"kind": "interval", "every": 0, "start": D(2026, 1, 1)},
        {"kind": "interval", "unit": "year", "start": D(2026, 1, 1)},
        {"kind": "interval"},
    ],
)
def test_invalid_schedules(kwargs):
    with pytest.raises(ValueError):
        Schedule(**kwargs)


def test_parse_dates():
    assert parse_dates("15 Oct, 1 april") == ((4, 1), (10, 15))
    assert parse_dates("15/10; 29/2") == ((2, 29), (10, 15))
    for bad in ("", "31 Feb", "15", "15/13", "x Oct"):
        with pytest.raises(ValueError):
            parse_dates(bad)
    assert format_dates(((4, 1), (10, 15))) == "1 Apr, 15 Oct"


def test_parse_months():
    assert parse_months(["9", "3", "3", ""]) == (3, 9)
    with pytest.raises(ValueError):
        parse_months(["13"])


def test_describe():
    assert LAWN.describe() == "In Mar, May, Sep"
    assert BOILER.describe() == "Every year on 1 Apr, 15 Oct"
    assert BATHROOM.describe() == "Every month"
    assert SHEETS.describe() == "Every 2 weeks"
    assert FIXED_FORTNIGHT.describe() == "Every 2 weeks (fixed)"
    assert Schedule("once").describe() == "Once"
