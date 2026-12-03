from __future__ import annotations

from datetime import date, datetime, time, timedelta

import pytest

from family_app import baby, db


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c)
    yield c
    c.close()


@pytest.mark.parametrize(
    ("birth", "on", "expected"),
    [
        ("2026-12-02", "2026-12-02", "Born today"),
        ("2026-12-01", "2026-12-02", "1 day"),
        ("2026-11-20", "2026-12-02", "12 days"),
        ("2026-11-18", "2026-12-02", "2 weeks"),
        ("2026-10-20", "2026-12-02", "6 weeks 1 day"),
        ("2026-10-02", "2026-12-02", "2 months"),
        ("2026-07-20", "2026-12-02", "4 months 12 days"),
        ("2026-01-31", "2026-03-01", "4 weeks 1 day"),
        ("2025-08-31", "2026-02-28", "6 months"),  # end of a short month counts
        ("2025-12-02", "2026-12-02", "12 months"),
        ("2024-12-03", "2026-12-02", "23 months"),
        ("2024-12-02", "2026-12-02", "2 years"),
        ("2023-10-02", "2026-12-02", "3 years 2 months"),
        ("2026-12-03", "2026-12-02", "Not born yet"),
    ],
)
def test_age(birth, on, expected):
    assert baby.age(date.fromisoformat(birth), date.fromisoformat(on)) == expected


def test_time_grid():
    assert baby.time_options()[:3] == ["00:00", "00:15", "00:30"]
    assert len(baby.time_options()) == 96
    assert baby.parse_minute("07:45") == 465
    for bad in ("07:40", "24:00", "", "7", "ab:cd", "-1:00"):
        with pytest.raises(baby.BabyError):
            baby.parse_minute(bad)
    assert baby.round_down(time(7, 59)) == 465
    assert baby.fmt_duration(timedelta(minutes=45)) == "45m"
    assert baby.fmt_duration(timedelta(hours=2)) == "2h"
    assert baby.fmt_duration(timedelta(hours=10, minutes=5)) == "10h 05m"


def test_babies_unique_and_cascade(conn):
    b = baby.add_baby(conn, "  Mia  ", date(2026, 8, 1))
    with pytest.raises(baby.BabyError, match="already a baby"):
        baby.add_baby(conn, "mia", date(2026, 8, 1))
    baby.update_baby(conn, b, "Mia", date(2026, 8, 2))  # same name is fine for itself
    assert baby.get_baby(conn, b) == baby.Baby(b, "Mia", date(2026, 8, 2))
    baby.add_event(conn, b, date(2026, 12, 2), 60, "diaper")
    baby.set_daycare(conn, b, date(2026, 12, 2), True)
    assert baby.delete_baby(conn, b) == "Mia"
    assert conn.execute("SELECT COUNT(*) FROM baby_events").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM baby_days").fetchone()[0] == 0
    assert baby.delete_baby(conn, b) is None


def test_birth_date_checks():
    today = date(2026, 12, 2)
    assert baby.clean_birth_date("2026-12-02", today) == today
    with pytest.raises(baby.BabyError, match="future"):
        baby.clean_birth_date("2026-12-03", today)
    with pytest.raises(baby.BabyError):
        baby.clean_birth_date("", today)


def test_events_keep_only_their_own_fields(conn):
    b = baby.add_baby(conn, "Mia", date(2026, 8, 1))
    d = date(2026, 12, 2)
    baby.add_event(conn, b, d, 420, "milk", ml="180", food="ignored", diaper="dirty")
    baby.add_event(conn, b, d, 480, "milk", milk="breast")
    baby.add_event(conn, b, d, 720, "food", food="  sweet potato ", grams="40", ml="5")
    baby.add_event(conn, b, d, 600, "diaper", diaper="bogus")
    events = baby.events_between(conn, b, d, d)
    assert [(e.time, e.title, e.amount) for e in events] == [
        ("07:00", "Formula", "180 ml"),  # formula is the default
        ("08:00", "Breast milk", ""),
        ("10:00", "Diaper: wet", ""),
        ("12:00", "Sweet potato", "40 g"),
    ]
    assert events[0].food is None and events[0].diaper is None
    assert events[3].ml is None
    assert baby.food_names(conn) == ["Sweet potato"]


@pytest.mark.parametrize(
    ("kind", "fields", "message"),
    [
        ("food", {}, "Type what the baby ate."),
        ("food", {"food": "Pear", "grams": "0"}, "between 1 and 2000"),
        ("food", {"food": "Pear", "grams": "1.5"}, "whole number"),
        ("milk", {"ml": "5000"}, "between 1 and 1000"),
        ("nap", {}, "Pick what happened."),
    ],
)
def test_event_validation(conn, kind, fields, message):
    b = baby.add_baby(conn, "Mia", date(2026, 8, 1))
    with pytest.raises(baby.BabyError, match=message):
        baby.add_event(conn, b, date(2026, 12, 2), 0, kind, **fields)


def test_event_for_missing_baby(conn):
    with pytest.raises(baby.BabyError):
        baby.add_event(conn, 99, date(2026, 12, 2), 0, "wake")


def at(day, hhmm):
    return datetime.combine(date.fromisoformat(day), time.fromisoformat(hhmm))


def test_sleep_is_one_entry_across_midnight(conn):
    b = baby.add_baby(conn, "Mia", date(2026, 8, 1))
    d1, d2 = date(2026, 12, 1), date(2026, 12, 2)
    night = baby.add_event(conn, b, d1, 19 * 60 + 30, "sleep")
    baby.end_sleep(conn, b, d2, 6 * 60 + 15)
    baby.add_event(conn, b, d2, 13 * 60, "sleep", until="14:30")  # both times at once
    baby.add_event(conn, b, d2, 20 * 60, "sleep")  # still asleep

    log = baby.day_log(conn, b, d2, at("2026-12-02", "21:10"))
    sleeps = [(e.id, e.time, e.until, e.end - e.at if e.end else None) for e in log.events]
    assert sleeps[0] == (night, "19:30", "06:15", timedelta(hours=10, minutes=45))  # from Tue
    assert sleeps[1][1:] == ("13:00", "14:30", timedelta(hours=1, minutes=30))
    assert sleeps[2][1:] == ("20:00", "", None)
    # 00:00-06:15 + 13:00-14:30 + 20:00-21:10 (still asleep)
    assert log.sleep_total == timedelta(hours=8, minutes=55)
    assert log.asleep_since == at("2026-12-02", "20:00")
    assert conn.execute("SELECT COUNT(*) FROM baby_events WHERE kind = 'wake'").fetchone()[0] == 0

    # The evening before only counts its own part of the night, and lists it too.
    before = baby.day_log(conn, b, d1, at("2026-12-02", "21:10"))
    assert before.sleep_total == timedelta(hours=4, minutes=30)
    assert [e.id for e in before.events] == [night]
    assert before.asleep_since is None
    # The next day only the sleep that is still going carries over, not the night before.
    after = baby.day_log(conn, b, date(2026, 12, 3), at("2026-12-03", "08:00"))
    assert [e.id for e in after.events] == [sleeps[2][0]]
    assert after.asleep_since == at("2026-12-02", "20:00")


def test_sleep_until_and_end_sleep_checks(conn):
    b = baby.add_baby(conn, "Mia", date(2026, 8, 1))
    d = date(2026, 12, 2)
    assert baby.sleep_length(22 * 60, "06:00") == 8 * 60  # past midnight
    assert baby.sleep_length(22 * 60, "") is None
    with pytest.raises(baby.BabyError, match="can't end at the time it started"):
        baby.sleep_length(600, "10:00")
    with pytest.raises(baby.BabyError, match="no sleep to end"):
        baby.end_sleep(conn, b, d, 600)
    baby.add_event(conn, b, d, 600, "sleep")
    with pytest.raises(baby.BabyError, match="before the baby fell asleep"):
        baby.end_sleep(conn, b, d, 600)
    with pytest.raises(baby.BabyError, match="Use ⋯ on it"):
        baby.end_sleep(conn, b, d + timedelta(days=2), 600)
    sleep = baby.end_sleep(conn, b, d, 645)
    assert baby.events_between(conn, b, d, d)[0].slept == 45 and sleep.minute == 600
    with pytest.raises(baby.BabyError, match="no sleep to end"):  # already ended
        baby.end_sleep(conn, b, d, 700)
    with pytest.raises(baby.BabyError, match="Pick what happened"):  # not an entry
        baby.add_event(conn, b, d, 700, "wake")


def test_migration_merges_sleep_and_wake(tmp_path):
    c = db.connect(tmp_path / "old.db")
    for number, sql in db._migrations():
        if number <= 5:
            c.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
    c.execute("INSERT INTO babies (id, name, birth_date) VALUES (1, 'Mia', '2026-08-01')")
    rows = [
        ("2026-12-01", 1170, "sleep"),  # 19:30 -> 06:15 next day
        ("2026-12-02", 375, "wake"),
        ("2026-12-02", 390, "wake"),  # stray: removed
        ("2026-12-02", 420, "milk"),
        ("2026-12-02", 780, "sleep"),  # 13:00 -> 14:30
        ("2026-12-02", 870, "wake"),
        ("2026-12-02", 1200, "sleep"),  # 20:00, no wake-up yet
    ]
    for day, minute, kind in rows:
        c.execute(
            "INSERT INTO baby_events (baby_id, day, minute, kind) VALUES (1, ?, ?, ?)",
            (day, minute, kind),
        )
    db.migrate(c)
    got = c.execute("SELECT day, minute, kind, slept FROM baby_events ORDER BY id").fetchall()
    assert [tuple(r) for r in got] == [
        ("2026-12-01", 1170, "sleep", 645),
        ("2026-12-02", 420, "milk", None),
        ("2026-12-02", 780, "sleep", 90),
        ("2026-12-02", 1200, "sleep", None),
    ]
    c.close()


def test_day_summary_and_daycare(conn):
    b = baby.add_baby(conn, "Mia", date(2026, 8, 1))
    d = date(2026, 12, 2)
    baby.add_event(conn, b, d, 420, "milk", ml="150")
    baby.add_event(conn, b, d, 600, "milk", milk="breast")
    baby.add_event(conn, b, d, 720, "food", food="Pear", grams="30")
    baby.add_event(conn, b, d, 730 // 15 * 15, "diaper")
    log = baby.day_log(conn, b, d, at("2026-12-02", "18:00"))
    assert (log.milk_feeds, log.milk_ml, log.food_count, log.food_grams, log.diapers) == (
        2,
        150,
        1,
        30,
        1,
    )
    assert not log.daycare
    baby.set_daycare(conn, b, d, True)
    assert baby.day_log(conn, b, d, at("2026-12-02", "18:00")).daycare
    baby.set_daycare(conn, b, d, False)
    assert not baby.daycare_on(conn, b, d)


def test_timeline_is_the_24_hours_up_to_now(conn):
    b = baby.add_baby(conn, "Mia", date(2026, 8, 1))
    yesterday, today = date(2026, 12, 1), date(2026, 12, 2)
    baby.add_event(conn, b, yesterday, 9 * 60, "milk", ml="100")  # 09:00, just before the window
    baby.add_event(conn, b, yesterday, 10 * 60, "milk", ml="120")  # 10:00 = left edge
    baby.add_event(conn, b, yesterday, 22 * 60, "food", food="Pear", grams="30")
    baby.add_event(conn, b, yesterday, 23 * 60, "sleep", until="06:00")  # across midnight
    baby.add_event(conn, b, yesterday, 8 * 60, "sleep", until="11:00")  # runs into the window
    baby.add_event(conn, b, today, 7 * 60, "diaper", diaper="both")
    baby.add_event(conn, b, today, 9 * 60, "sleep")  # still asleep
    baby.add_event(conn, b, today, 12 * 60, "milk")  # later than now: left out

    tl = baby.timeline(conn, b, at("2026-12-02", "10:00"))

    assert tl.start == at("2026-12-01", "10:00")
    milk = tl.lanes["milk"]
    assert [(m.event.ml, m.left) for m in milk] == [(120, 0.0)]
    assert [m.left for m in tl.lanes["food"]] == [50.0]
    assert [m.event.diaper for m in tl.lanes["diaper"]] == ["both"]
    sleeps = [(m.event.time, m.left, round(m.width, 2), m.ongoing) for m in tl.lanes["sleep"]]
    assert sleeps == [
        ("08:00", 0.0, 4.17, False),  # only 10:00-11:00 is in the window
        ("23:00", 54.167, 29.17, False),
        ("09:00", 95.833, 4.17, True),  # until now
    ]
    assert tl.sleep_total == timedelta(hours=1 + 7 + 1)
    assert (tl.milk_feeds, tl.milk_ml, tl.food_count, tl.food_grams, tl.diapers) == (
        1,
        120,
        1,
        30,
        1,
    )
    assert [e.time for e in tl.events] == ["09:00", "07:00", "23:00", "22:00", "10:00", "08:00"]
    assert [(t.label, t.midnight) for t in tl.ticks][:5] == [
        ("12", False),
        ("15", False),
        ("18", False),
        ("21", False),
        ("Wed", True),
    ]
    assert tl.ticks[-1].label == "09"


def test_timeline_empty(conn):
    b = baby.add_baby(conn, "Mia", date(2026, 8, 1))
    tl = baby.timeline(conn, b, at("2026-12-02", "10:07"))
    assert tl.events == [] and tl.sleep_total == timedelta()
    assert all(not marks for marks in tl.lanes.values())


def test_migration_keeps_entries_and_allows_new_kinds(tmp_path):
    c = db.connect(tmp_path / "old.db")
    for number, sql in db._migrations():
        if number <= 7:
            c.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
    c.execute("INSERT INTO babies (id, name, birth_date) VALUES (1, 'Mia', '2026-08-01')")
    c.execute(
        "INSERT INTO baby_events (id, baby_id, day, minute, kind, ml) "
        "VALUES (7, 1, '2026-12-02', 420, 'milk', 150)"
    )
    c.execute(
        "INSERT INTO baby_events (id, baby_id, day, minute, kind, slept) "
        "VALUES (8, 1, '2026-12-02', 600, 'sleep', 45)"
    )
    db.migrate(c)
    got = c.execute("SELECT id, kind, ml, slept FROM baby_events ORDER BY id").fetchall()
    assert [tuple(r) for r in got] == [(7, "milk", 150, None), (8, "sleep", None, 45)]
    d = date(2026, 12, 2)
    baby.add_event(c, 1, d, 630, "temp", temp="37.9")
    baby.add_event(c, 1, d, 645, "vomit", vomit="m")
    events = baby.events_between(c, 1, d, d)
    assert [(e.title, e.amount) for e in events[-2:]] == [
        ("Temperature", "37.9 °C"),
        ("Vomit: medium", ""),
    ]
    c.execute("DELETE FROM babies WHERE id = 1")  # cascade still works after the rebuild
    assert c.execute("SELECT COUNT(*) FROM baby_events").fetchone()[0] == 0
    c.close()


@pytest.mark.parametrize(
    ("value", "expected"),
    [("38", 38.0), ("37,6", 37.6), (" 39.04 ", 39.0), ("34", 34.0), ("43.0", 43.0)],
)
def test_clean_temp(value, expected):
    assert baby.clean_temp(value) == expected


@pytest.mark.parametrize("value", ["", "warm", "33.9", "43.1"])
def test_clean_temp_rejects(value):
    with pytest.raises(baby.BabyError):
        baby.clean_temp(value)


def test_update_event_to_temperature_clears_other_fields(conn):
    b = baby.add_baby(conn, "Mia", date(2026, 8, 1))
    d = date(2026, 12, 2)
    e = baby.add_event(conn, b, d, 420, "milk", ml="150")
    baby.update_event(conn, e, 420, "temp", ml="150", temp="38.5")
    (got,) = baby.events_between(conn, b, d, d)
    assert (got.kind, got.ml, got.temp) == ("temp", None, 38.5)


def test_occasional_lanes_only_when_used(conn):
    b = baby.add_baby(conn, "Mia", date(2026, 8, 1))
    d = date(2026, 12, 2)
    now = at("2026-12-02", "12:00")
    assert baby.timeline(conn, b, now).shown_lanes == ["sleep", "milk", "food"]
    baby.add_event(conn, b, d, 600, "vomit")
    tl = baby.timeline(conn, b, now)
    assert tl.shown_lanes == ["sleep", "milk", "food", "vomit"]
    assert tl.vomits == 1 and tl.temp_max is None


def test_vertical_layout_newest_first_without_overlap(conn):
    b = baby.add_baby(conn, "Mia", date(2026, 8, 1))
    d = date(2026, 12, 2)
    baby.add_event(conn, b, d, 9 * 60, "milk")
    baby.add_event(conn, b, d, 9 * 60 + 15, "diaper")  # 15 min later: too close for room
    baby.add_event(conn, b, d, 6 * 60, "sleep", until="08:00")
    vt = baby.vertical(baby.timeline(conn, b, at("2026-12-02", "10:00")))
    h, row = baby.HOUR_REM, baby.ROW_REM
    first, second, third = vt.items
    assert first.event.time == "09:15"
    assert (first.at, first.top) == pytest.approx((0.75 * h, 0.75 * h - row / 2))
    assert second.event.time == "09:00" and second.at == pytest.approx(h)
    assert second.top == pytest.approx(first.top + row)  # moved down to make room
    assert third.event.time == "06:00" and third.at == pytest.approx(4 * h)
    (sleep,) = vt.sleeps
    assert (sleep.top, sleep.height) == pytest.approx((2 * h, 2 * h))
    assert vt.height == pytest.approx(24 * h)
    assert [x.label for x in vt.hours if x.label][:3] == ["09:00", "06:00", "03:00"]
    assert any(x.midnight and x.label == "Wed" for x in vt.hours)


def test_milk_per_day(conn):
    b = baby.add_baby(conn, "Mia", date(2026, 8, 1))
    d = date(2026, 12, 2)
    baby.add_event(conn, b, d, 420, "milk", ml="150")
    baby.add_event(conn, b, d, 600, "milk")
    baby.add_event(conn, b, d - timedelta(days=2), 600, "milk", ml="90")
    baby.add_event(conn, b, d, 720, "food", food="Pear", grams="20")
    days = baby.milk_per_day(conn, b, d, 3)
    assert [(x.day.day, x.ml, x.feeds, x.unmeasured) for x in days] == [
        (30, 90, 1, 0),
        (1, 0, 0, 0),
        (2, 150, 2, 1),
    ]


@pytest.mark.parametrize(
    ("value", "expected"),
    [(0, (50, 50)), (180, (200, 50)), (640, (800, 200)), (1100, (1250, 250)), (6200, (7000, 1000))],
)
def test_nice_top(value, expected):
    assert baby.nice_top(value) == expected
