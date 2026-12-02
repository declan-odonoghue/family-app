from __future__ import annotations

import re
from datetime import date, time

import pytest

from .conftest import ALICE, csrf_from, do_login

TODAY = date(2026, 12, 2)


@pytest.fixture
def c(app, set_up_client):
    app.state.today = lambda: TODAY
    app.state.clock = lambda: time(9, 52)
    assert do_login(set_up_client, *ALICE).status_code == 303
    return set_up_client


def post(c, path, **data):
    csrf = csrf_from(c.get("babies").text)
    return c.post(path, data={"csrf": csrf, **data}, follow_redirects=False)


def add_baby(c, name="Mia", birth="2026-07-20"):
    r = post(c, "baby-add", name=name, birth_date=birth)
    assert r.status_code == 303
    return int(re.search(r"id=(\d+)", r.headers["location"]).group(1))


def log(c, baby_id, kind, time="08:00", day="2026-12-02", **fields):
    return post(c, "baby-log", id=baby_id, day=day, time=time, kind=kind, **fields)


def entries(page):
    """[(time, title, details)] for every entry in the day's list."""
    return re.findall(
        r'<span class="event-time">([^<]+)</span>\s*'
        r'<span class="entry-text"><strong>([^<]+)</strong>'
        r'(?: <span class="meta">([^<]*)</span>)?',
        page,
    )


def summary(page):
    """{label: text} for the chips at the top of the day."""
    return dict(re.findall(r'<span class="sr-only">(\w+)</span> ([^<]+)</li>', page))


def test_pages_need_login(set_up_client):
    for path in ("baby", "babies"):
        assert set_up_client.get(path, follow_redirects=False).headers["location"] == "login"


def test_no_baby_yet_goes_to_babies(c):
    assert c.get("baby", follow_redirects=False).headers["location"] == "babies"
    assert "Add your baby to start the log." in c.get("babies").text


def test_add_baby_opens_their_log_with_age(c):
    r = post(c, "baby-add", name="Mia", birth_date="2026-07-20")
    assert r.headers["location"] == "baby?id=1&day=2026-12-02"
    page = c.get(r.headers["location"]).text
    assert 'Mia <span class="age">4 months 12 days</span>' in page
    assert '<span class="day-name">Today</span>' in page
    assert "<option selected>09:45</option>" in page  # now, on the 15-minute grid
    assert '<input type="radio" name="milk" value="formula" checked>' in page
    assert "Nothing logged on this day yet." in page
    assert "4 months 12 days · born Mon 20 Jul 2026" in c.get("babies").text


def test_other_days_default_to_noon_and_navigate(c):
    b = add_baby(c)
    page = c.get(f"baby?id={b}&day=2026-11-30").text
    assert "<option selected>12:00</option>" in page
    assert '<span class="day-name">Mon 30 Nov</span>' in page
    assert f'href="baby?id={b}&amp;day=2026-11-29"' in page
    assert f'href="baby?id={b}&amp;day=2026-12-01"' in page
    assert f'href="baby?id={b}&amp;day=2026-12-02">Today</a>' in page
    assert "4 months 10 days" in page  # age on the day shown


def test_add_baby_validation(c):
    add_baby(c)
    post(c, "baby-add", name="mia", birth_date="2026-01-01")
    assert "already a baby called" in c.get("babies").text
    post(c, "baby-add", name="Leo", birth_date="2026-12-03")
    assert "can&#39;t be in the future" in c.get("babies").text


def test_log_a_day(c):
    b = add_baby(c)
    log(c, b, "sleep", time="19:00", day="2026-12-01")
    r = log(c, b, "wake", time="06:30")
    assert r.headers["location"] == f"baby?id={b}&day=2026-12-02"
    log(c, b, "milk", time="07:00", ml="180")
    log(c, b, "milk", time="09:00", milk="breast")
    log(c, b, "food", time="12:00", food="banana", grams="45")
    log(c, b, "diaper", time="12:15", diaper="both")
    log(c, b, "sleep", time="13:00")

    page = c.get(f"baby?id={b}").text
    assert entries(page) == [
        ("19:00–06:30", "Sleep", "11h 30m · from Tue"),
        ("07:00", "Formula", "180 ml"),
        ("09:00", "Breast milk", ""),
        ("12:00", "Banana", "45 g"),
        ("12:15", "Diaper: wet and dirty", ""),
        ("13:00–…", "Sleep", "still asleep"),
    ]
    assert "Ends the sleep from 13:00" in page
    # The night shows on the evening it started too, but not the 13:00 nap.
    assert entries(c.get(f"baby?id={b}&day=2026-12-01").text) == [
        ("19:00–06:30", "Sleep", "11h 30m")
    ]
    assert "Logged by alice_example" in page
    # Sleep: 00:00-06:30; the 13:00 nap is later than now (09:52 on the test clock)
    assert summary(page) == {
        "Milk": "2× · 180 ml",
        "Food": "1× · 45 g",
        "Sleep": "6h 30m",
        "Diapers": "1",
    }
    assert "Asleep since 13:00" in page
    assert '<option value="Banana">' in page

    home = c.get("/").text
    assert "Mia, 4 months 12 days · 3 feeds today" in home


def test_sleep_with_both_times_and_wake_errors(c):
    b = add_baby(c)
    log(c, b, "wake", time="07:00")
    assert "There is no sleep to end." in c.get(f"baby?id={b}").text
    assert "No sleep to end" in c.get(f"baby?id={b}").text
    log(c, b, "sleep", time="21:00", day="2026-12-01", until="05:45")
    page = c.get(f"baby?id={b}").text
    assert entries(page) == [("21:00–05:45", "Sleep", "8h 45m · from Tue")]
    assert "<option selected>05:45</option>" in page  # the edit form's end time
    event = re.search(r'name="event" value="(\d+)"', page).group(1)
    post(
        c,
        "baby-log-edit",
        id=b,
        day="2026-12-02",
        event=event,
        time="21:00",
        kind="sleep",
        until="",
    )
    assert entries(c.get(f"baby?id={b}").text) == [("21:00–…", "Sleep", "still asleep · from Tue")]


def test_log_errors_are_shown(c):
    b = add_baby(c)
    log(c, b, "food", food="")
    assert "Type what the baby ate." in c.get(f"baby?id={b}").text
    log(c, b, "milk", time="08:05")
    assert "Pick a time." in c.get(f"baby?id={b}").text
    log(c, 99, "milk")
    assert "no longer in the app" in c.get(f"baby?id={b}").text


def test_remove_entry(c):
    b = add_baby(c)
    log(c, b, "diaper")
    event = re.search(r'name="event" value="(\d+)"', c.get(f"baby?id={b}").text).group(1)
    r = post(c, "baby-log-delete", id=b, day="2026-12-02", event=event)
    assert r.headers["location"] == f"baby?id={b}&day=2026-12-02"
    assert "Nothing logged on this day yet." in c.get(f"baby?id={b}").text
    post(c, "baby-log-delete", id=b, day="2026-12-02", event=event)
    assert "already removed" in c.get(f"baby?id={b}").text


def test_edit_entry(c):
    b = add_baby(c)
    log(c, b, "milk", time="07:00", ml="180")
    event = re.search(r'name="event" value="(\d+)"', c.get(f"baby?id={b}").text).group(1)

    def edit(**fields):
        return post(c, "baby-log-edit", id=b, day="2026-12-02", event=event, **fields)

    page = c.get(f"baby?id={b}").text
    assert "<option selected>07:00</option>" in page  # the edit form starts from the entry
    assert 'value="180"' in page

    r = edit(time="07:15", kind="milk", milk="breast", ml="200")
    assert r.headers["location"] == f"baby?id={b}&day=2026-12-02"
    assert entries(c.get(f"baby?id={b}").text) == [("07:15", "Breast milk", "200 ml")]

    # Changing the kind keeps only the new kind's details.
    edit(time="07:15", kind="food", food="pear", grams="", ml="200")
    page = c.get(f"baby?id={b}").text
    assert entries(page) == [("07:15", "Pear", "")]
    assert summary(page)["Milk"] == "0×" and summary(page)["Food"] == "1×"

    edit(time="07:15", kind="food", food="")
    assert "Type what the baby ate." in c.get(f"baby?id={b}").text
    edit(time="07:20", kind="food", food="Pear")
    assert "Pick a time." in c.get(f"baby?id={b}").text
    assert entries(c.get(f"baby?id={b}").text) == [("07:15", "Pear", "")]

    post(c, "baby-log-delete", id=b, day="2026-12-02", event=event)
    edit(time="08:00", kind="diaper")
    assert "removed in the meantime" in c.get(f"baby?id={b}").text


def test_daycare_switch(c):
    b = add_baby(c)
    assert 'aria-pressed="false"' in c.get(f"baby?id={b}").text
    post(c, "baby-daycare", id=b, day="2026-12-02", daycare="1")
    page = c.get(f"baby?id={b}").text
    assert 'aria-pressed="true"' in page and 'name="daycare" value="0"' in page
    assert "· daycare" in c.get("/").text
    assert 'aria-pressed="false"' in c.get(f"baby?id={b}&day=2026-12-01").text
    post(c, "baby-daycare", id=b, day="2026-12-02", daycare="0")
    assert 'aria-pressed="false"' in c.get(f"baby?id={b}").text


def test_two_babies(c):
    mia = add_baby(c)
    leo = add_baby(c, "Leo", "2024-10-02")
    page = c.get(f"baby?id={leo}").text
    assert 'Leo <span class="age">2 years 2 months</span>' in page
    assert f'<a href="baby?id={mia}&amp;day=2026-12-02">Mia</a>' in page
    assert c.get("baby?id=nonsense").status_code == 200  # falls back to the first
    home = c.get("/").text
    assert "Leo, 2 years 2 months · Mia, 4 months 12 days" in home


def test_edit_and_remove_baby(c):
    b = add_baby(c)
    log(c, b, "diaper")
    post(c, "baby-edit", id=b, name="Mia Rose", birth_date="2026-07-21")
    assert "4 months 11 days · born Tue 21 Jul 2026" in c.get("babies").text
    post(c, "baby-delete", id=b)
    assert "Removed Mia Rose and their log." in c.get("babies").text
    assert c.get("baby", follow_redirects=False).headers["location"] == "babies"


def test_posts_need_csrf(c):
    for path in (
        "baby-add",
        "baby-edit",
        "baby-delete",
        "baby-log",
        "baby-log-edit",
        "baby-log-delete",
        "baby-daycare",
    ):
        assert c.post(path, data={"id": "1"}).status_code == 400, path


def test_no_absolute_links(c):
    b = add_baby(c)
    log(c, b, "milk")
    for path in ("baby", "babies", f"baby?id={b}&day=2026-11-01"):
        assert not re.search(r'(href|action|src)="/', c.get(path).text), path
