from __future__ import annotations

from datetime import date

import pytest

from family_app import auth, db, meals

D = date
ALICE, BOB = 1, 2
MON = D(2026, 11, 30)  # a Monday


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "m.db")
    db.migrate(c)
    auth.create_initial_users(
        c, [("alice_example", "correct-horse-battery"), ("bob_example", "staple-paperclip")]
    )
    return c


def names(week):
    return [d.recipe_name for d in week]


def test_week_starts_on_monday():
    assert meals.week_start(D(2026, 12, 3)) == MON  # Thursday
    assert meals.week_start(MON) == MON
    assert meals.week_start(D(2026, 12, 6)) == MON  # Sunday
    assert meals.week_start(D(2026, 12, 7)) == D(2026, 12, 7)


def test_empty_week_has_seven_days(conn):
    w = meals.week(conn, MON)
    assert [d.day for d in w][0] == MON and len(w) == 7
    assert names(w) == [None] * 7


def test_planning_a_new_name_adds_it_to_the_catalog(conn):
    _, created = meals.plan_dinner(conn, MON, "  spaghetti   bolognese ", ALICE)
    assert created
    assert meals.recipe_names(conn) == ["Spaghetti bolognese"]
    w = meals.week(conn, MON)
    assert w[0].recipe_name == "Spaghetti bolognese" and w[0].planned_by == "alice_example"


def test_planning_an_existing_name_reuses_it(conn):
    first, _ = meals.plan_dinner(conn, MON, "Curry", ALICE)
    again, created = meals.plan_dinner(conn, D(2026, 12, 2), "curry", BOB)
    assert (again, created) == (first, False)
    assert meals.count_recipes(conn) == 1


def test_replanning_a_day_replaces_it_and_clear_empties_it(conn):
    meals.plan_dinner(conn, MON, "Curry", ALICE)
    meals.plan_dinner(conn, MON, "Pizza", BOB)
    assert meals.dinner_on(conn, MON) == "Pizza"
    meals.clear_dinner(conn, MON)
    assert meals.dinner_on(conn, MON) is None
    assert meals.count_recipes(conn) == 2  # the catalog keeps both


def test_rename_and_clash(conn):
    rid, _ = meals.find_or_create_recipe(conn, "Lasagne", ALICE)
    meals.find_or_create_recipe(conn, "Risotto", ALICE)
    meals.plan_dinner(conn, MON, "Lasagne", ALICE)
    meals.rename_recipe(conn, rid, "vegetable lasagne")
    assert meals.dinner_on(conn, MON) == "Vegetable lasagne"  # plan follows the rename
    with pytest.raises(meals.MealError):
        meals.rename_recipe(conn, rid, "RISOTTO")
    with pytest.raises(meals.MealError):
        meals.rename_recipe(conn, 999, "Anything")


def test_delete_recipe_clears_its_days(conn):
    rid, _ = meals.plan_dinner(conn, MON, "Tacos", ALICE)
    meals.plan_dinner(conn, D(2026, 12, 4), "Tacos", ALICE)
    assert meals.delete_recipe(conn, rid) == "Tacos"
    assert names(meals.week(conn, MON)) == [None] * 7
    assert meals.delete_recipe(conn, rid) is None


def test_list_recipes_shows_last_and_next(conn):
    meals.plan_dinner(conn, D(2026, 11, 20), "Curry", ALICE)
    meals.plan_dinner(conn, D(2026, 11, 27), "Curry", ALICE)
    meals.plan_dinner(conn, D(2026, 12, 3), "Curry", ALICE)
    meals.find_or_create_recipe(conn, "Fish pie", BOB)
    curry, fish = meals.list_recipes(conn, today=D(2026, 11, 29))
    assert (curry.name, curry.times_planned) == ("Curry", 3)
    assert curry.last_planned == D(2026, 11, 27) and curry.next_planned == D(2026, 12, 3)
    assert (fish.times_planned, fish.last_planned, fish.next_planned) == (0, None, None)


def test_copy_week_fills_only_empty_days(conn):
    last = D(2026, 11, 23)
    meals.plan_dinner(conn, last, "Curry", ALICE)  # Mon
    meals.plan_dinner(conn, D(2026, 11, 24), "Pizza", ALICE)  # Tue
    meals.plan_dinner(conn, D(2026, 12, 1), "Soup", BOB)  # this Tue, already planned
    assert meals.copy_week(conn, last, MON, BOB) == 1
    assert names(meals.week(conn, MON))[:2] == ["Curry", "Soup"]


@pytest.mark.parametrize("bad", ["", "   ", "x" * 101])
def test_invalid_names(conn, bad):
    with pytest.raises(meals.MealError):
        meals.plan_dinner(conn, MON, bad, ALICE)


def test_filter_ignores_unknown_values_and_builds_links():
    flt = meals.Filter.from_params({"diet": "carnivore", "meal": "dinner", "quick": "yes"})
    assert flt == meals.Filter(meal="dinner")
    assert flt.url() == "recipes?meal=dinner" and flt.title() == "Dinner"
    assert meals.Filter().url() == "recipes?all=1" and meals.Filter().title() == "All recipes"
    both = meals.Filter(favourite=True, cuisine="Sri Lankan")
    assert both.url() == "recipes?favourite=1&cuisine=Sri+Lankan"
    assert both.parts() == [
        ("Favourites", "recipes?cuisine=Sri+Lankan"),
        ("Sri Lankan", "recipes?favourite=1"),
    ]


def test_update_recipe_saves_categories(conn):
    rid, _ = meals.find_or_create_recipe(conn, "Moussaka", ALICE)
    meals.update_recipe(
        conn,
        rid,
        name="Moussaka",
        diet="meat",
        cuisine="  greek ",
        meals=["dinner", "x"],
        quick=False,
    )
    meals.set_favourite(conn, rid, True)
    (r,) = meals.list_recipes(conn, MON)
    assert (r.diet, r.cuisine, r.meals, r.quick, r.favourite) == (
        "meat",
        "Greek",
        ("dinner",),
        False,
        True,
    )
    assert r.tags == ["Meat", "Greek", "Dinner"]
    meals.update_recipe(conn, rid, name="Moussaka", diet="", cuisine="", meals=[], quick=True)
    (r,) = meals.list_recipes(conn, MON)
    assert (r.diet, r.cuisine, r.meals, r.tags) == (None, "", (), ["Quick"])
    assert meals.cuisines(conn) == []
