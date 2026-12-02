"""The home page: one tile per part of the app, each with a short summary."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response

from . import auth, baby, db, meals, shopping, tasks
from .web import redirect, render


@dataclass(frozen=True)
class Tile:
    title: str
    href: str | None  # None = coming soon
    icon: str  # name of an icon macro in home.html
    summary: str
    alert: bool = False  # highlight the summary (e.g. something overdue)


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def register(
    app: FastAPI,
    conn: sqlite3.Connection,
    current_user: Callable[[Request], auth.User | None],
) -> None:
    @app.get("/", response_class=HTMLResponse)
    async def home(request: Request) -> Response:
        user = current_user(request)
        if user is None:
            return redirect("setup" if auth.user_count(conn) == 0 else "login")

        today = app.state.today()
        with db.transaction(conn):
            tasks.ensure_all(conn, today)
        open_items, _ = tasks.month_items(conn, today)
        overdue = sum(1 for i in open_items if i.overdue)
        mine = sum(1 for i in open_items if i.owner_id == user.id)
        if open_items:
            todo_summary = f"{len(open_items)} to do this month · {mine} yours"
            if overdue:
                todo_summary += f" · {overdue} overdue"
        else:
            todo_summary = "Nothing due this month"

        to_get = shopping.count_to_get(conn)
        tonight = meals.dinner_on(conn, today)
        week_days = meals.week(conn, meals.week_start(today))
        planned = sum(1 for d in week_days if d.recipe_name)
        meal_summary = f"Tonight: {tonight}" if tonight else "Nothing planned tonight"
        meal_summary += f" · {planned}/7 this week"
        n_recipes = meals.count_recipes(conn)
        babies = baby.list_babies(conn)
        if not babies:
            baby_summary = "Add your baby to start the log"
        elif len(babies) == 1:
            b = babies[0]
            log = baby.day_log(conn, b.id, today, datetime.combine(today, app.state.clock()))
            baby_summary = f"{b.name}, {baby.age(b.birth_date, today).lower()}"
            baby_summary += f" · {_plural(log.milk_feeds + log.food_count, 'feed')} today"
            if log.daycare:
                baby_summary += " · daycare"
        else:
            baby_summary = " · ".join(
                f"{b.name}, {baby.age(b.birth_date, today).lower()}" for b in babies
            )
        tiles = [
            Tile("To-do", "month", "todo", todo_summary, alert=overdue > 0),
            Tile(
                "Shopping list",
                "shopping",
                "cart",
                _plural(to_get, "item") + " to get" if to_get else "Nothing on the list",
            ),
            Tile("Meal planner", "meals", "meals", meal_summary),
            Tile(
                "Recipes",
                "recipes",
                "recipes",
                _plural(n_recipes, "recipe") if n_recipes else "No recipes yet",
            ),
            Tile("Baby log", "baby" if babies else "babies", "baby", baby_summary),
        ]
        return render(request, "home.html", user=user, today=today, tiles=tiles)
