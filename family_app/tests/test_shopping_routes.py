from __future__ import annotations

import re

import pytest

from .conftest import ALICE, csrf_from, do_login


@pytest.fixture
def c(set_up_client):
    assert do_login(set_up_client, *ALICE).status_code == 303
    return set_up_client


def add(c, item, **extra):
    csrf = csrf_from(c.get("shopping").text)
    return c.post(
        "shopping-add", data={"csrf": csrf, "item": item, **extra}, follow_redirects=False
    )


def item_id(html, name):
    m = re.search(
        r'name="id" value="(\d+)">\s*<button name="action" value="(?:un)?tick"[^>]*'
        + re.escape(name),
        html,
    )
    assert m, f"{name} not found"
    return m.group(1)


def post_item(c, item, action, **extra):
    csrf = csrf_from(c.get("shopping").text)
    return c.post(
        "shopping-item",
        data={"csrf": csrf, "id": item, "action": action, **extra},
        follow_redirects=False,
    )


def test_needs_login(set_up_client):
    r = set_up_client.get("shopping", follow_redirects=False)
    assert r.headers["location"] == "login"


def test_home_links_to_shopping(c):
    assert '<a class="tile tile-cart" href="shopping">' in c.get("/").text


def test_add_tick_untick_clear(c):
    r = add(c, "milk", note="2 l", category="dairy")
    assert r.status_code == 303 and r.headers["location"] == "shopping"
    page = c.get("shopping").text
    assert "<h2>Dairy</h2>" in page and "Milk" in page and "2 l" in page
    milk = item_id(page, "Milk")

    post_item(c, milk, "tick")
    page = c.get("shopping").text
    assert "In the basket" in page and "<h2>Dairy</h2>" not in page

    post_item(c, milk, "untick")
    assert "In the basket" not in c.get("shopping").text

    post_item(c, milk, "tick")
    csrf = csrf_from(c.get("shopping").text)
    c.post("shopping-clear", data={"csrf": csrf})
    page = c.get("shopping").text
    assert "The list is empty." in page
    # Remembered for next time.
    assert '<option value="Milk">' in page


def test_duplicate_shows_message(c):
    add(c, "Bread")
    add(c, "bread")
    page = c.get("shopping").text
    assert "already on the list" in page
    assert page.count('aria-label="Got Bread"') == 1


def test_empty_item_shows_message(c):
    add(c, "   ")
    assert "Type what you need." in c.get("shopping").text


def test_edit_note_and_category_then_remove(c):
    add(c, "Hummus")
    hummus = item_id(c.get("shopping").text, "Hummus")
    post_item(c, hummus, "save", note="big tub", category="dairy")
    page = c.get("shopping").text
    assert "<h2>Dairy</h2>" in page and "big tub" in page
    post_item(c, hummus, "remove")
    assert "Hummus" not in re.sub(
        r"<datalist.*?</datalist>", "", c.get("shopping").text, flags=re.S
    )


def test_stale_item_shows_message(c):
    post_item(c, "999", "tick")
    assert "no longer on the list" in c.get("shopping").text


def test_post_needs_csrf(c):
    assert c.post("shopping-add", data={"item": "x"}).status_code == 400


def test_no_absolute_links(c):
    add(c, "Milk")
    html = c.get("shopping").text
    assert not re.search(r'(href|action|src|hx-get)="/', html)
