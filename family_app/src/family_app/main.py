"""FastAPI application.

All links and redirects are relative (no leading "/"), so the app works unchanged
behind a reverse proxy that serves it under a sub-path.
"""

from __future__ import annotations

import hmac
import logging
import os
import secrets
from contextlib import asynccontextmanager
from importlib import resources
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from . import auth, db
from .settings import Settings, load_settings

log = logging.getLogger("family_app")

_PKG = resources.files("family_app")
templates = Jinja2Templates(directory=str(_PKG / "templates"))


def _load_or_create_secret_key(path: Path) -> str:
    if path.is_file():
        return path.read_text(encoding="utf-8").strip()
    key = secrets.token_urlsafe(48)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(key)
    return key


def _csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(24)
        request.session["csrf"] = token
    return token


async def check_csrf(request: Request) -> None:
    form = await request.form()
    sent = str(form.get("csrf", ""))
    expected = request.session.get("csrf", "")
    if not expected or not hmac.compare_digest(sent.encode(), expected.encode()):
        raise HTTPException(status_code=400, detail="Form expired. Reload the page and try again.")


def _render(request: Request, name: str, status_code: int = 200, **context: object) -> Response:
    context.setdefault("user", None)
    return templates.TemplateResponse(
        request, name, {"csrf": _csrf_token(request), **context}, status_code=status_code
    )


def _redirect(to: str) -> RedirectResponse:
    # 303 so a POST is followed by a GET. `to` is always relative.
    return RedirectResponse(to, status_code=303)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    setup_token = auth.SetupToken()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if auth.user_count(conn) == 0:
            token = setup_token.issue()
            log.warning(
                "No accounts yet. Open the app and go to setup with this one-time token: %s",
                token,
            )
        yield
        conn.close()

    app = FastAPI(
        title="Family app",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        root_path=settings.root_path,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.setup_token = setup_token
    app.add_middleware(
        SessionMiddleware,
        secret_key=_load_or_create_secret_key(settings.secret_key_path),
        session_cookie="family_app_session",
        max_age=60 * 60 * 24 * 30,
        same_site="lax",
        https_only=settings.secure_cookies,
    )
    app.mount("/static", StaticFiles(directory=str(_PKG / "static")), name="static")

    def current_user(request: Request) -> auth.User | None:
        user_id = request.session.get("user_id")
        return auth.get_user(conn, user_id) if isinstance(user_id, int) else None

    @app.get("/healthz", response_class=PlainTextResponse)
    def healthz() -> str:
        conn.execute("SELECT 1")
        return "ok"

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request) -> Response:
        user = current_user(request)
        if user is None:
            return _redirect("setup" if auth.user_count(conn) == 0 else "login")
        return _render(request, "home.html", user=user)

    @app.get("/login", response_class=HTMLResponse)
    def login_form(request: Request) -> Response:
        if auth.user_count(conn) == 0:
            return _redirect("setup")
        return _render(request, "login.html")

    @app.post("/login", dependencies=[Depends(check_csrf)])
    def login(
        request: Request,
        username: Annotated[str, Form()],
        password: Annotated[str, Form()],
    ) -> Response:
        user = auth.authenticate(conn, username, password)
        if user is None:
            log.info("Failed login attempt")
            return _render(
                request, "login.html", status_code=401, error="Wrong username or password."
            )
        request.session.clear()
        request.session["user_id"] = user.id
        return _redirect("./")

    @app.post("/logout", dependencies=[Depends(check_csrf)])
    def logout(request: Request) -> Response:
        request.session.clear()
        return _redirect("login")

    @app.get("/setup", response_class=HTMLResponse)
    def setup_form(request: Request) -> Response:
        if auth.user_count(conn) > 0:
            return _redirect("login")
        return _render(request, "setup.html")

    @app.post("/setup", dependencies=[Depends(check_csrf)])
    def setup(
        request: Request,
        token: Annotated[str, Form()],
        username_1: Annotated[str, Form()],
        password_1: Annotated[str, Form()],
        username_2: Annotated[str, Form()],
        password_2: Annotated[str, Form()],
    ) -> Response:
        if auth.user_count(conn) > 0:
            return _redirect("login")
        if not setup_token.check(token):
            log.info("Setup attempt with a wrong token")
            return _render(
                request,
                "setup.html",
                status_code=403,
                error="That setup token is not right. Copy it from the app log.",
            )
        try:
            auth.create_initial_users(conn, [(username_1, password_1), (username_2, password_2)])
        except auth.SetupError as exc:
            return _render(request, "setup.html", status_code=400, error=str(exc))
        setup_token.revoke()
        log.info("Setup complete: %d accounts created", auth.MAX_USERS)
        return _redirect("login")

    return app
