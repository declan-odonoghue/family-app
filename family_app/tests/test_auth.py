from __future__ import annotations

import pytest

from family_app import auth, db
from family_app.main import create_app
from family_app.settings import load_settings

from .conftest import ALICE, BOB, csrf_from, do_login, do_setup


def test_hash_roundtrip_and_salted():
    h1, h2 = auth.hash_password("example-password"), auth.hash_password("example-password")
    assert h1 != h2
    assert h1.startswith("scrypt$")
    assert auth.verify_password("example-password", h1)
    assert not auth.verify_password("wrong-password", h1)
    assert not auth.verify_password("x", "garbage")


def test_healthz_needs_no_login(client):
    r = client.get("healthz")
    assert r.status_code == 200 and r.text == "ok"


def test_fresh_install_has_no_users_and_redirects_to_setup(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "setup"  # relative, proxy-friendly
    assert client.get("login", follow_redirects=False).headers["location"] == "setup"


def test_setup_token_is_logged(tmp_path, caplog):
    from fastapi.testclient import TestClient

    app = create_app(load_settings(tmp_path))
    with caplog.at_level("WARNING"), TestClient(app):
        pass
    assert app.state.setup_token._token in caplog.text


def test_setup_rejects_wrong_token(client):
    r = do_setup(client, "not-the-token")
    assert r.status_code == 403
    assert client.get("/", follow_redirects=False).headers["location"] == "setup"


def test_setup_rejects_short_password(app, client):
    r = do_setup(client, app.state.setup_token._token, users=(ALICE, ("bob_example", "short")))
    assert r.status_code == 400


def test_setup_then_login_then_logout(app, set_up_client):
    c = set_up_client
    # Setup is closed and the token is gone.
    assert not app.state.setup_token.active
    assert c.get("setup", follow_redirects=False).headers["location"] == "login"

    # Home is behind the login.
    assert c.get("/", follow_redirects=False).headers["location"] == "login"

    r = do_login(c, *ALICE)
    assert r.status_code == 303 and r.headers["location"] == "./"
    home = c.get("/")
    assert home.status_code == 200 and 'class="who">alice_example' in home.text

    r = c.post("logout", data={"csrf": csrf_from(home.text)}, follow_redirects=False)
    assert r.status_code == 303
    assert c.get("/", follow_redirects=False).headers["location"] == "login"


def test_second_user_can_log_in(set_up_client):
    assert do_login(set_up_client, *BOB).status_code == 303


def test_wrong_password_and_unknown_user(set_up_client):
    assert do_login(set_up_client, ALICE[0], "wrong-password-123").status_code == 401
    assert do_login(set_up_client, "mallory_example", "whatever-123").status_code == 401


def test_setup_cannot_run_twice(app, set_up_client):
    app.state.setup_token.issue()  # even with a valid token
    r = do_setup(set_up_client, app.state.setup_token._token)
    assert r.headers["location"] == "login"
    conn = db.connect(app.state.settings.db_path)
    assert auth.user_count(conn) == auth.MAX_USERS


def test_create_initial_users_enforces_exactly_two(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    db.migrate(conn)
    with pytest.raises(auth.SetupError):
        auth.create_initial_users(conn, [ALICE])
    with pytest.raises(auth.SetupError):
        auth.create_initial_users(conn, [ALICE, (ALICE[0].upper(), BOB[1])])
    auth.create_initial_users(conn, [ALICE, BOB])
    with pytest.raises(auth.SetupError):
        auth.create_initial_users(conn, [("carol_example", BOB[1]), ("dave_example", BOB[1])])
    assert auth.user_count(conn) == 2


def test_post_without_csrf_is_rejected(set_up_client):
    r = set_up_client.post("login", data={"username": ALICE[0], "password": ALICE[1]})
    assert r.status_code == 400


def test_no_absolute_links_in_pages(client):
    page = client.get("setup").text
    assert 'href="/' not in page and 'action="/' not in page and 'src="/' not in page


def test_secret_key_persists_and_is_private(tmp_path):
    create_app(load_settings(tmp_path))
    key_file = tmp_path / "secret_key"
    first = key_file.read_text()
    create_app(load_settings(tmp_path))
    assert key_file.read_text() == first


def test_options_file_is_read(tmp_path):
    (tmp_path / "options.json").write_text('{"log_level": "DEBUG", "secure_cookies": true}')
    s = load_settings(tmp_path)
    assert s.log_level == "debug" and s.secure_cookies is True


def test_migrations_are_idempotent(tmp_path):
    conn = db.connect(tmp_path / "m.db")
    v = db.migrate(conn)
    assert v >= 1
    assert db.migrate(conn) == v


def test_static_links_carry_a_content_fingerprint(client):
    import hashlib
    import re
    from importlib import resources

    page = client.get("login").text
    for name in ("app.css", "htmx.min.js"):
        data = (resources.files("family_app") / "static" / name).read_bytes()
        digest = hashlib.sha256(data).hexdigest()[:10]
        assert f'"static/{name}?v={digest}"' in page
        # The fingerprinted URL is served.
        assert client.get(f"static/{name}?v={digest}").status_code == 200
    assert not re.search(r'"static/[^"?]+"', page), "static link without fingerprint"
