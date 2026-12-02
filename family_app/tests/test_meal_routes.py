from __future__ import annotations

import re
from datetime import date

import pytest

from .conftest import ALICE, csrf_from, do_login

TODAY = date(2026, 12, 2)  # a Wednesday; its week starts Mon 30 Nov


@pytest.fixture
def c(app, set_up_client):
    app.state.today = lambda: TODAY
    assert do_login(set_up_client, *ALICE).status_code == 303
    return set_up_client


def plan(c, day, name, action="save", week="2026-11-30"):
    csrf = csrf_from(c.get("meals").text)
    return c.post(
        "meal-plan",
        data={"csrf": csrf, "day": day, "name": name, "action": action, "week": week},
        follow_redirects=False,
    )


def dinner_values(html):
    return re.findall(r'name="name" value="([^"]*)"\s*list="recipe-names"', html)


def test_pages_need_login(set_up_client):
    for path in ("meals", "recipes"):
        assert set_up_client.get(path, follow_redirects=False).headers["location"] == "login"


def test_week_view_defaults_to_this_week(c):
    page = c.get("meals").text
    assert "30 Nov – 06 Dec" in page and "0/7 planned" in page
    assert len(re.findall(r'<li class="day[ "]', page)) == 7
    assert 'class="day today"' in page  # Wednesday highlighted
    assert "This week</a>" not in page


def test_any_date_snaps_to_its_monday_and_week_nav(c):
    page = c.get("meals?week=2026-12-10").text  # a Thursday
    assert "07 Dec – 13 Dec" in page
    assert 'href="meals?week=2026-11-30"' in page and 'href="meals?week=2026-12-14"' in page
    assert "This week</a>" in page
    assert "30 Nov – 06 Dec" in c.get("meals?week=nonsense").text


def test_plan_creates_recipe_and_shows_on_home(c):
    r = plan(c, "2026-12-02", "chicken curry")
    assert r.headers["location"] == "meals?week=2026-11-30"
    page = c.get("meals").text
    assert dinner_values(page)[2] == "Chicken curry" and "1/7 planned" in page
    assert "New dish added to your recipes." in page
    assert '<option value="Chicken curry">' in page
    home = c.get("/").text
    assert "Tonight: Chicken curry · 1/7 this week" in home
    assert "1 recipe<" in home
    assert "Chicken curry" in c.get("recipes").text


def test_clear_a_day(c):
    plan(c, "2026-12-01", "Soup")
    plan(c, "2026-12-01", "", action="clear")
    assert dinner_values(c.get("meals").text)[1] == ""


def test_empty_name_shows_message(c):
    plan(c, "2026-12-01", "   ")
    assert "Type the name of a dish." in c.get("meals").text


def test_copy_last_week(c):
    plan(c, "2026-11-23", "Pizza", week="2026-11-23")
    csrf = csrf_from(c.get("meals").text)
    r = c.post("meal-copy", data={"csrf": csrf, "week": "2026-11-30"}, follow_redirects=False)
    assert r.headers["location"] == "meals?week=2026-11-30"
    page = c.get("meals").text
    assert dinner_values(page)[0] == "Pizza" and "Copied 1 dinner from last week." in page


def test_recipe_add_rename_delete(c):
    csrf = csrf_from(c.get("recipes").text)
    assert "No recipes yet" in c.get("recipes").text

    def post(path, **data):
        return c.post(path, data={"csrf": csrf, **data}, follow_redirects=False)

    post("recipe-add", name="fish pie")
    post("recipe-add", name="Fish Pie")
    page = c.get("recipes").text
    assert "already in the list" in page and page.count("<strong>Fish pie</strong>") == 1
    rid = re.search(r'name="id" value="(\d+)"', page).group(1)
    plan(c, "2026-12-03", "Fish pie")
    post("recipe-rename", id=rid, name="Salmon pie")
    assert dinner_values(c.get("meals").text)[3] == "Salmon pie"
    assert "Planned 1 time · next Thu 03 Dec" in c.get("recipes").text
    post("recipe-delete", id=rid)
    assert "Deleted “Salmon pie”." in c.get("recipes").text
    assert dinner_values(c.get("meals").text)[3] == ""


def test_posts_need_csrf(c):
    assert c.post("meal-plan", data={"day": "2026-12-01", "name": "x"}).status_code == 400
    assert c.post("recipe-add", data={"name": "x"}).status_code == 400


def test_no_absolute_links(c):
    plan(c, "2026-12-02", "Curry")
    for path in ("meals", "recipes"):
        assert not re.search(r'(href|action|src)="/', c.get(path).text), path


def test_in_place_updates_do_not_add_history(c):
    csrf = csrf_from(c.get("babies").text)
    c.post("baby-add", data={"csrf": csrf, "name": "Mia", "birth_date": "2026-08-01"})
    pages = (("meals", "week"), ("shopping", "list"), ("month", "month"), ("baby", "babylog"))
    for path, section in pages:
        html = c.get(path).text
        tag = re.search(rf'<section id="{section}"[^>]*>', html).group(0)
        assert 'hx-push-url="false"' in tag, path
