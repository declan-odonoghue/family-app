from __future__ import annotations

import re

import pytest

from family_app.web import THEME_COOKIE

from .conftest import ALICE, csrf_from, do_login


@pytest.fixture
def c(set_up_client):
    assert do_login(set_up_client, *ALICE).status_code == 303
    return set_up_client


def theme_attr(html: str) -> str:
    m = re.search(r'<html lang="en" data-theme="(\w+)">', html)
    assert m
    return m.group(1)


def switch(c, referer: str | None = "http://testserver/shopping"):
    csrf = csrf_from(c.get("/").text)
    headers = {"referer": referer} if referer else {}
    return c.post("theme", data={"csrf": csrf}, headers=headers, follow_redirects=False)


def test_default_is_auto(c):
    assert theme_attr(c.get("/").text) == "auto"


def test_switch_cycles_auto_dark_light(c):
    seen = []
    for _ in range(3):
        r = switch(c)
        assert r.status_code == 303
        seen.append(theme_attr(c.get("/").text))
    assert seen == ["dark", "light", "auto"]


def test_cookie_is_long_lived_and_http_only(c):
    r = switch(c)
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{THEME_COOKIE}=dark")
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Max-Age=315360000" in cookie


@pytest.mark.parametrize(
    ("referer", "back"),
    [
        ("http://testserver/shopping", "shopping"),
        ("http://testserver/month?owner=me", "month?owner=me"),
        ("http://testserver/", "./"),
        ("http://testserver/some/prefix/tasks", "tasks"),  # behind a proxy sub-path
        ("https://evil.example/shopping", "./"),
        (None, "./"),
    ],
)
def test_switch_returns_to_the_same_page(c, referer, back):
    assert switch(c, referer).headers["location"] == back


def test_unknown_cookie_value_is_ignored(c):
    c.cookies.set(THEME_COOKIE, "neon")
    assert theme_attr(c.get("/").text) == "auto"


def test_switch_is_on_the_login_page_too(client):
    page = client.get("setup").text
    assert 'action="theme"' in page


def test_switch_needs_csrf(c):
    assert c.post("theme").status_code == 400
