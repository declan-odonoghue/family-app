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


def test_recipe_add_edit_delete(c):
    csrf = csrf_from(c.get("recipes").text)
    assert "No recipes yet" in c.get("recipes").text

    def post(path, **data):
        return c.post(path, data={"csrf": csrf, **data}, follow_redirects=False)

    r = post("recipe-add", name="fish pie")
    rid = re.search(r"edit=(\d+)#r-\d+$", r.headers["location"]).group(1)
    # A new recipe opens its edit panel so its categories can be picked.
    page = c.get(r.headers["location"]).text
    assert "Pick its categories" in page and '<details class="edit" open>' in page
    post("recipe-add", name="Fish Pie")
    page = c.get("recipes?all=1").text
    assert "already in the list" in page and page.count("<strong>Fish pie</strong>") == 1
    plan(c, "2026-12-03", "Fish pie")
    r = post(
        "recipe-edit",
        id=rid,
        name="Salmon pie",
        diet="fish",
        cuisine=" irish ",
        meals=["dinner", "lunch"],
        quick="1",
        back="recipes?diet=fish",
    )
    assert r.headers["location"] == f"recipes?diet=fish#r-{rid}"
    assert dinner_values(c.get("meals").text)[3] == "Salmon pie"
    page = c.get("recipes?diet=fish").text
    assert "Fish · Irish · Lunch · Dinner · Quick" in page
    assert "Planned 1 time · next Thu 03 Dec" in page
    r = post("recipe-delete", id=rid, back="https://evil.example/")
    assert r.headers["location"] == "recipes?all=1"
    assert "Deleted “Salmon pie”." in c.get("recipes?all=1").text
    assert dinner_values(c.get("meals").text)[3] == ""


def tag(c, name, **fields):
    csrf = csrf_from(c.get("recipes").text)
    r = c.post("recipe-add", data={"csrf": csrf, "name": name}, follow_redirects=False)
    rid = re.search(r"edit=(\d+)", r.headers["location"]).group(1)
    fav = fields.pop("favourite", False)
    c.post("recipe-edit", data={"csrf": csrf, "id": rid, "name": name, **fields})
    if fav:
        c.post("recipe-favourite", data={"csrf": csrf, "id": rid, "on": "1"})
    return rid


def tiles(html):
    return dict(re.findall(r'class="cat-label">([^<]+)</span><span class="cat-count">(\d+)', html))


def test_category_grid_and_filtered_lists(c):
    tag(c, "Lentil dahl", diet="vegan", cuisine="Indian", meals=["dinner"], quick="1")
    tag(c, "Margherita", diet="vegetarian", cuisine="italian", meals=["dinner", "lunch"])
    tag(c, "Lasagne", diet="meat", cuisine="Italian", meals=["dinner"], favourite=True)
    tag(c, "Porridge", diet="vegan", meals=["breakfast"], quick="1")
    grid = c.get("recipes").text
    assert tiles(grid) == {
        "All recipes": "4",
        "Favourites": "1",
        "Quick": "2",
        "Not made lately": "4",
        "Vegan": "2",
        "Vegetarian": "3",  # vegan dishes count as vegetarian
        "Meat": "1",
        "Breakfast": "1",
        "Lunch": "1",
        "Dinner": "3",
        "Indian": "1",
        "Italian": "2",  # "italian" and "Italian" are one cuisine
    }
    assert 'href="recipes?diet=vegetarian"' in grid and 'href="recipes?all=1"' in grid
    assert "Most made" not in grid and ">Fish<" not in grid  # empty tiles are hidden

    page = c.get("recipes?cuisine=italian").text
    assert '<h1 class="list-title">Italian</h1>' in page
    assert "<strong>Margherita</strong>" in page and "<strong>Lasagne</strong>" in page
    assert "<strong>Porridge</strong>" not in page
    # Narrowing offers only what splits the list: not Dinner (both have it).
    assert 'href="recipes?diet=meat&amp;cuisine=Italian"' in page
    assert "+ Dinner" not in page

    page = c.get("recipes?diet=vegetarian&quick=1").text
    assert "Quick · Vegetarian" in page
    assert "<strong>Lentil dahl</strong>" in page and "<strong>Porridge</strong>" in page
    assert "<strong>Margherita</strong>" not in page
    # Each chip drops its own part of the filter.
    assert 'href="recipes?diet=vegetarian" aria-label="Remove Quick"' in page
    assert 'href="recipes?quick=1" aria-label="Remove Vegetarian"' in page

    page = c.get("recipes?favourite=1").text
    assert "<strong>Lasagne</strong>" in page and "<strong>Margherita</strong>" not in page


def test_most_made_and_not_made_lately(c):
    for day in ("2026-08-03", "2026-08-10", "2026-12-01"):
        plan(c, day, "Tacos", week=day)
    plan(c, "2026-09-01", "Stew", week="2026-09-01")
    plan(c, "2026-12-04", "Curry")
    grid = tiles(c.get("recipes").text)
    assert grid["Most made"] == "1" and grid["Not made lately"] == "1"
    assert "<strong>Tacos</strong>" in c.get("recipes?regular=1").text
    stale = c.get("recipes?stale=1").text
    assert "<strong>Stew</strong>" in stale
    assert "<strong>Tacos</strong>" not in stale and "<strong>Curry</strong>" not in stale


def test_favourite_toggle(c):
    rid = tag(c, "Pancakes")
    csrf = csrf_from(c.get("recipes").text)
    r = c.post(
        "recipe-favourite",
        data={"csrf": csrf, "id": rid, "on": "1", "back": "recipes?all=1"},
        follow_redirects=False,
    )
    assert r.headers["location"] == f"recipes?all=1#r-{rid}"
    assert 'aria-pressed="true"' in c.get("recipes?all=1").text
    c.post("recipe-favourite", data={"csrf": csrf, "id": rid, "on": "0"})
    assert 'aria-pressed="false"' in c.get("recipes?all=1").text


def test_posts_need_csrf(c):
    assert c.post("meal-plan", data={"day": "2026-12-01", "name": "x"}).status_code == 400
    assert c.post("recipe-add", data={"name": "x"}).status_code == 400
    for path in ("recipe-edit", "recipe-favourite", "recipe-delete"):
        assert c.post(path, data={"id": "1", "name": "x"}).status_code == 400, path


def test_no_absolute_links(c):
    plan(c, "2026-12-02", "Curry")
    for path in ("meals", "recipes", "recipes?all=1", "recipes?meal=dinner"):
        assert not re.search(r'(href|action|src)="/', c.get(path).text), path


def test_in_place_updates_do_not_add_history(c):
    csrf = csrf_from(c.get("babies").text)
    c.post("baby-add", data={"csrf": csrf, "name": "Mia", "birth_date": "2026-08-01"})
    pages = (("meals", "week"), ("shopping", "list"), ("month", "month"), ("baby", "babylog"))
    for path, section in pages:
        html = c.get(path).text
        tag = re.search(rf'<section id="{section}"[^>]*>', html).group(0)
        assert 'hx-push-url="false"' in tag, path
