"""Page helpers shared by all routes: templates, CSRF, redirects, flash messages."""

from __future__ import annotations

import hmac
import secrets
from datetime import date
from importlib import resources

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


def render(request: Request, name: str, status_code: int = 200, **context: object) -> Response:
    context.setdefault("user", None)
    context.setdefault("flash", request.session.pop("flash", None))
    return templates.TemplateResponse(
        request, name, {"csrf": csrf_token(request), **context}, status_code=status_code
    )


def redirect(to: str) -> RedirectResponse:
    """303 so a POST is followed by a GET. `to` must be relative (no leading "/")."""
    return RedirectResponse(to, status_code=303)


def flash(request: Request, message: str) -> None:
    request.session["flash"] = message
