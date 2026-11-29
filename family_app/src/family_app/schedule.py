"""When tasks come due. Pure functions, no database, no clock.

A task's schedule produces a sequence of due *windows*:

- months:   once in each chosen month; the window is the whole month.
- dates:    every year on each chosen day; the window is that one day.
- interval: every N days/weeks/months. Floating (default) counts from the day
            the previous one was done or skipped; fixed keeps the calendar rhythm
            from the start date.
- once:     a single window on the due date, or no date at all.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta

KINDS = ("months", "dates", "interval", "once")
UNITS = ("day", "week", "month")
MONTH_NAMES = tuple(calendar.month_abbr)[1:]  # ("Jan", ..., "Dec")


@dataclass(frozen=True)
class Window:
    start: date | None
    end: date | None


NO_DATE = Window(None, None)


@dataclass(frozen=True)
class Schedule:
    kind: str
    months: tuple[int, ...] = field(default_factory=tuple)  # 1..12
    dates: tuple[tuple[int, int], ...] = field(default_factory=tuple)  # (month, day)
    every: int = 1
    unit: str = "month"
    fixed: bool = False
    start: date | None = None

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"unknown schedule kind {self.kind!r}")
        if self.kind == "months" and not self.months:
            raise ValueError("pick at least one month")
        if self.kind == "dates" and not self.dates:
            raise ValueError("pick at least one date")
        if self.kind == "interval":
            if self.unit not in UNITS or self.every < 1:
                raise ValueError("interval must be at least 1 day, week or month")
            if self.start is None:
                raise ValueError("interval schedules need a start date")

    @property
    def floating(self) -> bool:
        return self.kind == "interval" and not self.fixed

    def describe(self) -> str:
        if self.kind == "months":
            return "In " + ", ".join(MONTH_NAMES[m - 1] for m in self.months)
        if self.kind == "dates":
            return "Every year on " + ", ".join(f"{d} {MONTH_NAMES[m - 1]}" for m, d in self.dates)
        if self.kind == "interval":
            unit = self.unit if self.every == 1 else f"{self.unit}s"
            every = f"Every {unit}" if self.every == 1 else f"Every {self.every} {unit}"
            return every + (" (fixed)" if self.fixed else "")
        return f"Once, by {self.start:%d %b %Y}" if self.start else "Once"


# ---- date helpers --------------------------------------------------------------


def last_day(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def month_end(d: date) -> date:
    return d.replace(day=last_day(d.year, d.month))


def add_months(d: date, n: int) -> date:
    """Same day n months later, clamped to the month's last day (31 Jan + 1 = 28/29 Feb)."""
    y, m = divmod(d.month - 1 + n, 12)
    year, month = d.year + y, m + 1
    return date(year, month, min(d.day, last_day(year, month)))


def add_interval(d: date, every: int, unit: str) -> date:
    if unit == "day":
        return d + timedelta(days=every)
    if unit == "week":
        return d + timedelta(weeks=every)
    return add_months(d, every)


def _day_in_year(year: int, month: int, day: int) -> date:
    """29 Feb falls back to 28 Feb in non-leap years."""
    return date(year, month, min(day, last_day(year, month)))


def _month_window(year: int, month: int) -> Window:
    return Window(date(year, month, 1), date(year, month, last_day(year, month)))


# ---- the sequence of windows -----------------------------------------------------


def first_window(s: Schedule, today: date) -> Window | None:
    """The first window for a new task: the earliest one that has not ended yet."""
    if s.kind == "months":
        for i in range(12):
            first = add_months(today.replace(day=1), i)
            if first.month in s.months:
                return _month_window(first.year, first.month)
        return None
    if s.kind == "dates":
        candidates = []
        for year in (today.year, today.year + 1):
            for month, day in s.dates:
                d = _day_in_year(year, month, day)
                if d >= today:
                    candidates.append(d)
        d = min(candidates)
        return Window(d, d)
    if s.kind == "interval":
        start = _require_start(s)
        return Window(start, start)
    return Window(s.start, s.start) if s.start else NO_DATE


def window_after(s: Schedule, prev: Window, closed_on: date | None = None) -> Window | None:
    """The window after `prev`. Floating intervals count from `closed_on`
    (the day it was done or skipped); everything else ignores it."""
    if s.kind == "once" or prev.start is None or prev.end is None:
        return None
    if s.kind == "months":
        first = add_months(prev.end.replace(day=1), 1)
        for i in range(12):
            m = add_months(first, i)
            if m.month in s.months:
                return _month_window(m.year, m.month)
        return None
    if s.kind == "dates":
        candidates = [
            d
            for year in (prev.end.year, prev.end.year + 1)
            for month, day in s.dates
            if (d := _day_in_year(year, month, day)) > prev.end
        ]
        d = min(candidates)
        return Window(d, d)
    # interval
    if s.floating:
        base = closed_on or prev.start
        nxt = add_interval(base, s.every, s.unit)
    else:
        nxt = _fixed_next(s, prev.start)
    return Window(nxt, nxt)


def _fixed_next(s: Schedule, prev: date) -> date:
    """Next date on the fixed rhythm after `prev`, counted from the start date so
    month clamping never drifts (31 Jan -> 28 Feb -> 31 Mar, not 28 Mar)."""
    start = _require_start(s)
    if s.unit == "month":
        months_apart = (prev.year - start.year) * 12 + prev.month - start.month
        k = max(1, months_apart // s.every)
    else:
        step_days = s.every * (7 if s.unit == "week" else 1)
        k = max(1, (prev - start).days // step_days)
    while (d := _nth(s, k)) <= prev:
        k += 1
    return d


def _nth(s: Schedule, k: int) -> date:
    start = _require_start(s)
    if s.unit == "month":
        return add_months(start, k * s.every)
    return add_interval(start, k * s.every, s.unit)


def _require_start(s: Schedule) -> date:
    if s.start is None:  # Schedule.__post_init__ guarantees this for intervals
        raise ValueError("interval schedules need a start date")
    return s.start


def catch_up(s: Schedule, w: Window, today: date) -> Window:
    """For calendar-based schedules, skip windows that are already over when a
    later one has started (the app was not opened for a while). Floating
    intervals never skip: an overdue one stays overdue until done."""
    if s.floating or s.kind == "once" or w.start is None:
        return w
    while (nxt := window_after(s, w)) is not None and nxt.start is not None and nxt.start <= today:
        w = nxt
    return w


# ---- parsing form input ----------------------------------------------------------


def parse_months(values: list[str]) -> tuple[int, ...]:
    months = sorted({int(v) for v in values if v.strip()})
    if any(not 1 <= m <= 12 for m in months):
        raise ValueError("months must be 1-12")
    return tuple(months)


_MONTH_LOOKUP = {name.lower(): i for i, name in enumerate(MONTH_NAMES, start=1)}


def parse_dates(text: str) -> tuple[tuple[int, int], ...]:
    """Parse "15 Oct, 1 Apr" or "15/10, 1/4" (day first) into ((4, 1), (10, 15))."""
    found = set()
    for raw in text.replace(";", ",").split(","):
        part = raw.strip()
        if not part:
            continue
        if "/" in part:
            day_s, _, month_s = part.partition("/")
            month = int(month_s)
        else:
            day_s, _, month_s = part.partition(" ")
            month = _MONTH_LOOKUP.get(month_s.strip()[:3].lower(), 0)
        try:
            day = int(day_s)
        except ValueError:
            day = 0
        if not 1 <= month <= 12 or not 1 <= day <= last_day(2024, month):  # 2024: leap year
            raise ValueError(f"can't read the date {part!r}; use e.g. '15 Oct' or '15/10'")
        found.add((month, day))
    if not found:
        raise ValueError("enter at least one date, e.g. '15 Oct'")
    return tuple(sorted(found))


def format_dates(dates: tuple[tuple[int, int], ...]) -> str:
    return ", ".join(f"{d} {MONTH_NAMES[m - 1]}" for m, d in dates)
