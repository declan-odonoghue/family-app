"""Routes for the baby log (`baby?id=1&day=YYYY-MM-DD`) and the list of babies.
Top-level paths only."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import date, datetime, timedelta

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from starlette.datastructures import FormData

from . import auth, baby, db
from .web import check_csrf, flash, redirect, render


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


def _details(form: FormData) -> dict[str, str]:
    """The kind-specific fields of an entry form."""
    return {k: str(form.get(k, "")) for k in ("milk", "ml", "food", "grams", "diaper", "until")}


def log_url(baby_id: int, day: date) -> str:
    return f"baby?id={baby_id}&day={day.isoformat()}"


def register(
    app: FastAPI,
    conn: sqlite3.Connection,
    current_user: Callable[[Request], auth.User | None],
) -> None:
    def today() -> date:
        return app.state.today()

    def now() -> datetime:
        return datetime.combine(today(), app.state.clock())

    def login_needed() -> Response:
        return redirect("setup" if auth.user_count(conn) == 0 else "login")

    def back_to_log(form: FormData) -> Response:
        baby_id = _int(form.get("id"))
        day = _date(form.get("day")) or today()
        return redirect(log_url(baby_id, day) if baby_id is not None else "baby")

    # ---- the day log --------------------------------------------------------------

    @app.get("/baby", response_class=HTMLResponse)
    async def baby_day(request: Request, id: str = "", day: str = "") -> Response:
        user = current_user(request)
        if user is None:
            return login_needed()
        babies = baby.list_babies(conn)
        if not babies:
            return redirect("babies")
        chosen = next((b for b in babies if str(b.id) == id), babies[0])
        now_ = now()
        shown = _date(day) or now_.date()
        is_today = shown == now_.date()
        return render(
            request,
            "baby.html",
            user=user,
            babies=babies,
            baby=chosen,
            day=shown,
            is_today=is_today,
            age=baby.age(chosen.birth_date, shown),
            log=baby.day_log(conn, chosen.id, shown, now_),
            fmt_duration=baby.fmt_duration,
            prev_day=log_url(chosen.id, shown - timedelta(days=1)),
            next_day=log_url(chosen.id, shown + timedelta(days=1)),
            today_url=log_url(chosen.id, now_.date()),
            kinds=baby.KINDS,
            entry_kinds=baby.ENTRY_KINDS,
            milk_types=baby.MILK,
            diaper_types=baby.DIAPERS,
            times=baby.time_options(),
            default_time=baby.fmt_minute(baby.round_down(now_.time()) if is_today else 12 * 60),
            food_names=baby.food_names(conn),
        )

    @app.post("/baby-log", dependencies=[Depends(check_csrf)])
    async def baby_log(request: Request) -> Response:
        user = current_user(request)
        if user is None:
            return login_needed()
        form = await request.form()
        baby_id, day = _int(form.get("id")), _date(form.get("day"))
        try:
            if baby_id is None or day is None:
                raise baby.BabyError("That baby is no longer in the app.")
            minute = baby.parse_minute(str(form.get("time", "")))
            kind = str(form.get("kind", ""))
            with db.transaction(conn):
                if kind == "wake":
                    baby.end_sleep(conn, baby_id, day, minute)
                else:
                    baby.add_event(
                        conn, baby_id, day, minute, kind, user_id=user.id, **_details(form)
                    )
        except baby.BabyError as exc:
            flash(request, str(exc))
        return back_to_log(form)

    @app.post("/baby-log-edit", dependencies=[Depends(check_csrf)])
    async def baby_log_edit(request: Request) -> Response:
        if current_user(request) is None:
            return login_needed()
        form = await request.form()
        event_id = _int(form.get("event"))
        try:
            if event_id is None:
                raise baby.BabyError("That entry was removed in the meantime.")
            minute = baby.parse_minute(str(form.get("time", "")))
            with db.transaction(conn):
                baby.update_event(
                    conn, event_id, minute, str(form.get("kind", "")), **_details(form)
                )
        except baby.BabyError as exc:
            flash(request, str(exc))
        return back_to_log(form)

    @app.post("/baby-log-delete", dependencies=[Depends(check_csrf)])
    async def baby_log_delete(request: Request) -> Response:
        if current_user(request) is None:
            return login_needed()
        form = await request.form()
        event_id = _int(form.get("event"))
        with db.transaction(conn):
            gone = baby.delete_event(conn, event_id) if event_id is not None else False
        if not gone:
            flash(request, "That entry was already removed.")
        return back_to_log(form)

    @app.post("/baby-daycare", dependencies=[Depends(check_csrf)])
    async def baby_daycare(request: Request) -> Response:
        if current_user(request) is None:
            return login_needed()
        form = await request.form()
        baby_id, day = _int(form.get("id")), _date(form.get("day"))
        if baby_id is not None and day is not None and baby.get_baby(conn, baby_id):
            with db.transaction(conn):
                baby.set_daycare(conn, baby_id, day, form.get("daycare") == "1")
        return back_to_log(form)

    # ---- babies -------------------------------------------------------------------

    @app.get("/babies", response_class=HTMLResponse)
    async def baby_list(request: Request) -> Response:
        user = current_user(request)
        if user is None:
            return login_needed()
        now_ = today()
        babies = [(b, baby.age(b.birth_date, now_)) for b in baby.list_babies(conn)]
        return render(request, "babies.html", user=user, babies=babies, today=now_)

    @app.post("/baby-add", dependencies=[Depends(check_csrf)])
    async def baby_add(request: Request) -> Response:
        if current_user(request) is None:
            return login_needed()
        form = await request.form()
        try:
            birth = baby.clean_birth_date(str(form.get("birth_date", "")), today())
            with db.transaction(conn):
                baby_id = baby.add_baby(conn, str(form.get("name", "")), birth)
        except baby.BabyError as exc:
            flash(request, str(exc))
            return redirect("babies")
        return redirect(log_url(baby_id, today()))

    @app.post("/baby-edit", dependencies=[Depends(check_csrf)])
    async def baby_edit(request: Request) -> Response:
        if current_user(request) is None:
            return login_needed()
        form = await request.form()
        baby_id = _int(form.get("id"))
        try:
            if baby_id is None:
                raise baby.BabyError("That baby is no longer in the app.")
            birth = baby.clean_birth_date(str(form.get("birth_date", "")), today())
            with db.transaction(conn):
                baby.update_baby(conn, baby_id, str(form.get("name", "")), birth)
        except baby.BabyError as exc:
            flash(request, str(exc))
        return redirect("babies")

    @app.post("/baby-delete", dependencies=[Depends(check_csrf)])
    async def baby_delete(request: Request) -> Response:
        if current_user(request) is None:
            return login_needed()
        form = await request.form()
        baby_id = _int(form.get("id"))
        with db.transaction(conn):
            name = baby.delete_baby(conn, baby_id) if baby_id is not None else None
        flash(
            request, f"Removed {name} and their log." if name else "That baby was already removed."
        )
        return redirect("babies")
