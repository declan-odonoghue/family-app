"""Routes for the shopping list. Top-level paths only (see task_routes.py)."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, Response

from . import auth, db, shopping
from .web import check_csrf, flash, redirect, render


def _int(value: object) -> int | None:
    try:
        return int(str(value))
    except ValueError:
        return None


def register(
    app: FastAPI,
    conn: sqlite3.Connection,
    current_user: Callable[[Request], auth.User | None],
) -> None:
    def login_needed() -> Response:
        return redirect("setup" if auth.user_count(conn) == 0 else "login")

    @app.get("/shopping", response_class=HTMLResponse)
    async def shopping_page(request: Request) -> Response:
        user = current_user(request)
        if user is None:
            return login_needed()
        groups, basket = shopping.list_items(conn)
        return render(
            request,
            "shopping.html",
            user=user,
            groups=groups,
            basket=basket,
            categories=shopping.CATEGORIES,
            suggestions=shopping.suggestions(conn),
        )

    @app.post("/shopping-add", dependencies=[Depends(check_csrf)])
    async def shopping_add(request: Request) -> Response:
        user = current_user(request)
        if user is None:
            return login_needed()
        form = await request.form()
        category = str(form.get("category", "")) or None
        try:
            with db.transaction(conn):
                _, created = shopping.add_item(
                    conn,
                    str(form.get("item", "")),
                    user.id,
                    note=str(form.get("note", "")),
                    category=category,
                )
            if not created:
                flash(request, "That was already on the list.")
        except shopping.ShoppingError as exc:
            flash(request, str(exc))
        return redirect("shopping")

    @app.post("/shopping-item", dependencies=[Depends(check_csrf)])
    async def shopping_item(request: Request) -> Response:
        if current_user(request) is None:
            return login_needed()
        form = await request.form()
        item_id = _int(form.get("id"))
        action = str(form.get("action", ""))
        if item_id is None:
            return redirect("shopping")
        try:
            with db.transaction(conn):
                if action in ("tick", "untick"):
                    shopping.set_ticked(conn, item_id, action == "tick")
                elif action == "save":
                    shopping.update_item(
                        conn,
                        item_id,
                        note=str(form.get("note", "")),
                        category=str(form.get("category", "other")),
                    )
                elif action == "remove":
                    shopping.remove_item(conn, item_id)
        except shopping.ShoppingError as exc:
            flash(request, str(exc))
        return redirect("shopping")

    @app.post("/shopping-clear", dependencies=[Depends(check_csrf)])
    async def shopping_clear(request: Request) -> Response:
        if current_user(request) is None:
            return login_needed()
        with db.transaction(conn):
            shopping.clear_basket(conn)
        return redirect("shopping")
