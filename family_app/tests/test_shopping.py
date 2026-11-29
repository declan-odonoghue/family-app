from __future__ import annotations

import pytest

from family_app import auth, db, shopping


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "s.db")
    db.migrate(c)
    auth.create_initial_users(
        c, [("alice_example", "correct-horse-battery"), ("bob_example", "staple-paperclip")]
    )
    return c


ALICE, BOB = 1, 2


def names(groups):
    return {g.label: [i.name for i in g.items] for g in groups}


def test_add_and_group_in_category_order(conn):
    shopping.add_item(conn, "milk", ALICE, category="dairy")
    shopping.add_item(conn, "apples", BOB, category="produce")
    shopping.add_item(conn, "batteries", ALICE)
    groups, basket = shopping.list_items(conn)
    assert [g.label for g in groups] == ["Fruit & veg", "Dairy", "Other"]
    assert names(groups)["Dairy"] == ["Milk"]  # first letter capitalised
    assert groups[0].items[0].added_by_name == "bob_example"
    assert basket == []


def test_category_is_remembered(conn):
    item_id, _ = shopping.add_item(conn, "Milk", ALICE, category="dairy")
    shopping.set_ticked(conn, item_id, True)
    shopping.clear_basket(conn)
    shopping.add_item(conn, "milk", BOB)  # no category given
    groups, _ = shopping.list_items(conn)
    assert names(groups) == {"Dairy": ["Milk"]}


def test_changing_category_updates_memory(conn):
    item_id, _ = shopping.add_item(conn, "Hummus", ALICE)
    shopping.update_item(conn, item_id, category="dairy")
    assert shopping.remembered_category(conn, "hummus") == "dairy"


def test_no_duplicates_and_notes_merge(conn):
    first, created = shopping.add_item(conn, "Eggs", ALICE, note="6")
    assert created
    again, created = shopping.add_item(conn, "  eggs ", BOB, note="12")
    assert (again, created) == (first, False)
    shopping.add_item(conn, "EGGS", BOB, note="12")  # same note again: not repeated
    groups, _ = shopping.list_items(conn)
    (item,) = groups[0].items
    assert item.note == "6 + 12"


def test_adding_an_item_in_the_basket_puts_it_back(conn):
    item_id, _ = shopping.add_item(conn, "Bread", ALICE)
    shopping.set_ticked(conn, item_id, True)
    _, basket = shopping.list_items(conn)
    assert [i.name for i in basket] == ["Bread"]
    shopping.add_item(conn, "bread", BOB)
    groups, basket = shopping.list_items(conn)
    assert basket == [] and names(groups) == {"Other": ["Bread"]}


def test_tick_untick_and_clear_basket(conn):
    a, _ = shopping.add_item(conn, "Rice", ALICE)
    b, _ = shopping.add_item(conn, "Beans", ALICE)
    shopping.set_ticked(conn, a, True)
    shopping.set_ticked(conn, b, True)
    shopping.set_ticked(conn, b, False)
    assert shopping.clear_basket(conn) == 1
    groups, basket = shopping.list_items(conn)
    assert names(groups) == {"Other": ["Beans"]} and basket == []
    # Rice counts as bought once and is suggested first.
    shopping.add_item(conn, "Pasta", ALICE)
    assert shopping.suggestions(conn)[0] == "Rice"


def test_ticking_a_removed_item_fails_cleanly(conn):
    item_id, _ = shopping.add_item(conn, "Rice", ALICE)
    shopping.remove_item(conn, item_id)
    with pytest.raises(shopping.ShoppingError):
        shopping.set_ticked(conn, item_id, True)
    with pytest.raises(shopping.ShoppingError):
        shopping.update_item(conn, item_id, note="x")


@pytest.mark.parametrize("bad", ["", "   ", "x" * 81])
def test_invalid_names(conn, bad):
    with pytest.raises(shopping.ShoppingError):
        shopping.add_item(conn, bad, ALICE)


def test_unknown_category_falls_back(conn):
    shopping.add_item(conn, "Soap", ALICE, category="nonsense")
    groups, _ = shopping.list_items(conn)
    assert names(groups) == {"Other": ["Soap"]}
    item_id = groups[0].items[0].id
    with pytest.raises(shopping.ShoppingError):
        shopping.update_item(conn, item_id, category="nonsense")


def test_note_is_trimmed_and_capped(conn):
    item_id, _ = shopping.add_item(conn, "Flour", ALICE, note="  1   kg  ")
    groups, _ = shopping.list_items(conn)
    assert groups[0].items[0].note == "1 kg"
    shopping.update_item(conn, item_id, note="y" * 200)
    groups, _ = shopping.list_items(conn)
    assert len(groups[0].items[0].note) == shopping.MAX_NOTE
