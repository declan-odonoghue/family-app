"""Page helpers shared by all routes: templates, CSRF, redirects, flash messages."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import date
from functools import cache
from importlib import resources
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates

templates = Jinja2Templates(directory=str(resources.files("family_app") / "templates"))


def _day(value: str | date | None) -> str:
    """ISO date (or date) -> "Sun 29 Nov 2026"."""
    if not value:
        return ""
    d = value if isinstance(value, date) else date.fromisoformat(value)
    return d.strftime("%a %d %b %Y")


templates.env.filters["day"] = _day


@cache
def asset(name: str) -> str:
    """Relative URL for a static file with a content fingerprint, e.g.
    "static/app.css?v=3f2a9c01de". Files inside the installed package all carry
    a 1980 timestamp, so browsers would otherwise keep an old copy for years;
    a new fingerprint makes them fetch the new file."""
    data = (resources.files("family_app") / "static" / name).read_bytes()
    return f"static/{name}?v={hashlib.sha256(data).hexdigest()[:10]}"


templates.env.globals["asset"] = asset


def csrf_token(request: Request) -> str:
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


THEMES = ("auto", "dark", "light")  # also the order the header button cycles through
THEME_COOKIE = "family_app_theme"


def theme_of(request: Request) -> str:
    """Per-device theme choice from its cookie; "auto" follows the device setting."""
    value = request.cookies.get(THEME_COOKIE, "auto")
    return value if value in THEMES else "auto"


def back_to_referer(request: Request) -> str:
    """Relative URL of the page a form was posted from, for redirecting back.

    All routes are top level, so the last path segment (plus query) is enough and
    stays correct behind a reverse proxy sub-path. Anything else goes home.
    """
    referer = request.headers.get("referer", "")
    parsed = urlsplit(referer)
    if not referer or parsed.netloc != request.url.netloc:
        return "./"
    last = parsed.path.rsplit("/", 1)[-1]
    if not re.fullmatch(r"[a-z0-9-]*", last):
        return "./"
    query = f"?{parsed.query}" if parsed.query and re.fullmatch(r"[\w=&-]*", parsed.query) else ""
    return (last or "./") + query


def render(request: Request, name: str, status_code: int = 200, **context: object) -> Response:
    context.setdefault("user", None)
    context.setdefault("theme", theme_of(request))
    context.setdefault("flash", request.session.pop("flash", None))
    return templates.TemplateResponse(
        request, name, {"csrf": csrf_token(request), **context}, status_code=status_code
    )


def redirect(to: str) -> RedirectResponse:
    """303 so a POST is followed by a GET. `to` must be relative (no leading "/")."""
    return RedirectResponse(to, status_code=303)


def flash(request: Request, message: str) -> None:
    request.session["flash"] = message
