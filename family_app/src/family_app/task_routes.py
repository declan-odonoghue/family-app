"""Routes for "This month" and the task list.

All routes sit at the top level (no nested paths) so the relative links and
redirects resolve the same way behind a reverse proxy sub-path. Ids travel in
query strings or form fields.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable
from datetime import date

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from starlette.datastructures import FormData

from . import auth, db, tasks
from .schedule import MONTH_NAMES, UNITS, Schedule, parse_dates, parse_months
from .web import check_csrf, flash, redirect, render

OWNER_FILTERS = ("all", "me", "partner")
_SAFE_BACK = re.compile(r"^(month(\?owner=(all|me|partner))?|tasks)$")
MAX_TITLE = 100


def _back(form: FormData, default: str = "month") -> str:
    back = str(form.get("back", default))
    return back if _SAFE_BACK.match(back) else default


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
    def today() -> date:
        return app.state.today()

    def users() -> list[sqlite3.Row]:
        return conn.execute("SELECT id, username FROM users ORDER BY id").fetchall()

    def owner_slots(all_users: list[sqlite3.Row]) -> dict[int, int]:
        """Owner id -> 1 or 2 (order of sign-up), for the owner colour of a tile."""
        return {u["id"]: i for i, u in enumerate(all_users, start=1)}

    def login_needed() -> Response:
        return redirect("setup" if auth.user_count(conn) == 0 else "login")

    # ---- This month -------------------------------------------------------------

    @app.get("/month", response_class=HTMLResponse)
    async def month(request: Request, owner: str = "all") -> Response:
        user = current_user(request)
        if user is None:
            return login_needed()
        owner = owner if owner in OWNER_FILTERS else "all"
        all_users = users()
        partner = next((u for u in all_users if u["id"] != user.id), None)
        owner_id = {"me": user.id, "partner": partner["id"] if partner else None}.get(owner)
        now = today()
        with db.transaction(conn):
            tasks.ensure_all(conn, now)
        open_items, closed_items = tasks.month_items(conn, now, owner_id)
        return render(
            request,
            "month.html",
            user=user,
            users=all_users,
            owner_slots=owner_slots(all_users),
            partner=partner,
            owner=owner,
            back="month" if owner == "all" else f"month?owner={owner}",
            today=now,
            open_items=open_items,
            closed_items=closed_items,
            has_tasks=bool(conn.execute("SELECT 1 FROM tasks LIMIT 1").fetchone()),
        )

    @app.post("/item", dependencies=[Depends(check_csrf)])
    async def item(request: Request) -> Response:
        user = current_user(request)
        if user is None:
            return login_needed()
        form = await request.form()
        occurrence_id = _int(form.get("id"))
        action = str(form.get("action", ""))
        if occurrence_id is None:
            return redirect(_back(form))
        try:
            with db.transaction(conn):
                if action == "owner":
                    owner_id = _int(form.get("owner"))
                    if owner_id is not None and owner_id not in {u["id"] for u in users()}:
                        owner_id = None
                    tasks.set_owner(conn, occurrence_id, owner_id)
                elif action in tasks.ACTIONS:
                    tasks.apply_action(conn, occurrence_id, action, user.id, today())
        except tasks.ActionError as exc:
            flash(request, str(exc))
        return redirect(_back(form))

    # ---- Task list --------------------------------------------------------------

    @app.get("/tasks", response_class=HTMLResponse)
    async def task_list(request: Request) -> Response:
        user = current_user(request)
        if user is None:
            return login_needed()
        rows = tasks.list_tasks(conn)
        archived = tasks.list_tasks(conn, archived=True)
        return render(
            request,
            "tasks.html",
            user=user,
            owner_slots=owner_slots(users()),
            tasks=[(r, tasks.schedule_of(r).describe()) for r in rows],
            archived=[(r, tasks.schedule_of(r).describe()) for r in archived],
        )

    # ---- Add / edit ---------------------------------------------------------------

    def form_page(
        request: Request,
        user: auth.User,
        values: dict[str, object],
        task_id: int | None = None,
        error: str | None = None,
    ) -> Response:
        return render(
            request,
            "task_form.html",
            status_code=400 if error else 200,
            user=user,
            users=users(),
            values=values,
            task_id=task_id,
            error=error,
            month_names=MONTH_NAMES,
            units=UNITS,
        )

    def blank_values() -> dict[str, object]:
        return {
            "title": "",
            "notes": "",
            "area": "",
            "owner": "",
            "kind": "once",
            "months": [],
            "dates": "",
            "every": 1,
            "unit": "month",
            "fixed": False,
            "start": today().isoformat(),
            "due": "",
        }

    def values_from_task(row: sqlite3.Row) -> dict[str, object]:
        nd = tasks.next_due(conn, row)
        start = nd.isoformat() if nd else ""
        return {
            "title": row["title"],
            "notes": row["notes"],
            "area": row["area"],
            "owner": str(row["owner_id"] or ""),
            "kind": row["kind"],
            "months": [str(m) for m in tasks.schedule_of(row).months],
            "dates": tasks.dates_text(row),
            "every": row["every"],
            "unit": row["unit"],
            "fixed": bool(row["fixed"]),
            "start": start if row["kind"] == "interval" else today().isoformat(),
            "due": start if row["kind"] == "once" else "",
        }

    def values_from_form(form: FormData) -> dict[str, object]:
        return {
            "title": str(form.get("title", "")).strip(),
            "notes": str(form.get("notes", "")).strip(),
            "area": str(form.get("area", "")).strip(),
            "owner": str(form.get("owner", "")),
            "kind": str(form.get("kind", "")),
            "months": [str(m) for m in form.getlist("months")],
            "dates": str(form.get("dates", "")),
            "every": str(form.get("every", "1")),
            "unit": str(form.get("unit", "month")),
            "fixed": form.get("fixed") == "1",
            "start": str(form.get("start", "")),
            "due": str(form.get("due", "")),
        }

    def parse(values: dict[str, object]) -> tasks.TaskInput:
        title = str(values["title"])
        if not title:
            raise ValueError("Give the task a title.")
        if len(title) > MAX_TITLE:
            raise ValueError(f"Keep the title under {MAX_TITLE} characters.")
        owner_id = _int(values["owner"]) if values["owner"] else None
        if owner_id is not None and owner_id not in {u["id"] for u in users()}:
            raise ValueError("Pick an owner from the list.")
        kind = str(values["kind"])
        if kind == "months":
            schedule = Schedule("months", months=parse_months(list(values["months"])))  # type: ignore[arg-type]
        elif kind == "dates":
            schedule = Schedule("dates", dates=parse_dates(str(values["dates"])))
        elif kind == "interval":
            every = _int(values["every"])
            if every is None or not 1 <= every <= 365:
                raise ValueError("'Every' must be a number from 1 to 365.")
            try:
                start = date.fromisoformat(str(values["start"]))
            except ValueError:
                raise ValueError("Pick the date it is next due.") from None
            schedule = Schedule(
                "interval",
                every=every,
                unit=str(values["unit"]),
                fixed=bool(values["fixed"]),
                start=start,
            )
        elif kind == "once":
            due = str(values["due"])
            try:
                schedule = Schedule("once", start=date.fromisoformat(due) if due else None)
            except ValueError:
                raise ValueError("That due date is not valid.") from None
        else:
            raise ValueError("Pick how often it repeats.")
        return tasks.TaskInput(
            title=title,
            notes=str(values["notes"])[:2000],
            area=str(values["area"])[:50],
            owner_id=owner_id,
            schedule=schedule,
        )

    @app.get("/task-new", response_class=HTMLResponse)
    async def task_new_form(request: Request) -> Response:
        user = current_user(request)
        if user is None:
            return login_needed()
        return form_page(request, user, blank_values())

    @app.post("/task-new", dependencies=[Depends(check_csrf)])
    async def task_new(request: Request) -> Response:
        user = current_user(request)
        if user is None:
            return login_needed()
        values = values_from_form(await request.form())
        try:
            data = parse(values)
        except ValueError as exc:
            return form_page(request, user, values, error=str(exc))
        with db.transaction(conn):
            tasks.create_task(conn, data, today())
        flash(request, f"Added “{data.title}”.")
        return redirect("tasks")

    @app.get("/task-edit", response_class=HTMLResponse)
    async def task_edit_form(request: Request, id: int) -> Response:
        user = current_user(request)
        if user is None:
            return login_needed()
        row = tasks.get_task(conn, id)
        if row is None:
            flash(request, "That task no longer exists.")
            return redirect("tasks")
        return form_page(request, user, values_from_task(row), task_id=id)

    @app.post("/task-edit", dependencies=[Depends(check_csrf)])
    async def task_edit(request: Request) -> Response:
        user = current_user(request)
        if user is None:
            return login_needed()
        form = await request.form()
        task_id = _int(form.get("id"))
        if task_id is None or tasks.get_task(conn, task_id) is None:
            flash(request, "That task no longer exists.")
            return redirect("tasks")
        values = values_from_form(form)
        try:
            data = parse(values)
        except ValueError as exc:
            return form_page(request, user, values, task_id=task_id, error=str(exc))
        with db.transaction(conn):
            tasks.update_task(conn, task_id, data, today())
        flash(request, f"Saved “{data.title}”.")
        return redirect("tasks")

    # ---- Archive / restore / delete -----------------------------------------------

    def _task_action(name: str, fn: Callable[[int], None], message: str) -> None:
        @app.post(f"/{name}", dependencies=[Depends(check_csrf)])
        async def handler(request: Request) -> Response:
            if current_user(request) is None:
                return login_needed()
            form = await request.form()
            task_id = _int(form.get("id"))
            row = tasks.get_task(conn, task_id) if task_id is not None else None
            if row is None:
                flash(request, "That task no longer exists.")
            else:
                with db.transaction(conn):
                    fn(row["id"])
                flash(request, message.format(title=row["title"]))
            return redirect(_back(form, "tasks"))

        handler.__name__ = name.replace("-", "_")

    _task_action(
        "task-archive",
        lambda tid: tasks.archive_task(conn, tid),
        "Archived “{title}”. It won't come up again until you restore it.",
    )
    _task_action(
        "task-restore", lambda tid: tasks.restore_task(conn, tid, today()), "Restored “{title}”."
    )
    _task_action(
        "task-delete",
        lambda tid: tasks.delete_task(conn, tid),
        "Deleted “{title}” and its history.",
    )
