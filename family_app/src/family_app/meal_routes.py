"""Routes for the meal planner and the recipe catalog. Top-level paths only."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable
from datetime import date, timedelta

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from starlette.datastructures import FormData

from . import auth, db, meals
from .web import check_csrf, flash, redirect, render

# A recipe list to go back to: "recipes" plus a query string, nothing else.
_SAFE_BACK = re.compile(r"^recipes(\?[A-Za-z0-9=&%+._-]*)?$")


def _back(form: FormData, recipe_id: int | None = None) -> str:
    back = str(form.get("back", ""))
    back = back if _SAFE_BACK.match(back) else "recipes?all=1"
    return f"{back}#r-{recipe_id}" if recipe_id is not None else back


def _int(value: object) -> int | None:
    try:
        return int(str(value))
    except ValueError:
        return None


def _date(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def register(
    app: FastAPI,
    conn: sqlite3.Connection,
    current_user: Callable[[Request], auth.User | None],
) -> None:
    def today() -> date:
        return app.state.today()

    def login_needed() -> Response:
        return redirect("setup" if auth.user_count(conn) == 0 else "login")

    def week_url(monday: date) -> str:
        return f"meals?week={monday.isoformat()}"

    def back_to_week(form: FormData) -> Response:
        d = _date(form.get("week")) or today()
        return redirect(week_url(meals.week_start(d)))

    # ---- planner ------------------------------------------------------------------

    @app.get("/meals", response_class=HTMLResponse)
    async def meal_week(request: Request, week: str = "") -> Response:
        user = current_user(request)
        if user is None:
            return login_needed()
        now = today()
        monday = meals.week_start(_date(week) or now)
        days = meals.week(conn, monday)
        return render(
            request,
            "meals.html",
            user=user,
            today=now,
            monday=monday,
            sunday=monday + timedelta(days=6),
            days=days,
            planned=sum(1 for d in days if d.recipe_name),
            prev_week=week_url(monday - timedelta(days=7)),
            next_week=week_url(monday + timedelta(days=7)),
            this_week=week_url(meals.week_start(now)),
            is_this_week=monday == meals.week_start(now),
            recipe_names=meals.recipe_names(conn),
        )

    @app.post("/meal-plan", dependencies=[Depends(check_csrf)])
    async def meal_plan(request: Request) -> Response:
        user = current_user(request)
        if user is None:
            return login_needed()
        form = await request.form()
        day = _date(form.get("day"))
        if day is None:
            return back_to_week(form)
        try:
            with db.transaction(conn):
                if form.get("action") == "clear":
                    meals.clear_dinner(conn, day)
                else:
                    _, created = meals.plan_dinner(conn, day, str(form.get("name", "")), user.id)
                    if created:
                        flash(request, "New dish added to your recipes.")
        except meals.MealError as exc:
            flash(request, str(exc))
        return back_to_week(form)

    @app.post("/meal-copy", dependencies=[Depends(check_csrf)])
    async def meal_copy(request: Request) -> Response:
        user = current_user(request)
        if user is None:
            return login_needed()
        form = await request.form()
        target = meals.week_start(_date(form.get("week")) or today())
        with db.transaction(conn):
            filled = meals.copy_week(conn, target - timedelta(days=7), target, user.id)
        flash(
            request,
            f"Copied {filled} dinner{'s' if filled != 1 else ''} from last week."
            if filled
            else "Nothing to copy: last week had no dinners on this week's empty days.",
        )
        return redirect(week_url(target))

    # ---- recipe catalog -----------------------------------------------------------
    # "recipes" alone shows the category grid; with a filter (or all=1) it shows
    # the matching recipes, each with a ⋯ panel to edit its categories.

    @app.get("/recipes", response_class=HTMLResponse)
    async def recipe_list(request: Request) -> Response:
        user = current_user(request)
        if user is None:
            return login_needed()
        now = today()
        recipes = meals.list_recipes(conn, now)
        flt = meals.Filter.from_params(request.query_params)
        if not flt.active and request.query_params.get("all") != "1":
            return render(
                request,
                "recipe_grid.html",
                user=user,
                total=len(recipes),
                categories=meals.categories(recipes, now),
            )
        return render(
            request,
            "recipes.html",
            user=user,
            flt=flt,
            back=flt.url(),
            recipes=meals.filter_recipes(recipes, flt, now),
            narrow=meals.categories(recipes, now, flt) if flt.active else [],
            edit=_int(request.query_params.get("edit", "")),
            diets=meals.DIETS,
            meal_types=meals.MEALS,
            cuisines=meals.cuisines(conn),
        )

    @app.post("/recipe-add", dependencies=[Depends(check_csrf)])
    async def recipe_add(request: Request) -> Response:
        user = current_user(request)
        if user is None:
            return login_needed()
        form = await request.form()
        try:
            with db.transaction(conn):
                recipe_id, created = meals.find_or_create_recipe(
                    conn, str(form.get("name", "")), user.id
                )
        except meals.MealError as exc:
            flash(request, str(exc))
            return redirect("recipes")
        flash(
            request,
            "Added. Pick its categories below."
            if created
            else "That recipe is already in the list.",
        )
        return redirect(f"recipes?all=1&edit={recipe_id}#r-{recipe_id}")

    @app.post("/recipe-edit", dependencies=[Depends(check_csrf)])
    async def recipe_edit(request: Request) -> Response:
        if current_user(request) is None:
            return login_needed()
        form = await request.form()
        recipe_id = _int(form.get("id"))
        try:
            if recipe_id is None:
                raise meals.MealError("That recipe no longer exists.")
            with db.transaction(conn):
                meals.update_recipe(
                    conn,
                    recipe_id,
                    name=str(form.get("name", "")),
                    diet=str(form.get("diet", "")),
                    cuisine=str(form.get("cuisine", "")),
                    meals=[str(m) for m in form.getlist("meals")],
                    quick=form.get("quick") == "1",
                )
        except meals.MealError as exc:
            flash(request, str(exc))
        return redirect(_back(form, recipe_id))

    @app.post("/recipe-favourite", dependencies=[Depends(check_csrf)])
    async def recipe_favourite(request: Request) -> Response:
        if current_user(request) is None:
            return login_needed()
        form = await request.form()
        recipe_id = _int(form.get("id"))
        if recipe_id is not None:
            with db.transaction(conn):
                meals.set_favourite(conn, recipe_id, form.get("on") == "1")
        return redirect(_back(form, recipe_id))

    @app.post("/recipe-delete", dependencies=[Depends(check_csrf)])
    async def recipe_delete(request: Request) -> Response:
        if current_user(request) is None:
            return login_needed()
        form = await request.form()
        recipe_id = _int(form.get("id"))
        with db.transaction(conn):
            name = meals.delete_recipe(conn, recipe_id) if recipe_id is not None else None
        flash(request, f"Deleted “{name}”." if name else "That recipe no longer exists.")
        return redirect(_back(form))
