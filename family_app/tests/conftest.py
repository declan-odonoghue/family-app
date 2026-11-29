from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from family_app.main import create_app
from family_app.settings import load_settings

# Obviously fake sample accounts. Never put real names or passwords here.
ALICE = ("alice_example", "correct-horse-battery")
BOB = ("bob_example", "staple-paperclip-lamp")


def csrf_from(html: str) -> str:
    match = re.search(r'name="csrf" value="([^"]+)"', html)
    assert match, "no CSRF field in page"
    return match.group(1)


@pytest.fixture(autouse=True)
def fast_password_hashing(monkeypatch):
    """scrypt is slow on purpose; tests only need it to be correct. The cost is
    stored in each hash, so verification still exercises the real code path."""
    from family_app import auth

    monkeypatch.setattr(auth, "_N", 2**8)


@pytest.fixture
def app(tmp_path):
    return create_app(load_settings(tmp_path))


@pytest.fixture
def client(app):
    with TestClient(app) as c:  # runs lifespan, so the setup token is issued
        yield c


def do_setup(client: TestClient, token: str, users=(ALICE, BOB)):
    page = client.get("setup")
    return client.post(
        "setup",
        data={
            "csrf": csrf_from(page.text),
            "token": token,
            "username_1": users[0][0],
            "password_1": users[0][1],
            "username_2": users[1][0],
            "password_2": users[1][1],
        },
        follow_redirects=False,
    )


def do_login(client: TestClient, username: str, password: str):
    page = client.get("login")
    return client.post(
        "login",
        data={"csrf": csrf_from(page.text), "username": username, "password": password},
        follow_redirects=False,
    )


@pytest.fixture
def set_up_client(app, client):
    assert do_setup(client, app.state.setup_token._token).status_code == 303
    return client
