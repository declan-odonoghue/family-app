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
    assert 'Mia <span class="count">4 months 12 days</span>' in page
    assert "Wed 02 Dec · Today" in page
    assert "<option selected>09:45</option>" in page  # now, on the 15-minute grid
    assert '<input type="radio" name="milk" value="formula" checked>' in page
    assert "Nothing logged on this day yet." in page
    assert "4 months 12 days · born Mon 20 Jul 2026" in c.get("babies").text


def test_other_days_default_to_noon_and_navigate(c):
    b = add_baby(c)
    page = c.get(f"baby?id={b}&day=2026-11-30").text
    assert "<option selected>12:00</option>" in page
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
    entries = re.findall(
        r'<span class="event-time">([\d:]+)</span>\s*'
        r'<div class="item-main">\s*<strong>([^<]+)</strong>',
        page,
    )
    assert entries == [
        ("06:30", "Woke up"),
        ("07:00", "Formula"),
        ("09:00", "Breast milk"),
        ("12:00", "Banana"),
        ("12:15", "Diaper: wet and dirty"),
        ("13:00", "Fell asleep"),
    ]
    assert "11h 30m · alice_example" in page.replace("slept ", "")
    assert "180 ml · alice_example" in page and "45 g · alice_example" in page
    assert "<strong>Milk</strong> 2× · 180 ml" in page
    assert "<strong>Food</strong> 1× · 45 g" in page
    assert "<strong>Diapers</strong> 1" in page
    # 00:00-06:30; the 13:00 nap is later than now (09:52 on the test clock)
    assert "<strong>Sleep</strong> 6h 30m" in page
    assert "Asleep since 13:00" in page
    assert '<option value="Banana">' in page

    home = c.get("/").text
    assert "Mia, 4 months 12 days · 3 feeds today" in home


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
    assert 'Leo <span class="count">2 years 2 months</span>' in page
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
        "baby-log-delete",
        "baby-daycare",
    ):
        assert c.post(path, data={"id": "1"}).status_code == 400, path


def test_no_absolute_links(c):
    b = add_baby(c)
    log(c, b, "milk")
    for path in ("baby", "babies", f"baby?id={b}&day=2026-11-01"):
        assert not re.search(r'(href|action|src)="/', c.get(path).text), path
