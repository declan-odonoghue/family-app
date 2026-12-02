"""FastAPI application.

All links and redirects are relative (no leading "/"), so the app works unchanged
behind a reverse proxy that serves it under a sub-path.
"""

from __future__ import annotations

import logging
import os
import secrets
from contextlib import asynccontextmanager
from datetime import date, datetime
from importlib import resources
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Form, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import auth, baby_routes, db, home_routes, meal_routes, shopping_routes, task_routes
from .settings import Settings, load_settings
from .web import THEME_COOKIE, THEMES, back_to_referer, check_csrf, redirect, render, theme_of

log = logging.getLogger("family_app")

_PKG = resources.files("family_app")


def _load_or_create_secret_key(path: Path) -> str:
    if path.is_file():
        return path.read_text(encoding="utf-8").strip()
    key = secrets.token_urlsafe(48)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(key)
    return key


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
    app.state.today = date.today  # replaced in tests
    app.state.clock = lambda: datetime.now().time()  # time of day; replaced in tests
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
    async def healthz() -> str:
        conn.execute("SELECT 1")
        return "ok"

    @app.get("/login", response_class=HTMLResponse)
    async def login_form(request: Request) -> Response:
        if auth.user_count(conn) == 0:
            return redirect("setup")
        return render(request, "login.html")

    @app.post("/login", dependencies=[Depends(check_csrf)])
    async def login(
        request: Request,
        username: Annotated[str, Form()],
        password: Annotated[str, Form()],
    ) -> Response:
        user = auth.authenticate(conn, username, password)
        if user is None:
            log.info("Failed login attempt")
            return render(
                request, "login.html", status_code=401, error="Wrong username or password."
            )
        request.session.clear()
        request.session["user_id"] = user.id
        return redirect("./")

    @app.post("/logout", dependencies=[Depends(check_csrf)])
    async def logout(request: Request) -> Response:
        request.session.clear()
        return redirect("login")

    @app.post("/theme", dependencies=[Depends(check_csrf)])
    async def theme(request: Request) -> Response:
        """Switch this device to the next theme (auto -> dark -> light -> auto)."""
        current = theme_of(request)
        nxt = THEMES[(THEMES.index(current) + 1) % len(THEMES)]
        response = redirect(back_to_referer(request))
        response.set_cookie(
            THEME_COOKIE,
            nxt,
            max_age=10 * 365 * 24 * 3600,
            httponly=True,
            samesite="lax",
            secure=settings.secure_cookies,
        )
        return response

    @app.get("/setup", response_class=HTMLResponse)
    async def setup_form(request: Request) -> Response:
        if auth.user_count(conn) > 0:
            return redirect("login")
        return render(request, "setup.html")

    @app.post("/setup", dependencies=[Depends(check_csrf)])
    async def setup(
        request: Request,
        token: Annotated[str, Form()],
        username_1: Annotated[str, Form()],
        password_1: Annotated[str, Form()],
        username_2: Annotated[str, Form()],
        password_2: Annotated[str, Form()],
    ) -> Response:
        if auth.user_count(conn) > 0:
            return redirect("login")
        if not setup_token.check(token):
            log.info("Setup attempt with a wrong token")
            return render(
                request,
                "setup.html",
                status_code=403,
                error="That setup token is not right. Copy it from the app log.",
            )
        try:
            auth.create_initial_users(conn, [(username_1, password_1), (username_2, password_2)])
        except auth.SetupError as exc:
            return render(request, "setup.html", status_code=400, error=str(exc))
        setup_token.revoke()
        log.info("Setup complete: %d accounts created", auth.MAX_USERS)
        return redirect("login")

    home_routes.register(app, conn, current_user)
    task_routes.register(app, conn, current_user)
    shopping_routes.register(app, conn, current_user)
    meal_routes.register(app, conn, current_user)
    baby_routes.register(app, conn, current_user)
    return app
