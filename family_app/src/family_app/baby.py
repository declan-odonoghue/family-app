"""Baby log: babies, what happened during their day, and daycare days.

Rules:
- A baby has a unique name (case-insensitive) and a date of birth, which gives
  their age on any day.
- Each entry is one moment on a 15-minute grid: milk (formula by default, or
  breast milk, optionally with ml), food (what and optionally how many grams),
  fell asleep, woke up, or a diaper change (wet, dirty or both).
- A sleep is one entry: when it started and how long it lasted. Log it when
  the baby falls asleep and end it with "woke up" (or give both times at once).
  A night's sleep shows on both days it touches.
- A day is either a daycare day or not (not, unless set).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

MAX_NAME = 60
MAX_FOOD = 60
MAX_ML = 1000
MAX_GRAMS = 2000
STEP = 15  # minutes

KINDS = {
    "milk": "Milk",
    "food": "Food",
    "sleep": "Sleep",
    "wake": "Woke up",  # ends the open sleep; not an entry of its own
    "diaper": "Diaper",
}
ENTRY_KINDS = {k: v for k, v in KINDS.items() if k != "wake"}  # what an entry can be
MILK = {"formula": "Formula", "breast": "Breast milk"}  # first = default
DIAPERS = {"wet": "Wet", "dirty": "Dirty", "both": "Wet and dirty"}  # first = default


class BabyError(ValueError):
    pass


def _plural(n: int, one: str) -> str:
    return f"{n} {one}{'' if n == 1 else 's'}"


# ---- times on the 15-minute grid ----------------------------------------------------


def fmt_minute(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def parse_minute(value: str) -> int:
    """ "HH:MM" on the 15-minute grid -> minutes after midnight."""
    try:
        hours, minutes = value.split(":")
        minute = int(hours) * 60 + int(minutes)
    except ValueError:
        raise BabyError("Pick a time.") from None
    if not 0 <= minute < 24 * 60 or minute % STEP:
        raise BabyError("Pick a time.")
    return minute


def round_down(t: time) -> int:
    """A clock time -> the 15-minute slot it falls in."""
    return (t.hour * 60 + t.minute) // STEP * STEP


def time_options() -> list[str]:
    return [fmt_minute(m) for m in range(0, 24 * 60, STEP)]


def fmt_duration(delta: timedelta) -> str:
    minutes = int(delta.total_seconds()) // 60
    hours, minutes = divmod(minutes, 60)
    if hours and minutes:
        return f"{hours}h {minutes:02d}m"
    return f"{hours}h" if hours else f"{minutes}m"


# ---- age ----------------------------------------------------------------------------


def _add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    for day in (d.day, 30, 29, 28):  # clamp to the end of shorter months
        try:
            return date(year, month, day)
        except ValueError:
            continue
    raise AssertionError("unreachable")


def age(birth: date, on: date) -> str:
    """How parents say it: days, then weeks, then months, then years and months."""
    if on < birth:
        return "Not born yet"
    days = (on - birth).days
    if days == 0:
        return "Born today"
    if days < 14:
        return _plural(days, "day")
    months = (on.year - birth.year) * 12 + on.month - birth.month
    if _add_months(birth, months) > on:
        months -= 1
    if months < 2:
        weeks, rest = divmod(days, 7)
        return _plural(weeks, "week") + (f" {_plural(rest, 'day')}" if rest else "")
    if months < 12:
        rest = (on - _add_months(birth, months)).days
        return _plural(months, "month") + (f" {_plural(rest, 'day')}" if rest else "")
    if months < 24:
        return _plural(months, "month")
    years, rest = divmod(months, 12)
    return _plural(years, "year") + (f" {_plural(rest, 'month')}" if rest else "")


# ---- babies -------------------------------------------------------------------------


@dataclass(frozen=True)
class Baby:
    id: int
    name: str
    birth_date: date


def clean_name(name: str) -> str:
    name = " ".join(name.split())
    if not name:
        raise BabyError("Type the baby's name.")
    if len(name) > MAX_NAME:
        raise BabyError(f"Keep the name under {MAX_NAME} characters.")
    return name


def clean_birth_date(value: str, today: date) -> date:
    try:
        birth = date.fromisoformat(value)
    except ValueError:
        raise BabyError("Enter the date of birth.") from None
    if birth > today:
        raise BabyError("The date of birth can't be in the future.")
    return birth


def _baby(row: sqlite3.Row) -> Baby:
    return Baby(row["id"], row["name"], date.fromisoformat(row["birth_date"]))


def list_babies(conn: sqlite3.Connection) -> list[Baby]:
    """Oldest first."""
    return [
        _baby(r)
        for r in conn.execute("SELECT id, name, birth_date FROM babies ORDER BY birth_date, id")
    ]


def get_baby(conn: sqlite3.Connection, baby_id: int) -> Baby | None:
    row = conn.execute(
        "SELECT id, name, birth_date FROM babies WHERE id = ?", (baby_id,)
    ).fetchone()
    return _baby(row) if row else None


def _check_unique(conn: sqlite3.Connection, name: str, baby_id: int | None = None) -> None:
    clash = conn.execute(
        "SELECT id FROM babies WHERE name = ? AND id IS NOT ?", (name, baby_id)
    ).fetchone()
    if clash:
        raise BabyError(f"There is already a baby called “{name}”.")


def add_baby(conn: sqlite3.Connection, name: str, birth: date) -> int:
    name = clean_name(name)
    _check_unique(conn, name)
    cur = conn.execute(
        "INSERT INTO babies (name, birth_date) VALUES (?, ?)", (name, birth.isoformat())
    )
    if cur.lastrowid is None:
        raise RuntimeError("insert did not return an id")
    return cur.lastrowid


def update_baby(conn: sqlite3.Connection, baby_id: int, name: str, birth: date) -> None:
    name = clean_name(name)
    _check_unique(conn, name, baby_id)
    cur = conn.execute(
        "UPDATE babies SET name = ?, birth_date = ? WHERE id = ?",
        (name, birth.isoformat(), baby_id),
    )
    if cur.rowcount == 0:
        raise BabyError("That baby is no longer in the app.")


def delete_baby(conn: sqlite3.Connection, baby_id: int) -> str | None:
    """Delete a baby and everything logged for them. Returns the name, or None."""
    row = conn.execute("SELECT name FROM babies WHERE id = ?", (baby_id,)).fetchone()
    if row is None:
        return None
    conn.execute("DELETE FROM babies WHERE id = ?", (baby_id,))
    return row["name"]


# ---- daycare ------------------------------------------------------------------------


def daycare_on(conn: sqlite3.Connection, baby_id: int, day: date) -> bool:
    row = conn.execute(
        "SELECT daycare FROM baby_days WHERE baby_id = ? AND day = ?", (baby_id, day.isoformat())
    ).fetchone()
    return bool(row and row["daycare"])


def set_daycare(conn: sqlite3.Connection, baby_id: int, day: date, daycare: bool) -> None:
    conn.execute(
        """
        INSERT INTO baby_days (baby_id, day, daycare) VALUES (?, ?, ?)
        ON CONFLICT(baby_id, day) DO UPDATE SET daycare = excluded.daycare
        """,
        (baby_id, day.isoformat(), int(daycare)),
    )


# ---- entries ------------------------------------------------------------------------


@dataclass(frozen=True)
class Event:
    id: int
    day: date
    minute: int
    kind: str
    milk: str | None = None
    ml: int | None = None
    food: str | None = None
    grams: int | None = None
    diaper: str | None = None
    slept: int | None = None  # minutes; None = still asleep
    logged_by: str | None = None

    @property
    def at(self) -> datetime:
        return datetime.combine(self.day, time()) + timedelta(minutes=self.minute)

    @property
    def time(self) -> str:
        return fmt_minute(self.minute)

    @property
    def end(self) -> datetime | None:
        """When a sleep ended (None while still asleep, and for other entries)."""
        return self.at + timedelta(minutes=self.slept) if self.slept else None

    @property
    def until(self) -> str:
        """End time of a sleep as HH:MM, or "" while still asleep."""
        return self.end.strftime("%H:%M") if self.end else ""

    @property
    def title(self) -> str:
        if self.kind == "milk":
            return MILK.get(self.milk or "", "Milk")
        if self.kind == "food":
            return self.food or "Food"
        if self.kind == "diaper":
            return f"Diaper: {DIAPERS.get(self.diaper or '', 'changed').lower()}"
        return KINDS[self.kind]

    @property
    def amount(self) -> str:
        if self.ml:
            return f"{self.ml} ml"
        if self.grams:
            return f"{self.grams} g"
        return ""


def _positive(value: str, unit: str, limit: int) -> int | None:
    value = value.strip()
    if not value:
        return None
    try:
        n = int(value)
    except ValueError:
        raise BabyError(f"Enter the amount as a whole number of {unit}.") from None
    if not 0 < n <= limit:
        raise BabyError(f"Enter an amount between 1 and {limit} {unit}.")
    return n


def sleep_length(start: int, until: str) -> int | None:
    """Minutes from `start` to the time `until` ("HH:MM", the next day if it is
    not later), or None for "still asleep" (empty)."""
    if not until.strip():
        return None
    end = parse_minute(until)
    if end == start:
        raise BabyError("A sleep can't end at the time it started.")
    return (end - start) % (24 * 60)


def _event_values(
    kind: str,
    minute: int,
    milk: str,
    ml: str,
    food: str,
    grams: str,
    diaper: str,
    until: str,
) -> dict[str, object]:
    """Checked column values for one entry. Only the fields for `kind` are kept;
    the rest are stored as NULL."""
    if kind not in ENTRY_KINDS:
        raise BabyError("Pick what happened.")
    if minute < 0 or minute >= 24 * 60 or minute % STEP:
        raise BabyError("Pick a time.")
    values: dict[str, object] = {"kind": kind, "minute": minute}
    values |= dict.fromkeys(("milk", "ml", "food", "grams", "diaper", "slept"))
    if kind == "milk":
        values["milk"] = milk if milk in MILK else next(iter(MILK))
        values["ml"] = _positive(ml, "ml", MAX_ML)
    elif kind == "food":
        name = " ".join(food.split())
        if not name:
            raise BabyError("Type what the baby ate.")
        if len(name) > MAX_FOOD:
            raise BabyError(f"Keep the food under {MAX_FOOD} characters.")
        values["food"] = name[0].upper() + name[1:]
        values["grams"] = _positive(grams, "grams", MAX_GRAMS)
    elif kind == "diaper":
        values["diaper"] = diaper if diaper in DIAPERS else next(iter(DIAPERS))
    elif kind == "sleep":
        values["slept"] = sleep_length(minute, until)
    return values


def add_event(
    conn: sqlite3.Connection,
    baby_id: int,
    day: date,
    minute: int,
    kind: str,
    *,
    milk: str = "",
    ml: str = "",
    food: str = "",
    grams: str = "",
    diaper: str = "",
    until: str = "",
    user_id: int | None = None,
) -> int:
    """Log one entry."""
    values = _event_values(kind, minute, milk, ml, food, grams, diaper, until)
    if get_baby(conn, baby_id) is None:
        raise BabyError("That baby is no longer in the app.")
    cur = conn.execute(
        """
        INSERT INTO baby_events
            (baby_id, day, minute, kind, logged_by, milk, ml, food, grams, diaper, slept)
        VALUES (:baby_id, :day, :minute, :kind, :logged_by, :milk, :ml, :food, :grams, :diaper,
                :slept)
        """,
        {"baby_id": baby_id, "day": day.isoformat(), "logged_by": user_id, **values},
    )
    if cur.lastrowid is None:
        raise RuntimeError("insert did not return an id")
    return cur.lastrowid


def update_event(
    conn: sqlite3.Connection,
    event_id: int,
    minute: int,
    kind: str,
    *,
    milk: str = "",
    ml: str = "",
    food: str = "",
    grams: str = "",
    diaper: str = "",
    until: str = "",
) -> None:
    """Change an entry's time and what happened. Its day and who logged it stay."""
    values = _event_values(kind, minute, milk, ml, food, grams, diaper, until)
    cur = conn.execute(
        """
        UPDATE baby_events SET minute = :minute, kind = :kind, milk = :milk, ml = :ml,
            food = :food, grams = :grams, diaper = :diaper, slept = :slept
        WHERE id = :id
        """,
        {"id": event_id, **values},
    )
    if cur.rowcount == 0:
        raise BabyError("That entry was removed in the meantime.")


def end_sleep(conn: sqlite3.Connection, baby_id: int, day: date, minute: int) -> Event:
    """ "Woke up": end the baby's sleep that has no end yet. Returns that sleep."""
    row = conn.execute(
        _EVENT_SELECT
        + """ WHERE e.baby_id = ? AND e.kind = 'sleep' AND e.slept IS NULL
              ORDER BY e.day DESC, e.minute DESC LIMIT 1""",
        (baby_id,),
    ).fetchone()
    if row is None:
        raise BabyError("There is no sleep to end. Log when the baby fell asleep first.")
    sleep = _event(row)
    woke = datetime.combine(day, time()) + timedelta(minutes=minute)
    length = int((woke - sleep.at).total_seconds()) // 60
    if length <= 0:
        raise BabyError(f"That is before the baby fell asleep ({sleep.at:%a %H:%M}).")
    if length > 24 * 60:
        raise BabyError(
            f"The open sleep started on {sleep.at:%a %d %b %H:%M}. Use ⋯ on it to fix it."
        )
    conn.execute("UPDATE baby_events SET slept = ? WHERE id = ?", (length, sleep.id))
    return sleep


def delete_event(conn: sqlite3.Connection, event_id: int) -> bool:
    return conn.execute("DELETE FROM baby_events WHERE id = ?", (event_id,)).rowcount > 0


_EVENT_SELECT = """
    SELECT e.id, e.day, e.minute, e.kind, e.milk, e.ml, e.food, e.grams, e.diaper, e.slept,
           u.username AS logged_by
    FROM baby_events e LEFT JOIN users u ON u.id = e.logged_by
"""


def _event(r: sqlite3.Row) -> Event:
    return Event(
        id=r["id"],
        day=date.fromisoformat(r["day"]),
        minute=r["minute"],
        kind=r["kind"],
        milk=r["milk"],
        ml=r["ml"],
        food=r["food"],
        grams=r["grams"],
        diaper=r["diaper"],
        slept=r["slept"],
        logged_by=r["logged_by"],
    )


def events_between(conn: sqlite3.Connection, baby_id: int, first: date, last: date) -> list[Event]:
    rows = conn.execute(
        _EVENT_SELECT
        + " WHERE e.baby_id = ? AND e.day BETWEEN ? AND ? ORDER BY e.day, e.minute, e.id",
        (baby_id, first.isoformat(), last.isoformat()),
    )
    return [_event(r) for r in rows]


def food_names(conn: sqlite3.Connection, limit: int = 100) -> list[str]:
    """Foods logged before, most recent first, for suggestions."""
    rows = conn.execute(
        """
        SELECT food FROM baby_events WHERE food IS NOT NULL
        GROUP BY food COLLATE NOCASE ORDER BY MAX(id) DESC LIMIT ?
        """,
        (limit,),
    )
    return [r["food"] for r in rows]


# ---- sleep --------------------------------------------------------------------------


@dataclass(frozen=True)
class Nap:
    start: datetime
    end: datetime | None  # None = still asleep


def naps(events: list[Event]) -> list[Nap]:
    return [Nap(e.at, e.end) for e in events if e.kind == "sleep"]


def sleep_within(spans: list[Nap], day: date, now: datetime) -> timedelta:
    """Total sleep that falls on `day`. A sleep with no end yet counts until
    `now` (or the end of the day, for a day already over)."""
    day_start = datetime.combine(day, time())
    day_end = day_start + timedelta(days=1)
    total = timedelta()
    for nap in spans:
        end = nap.end or max(nap.start, min(now, day_end))
        overlap = min(end, day_end) - max(nap.start, day_start)
        if overlap > timedelta():
            total += overlap
    return total


# ---- one day ------------------------------------------------------------------------


@dataclass(frozen=True)
class DayLog:
    events: list[Event]  # this day's, plus a sleep from the day before that runs into it
    asleep_since: datetime | None  # start of a sleep with no end yet
    daycare: bool
    milk_feeds: int
    milk_ml: int
    food_count: int
    food_grams: int
    diapers: int
    sleep_total: timedelta


def day_log(conn: sqlite3.Connection, baby_id: int, day: date, now: datetime) -> DayLog:
    day_start = datetime.combine(day, time())
    # A night's sleep may start the evening before.
    around = events_between(conn, baby_id, day - timedelta(days=1), day)
    carried = [
        e
        for e in around
        if e.day < day and e.kind == "sleep" and (e.end is None or e.end > day_start)
    ]
    own = [e for e in around if e.day == day]
    events = carried + own
    open_sleeps = [e for e in events if e.kind == "sleep" and e.end is None]
    milk = [e for e in own if e.kind == "milk"]
    food = [e for e in own if e.kind == "food"]
    return DayLog(
        events=events,
        asleep_since=open_sleeps[-1].at if open_sleeps else None,
        daycare=daycare_on(conn, baby_id, day),
        milk_feeds=len(milk),
        milk_ml=sum(e.ml or 0 for e in milk),
        food_count=len(food),
        food_grams=sum(e.grams or 0 for e in food),
        diapers=sum(1 for e in own if e.kind == "diaper"),
        sleep_total=sleep_within(naps(events), day, now),
    )
