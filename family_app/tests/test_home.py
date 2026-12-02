from __future__ import annotations

import re
from datetime import date

import pytest

from .conftest import ALICE, csrf_from, do_login


@pytest.fixture
def c(app, set_up_client):
    app.state.today = lambda: date(2026, 3, 10)
    assert do_login(set_up_client, *ALICE).status_code == 303
    return set_up_client


def tiles(html: str) -> dict[str, str]:
    """{title: summary} for every tile on the page."""
    found = re.findall(
        r'class="tile-title">([^<]+)</span>\s*<span class="tile-summary[^"]*">([^<]+)</span>', html
    )
    return dict(found)


def test_home_needs_login(set_up_client):
    assert set_up_client.get("/", follow_redirects=False).headers["location"] == "login"


def test_login_lands_on_home_with_all_tiles(c):
    page = c.get("/").text
    assert "Hi alice_example" in page and "Tuesday 10 March" in page
    assert tiles(page) == {
        "To-do": "Nothing due this month",
        "Shopping list": "Nothing on the list",
        "Meal planner": "Nothing planned tonight · 0/7 this week",
        "Recipes": "No recipes yet",
        "Baby log": "Add your baby to start the log",
    }
    assert '<a class="tile tile-todo" href="month">' in page
    assert '<a class="tile tile-cart" href="shopping">' in page
    assert page.count('<span class="tile-icon"><svg class="icon"') == 5


def test_tiles_summarise_tasks_and_shopping(c):
    csrf = csrf_from(c.get("task-new").text)
    # One overdue task owned by alice, one "either of us" task later this month.
    for data in (
        {"title": "Overdue", "kind": "once", "due": "2026-03-01", "owner": "1"},
        {"title": "Later", "kind": "once", "due": "2026-03-25", "owner": ""},
    ):
        c.post("task-new", data={"csrf": csrf, **data})
    for item in ("Milk", "Bread"):
        c.post("shopping-add", data={"csrf": csrf, "item": item})

    page = c.get("/").text
    t = tiles(page)
    assert t["To-do"] == "2 to do this month · 1 yours · 1 overdue"
    assert t["Shopping list"] == "2 items to get"
    assert 'tile-summary alert">2 to do' in page


def test_brand_links_home_and_header_has_no_menu(c):
    page = c.get("month").text
    assert '<a class="brand" href="./">' in page
    header = re.search(r"<header>.*?</header>", page, re.S).group(0)
    assert "<nav" not in header  # sections are reached from the home page tiles
    home = c.get("/").text
    for href in ("month", "shopping", "meals", "recipes", "babies"):  # no baby yet
        assert f'href="{href}">' in home
    assert 'href="tasks"' in page  # "All tasks" button on the to-do page
