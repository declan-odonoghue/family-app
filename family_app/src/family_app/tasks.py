"""Tasks and their occurrences (each time a task comes due).

Rules:
- A task has at most one open occurrence (to do / in progress) at a time.
- The next occurrence is created once its window starts on or before the end of
  the current month, so "This month" shows everything due this month on the 1st.
- When a newer window of a calendar-based task has started while the old one is
  still open, the old one is closed as "missed" (floating intervals never miss:
  they stay overdue until done or skipped).
- Changing a task's schedule only affects the future: untouched to-do items are
  replaced, everything else (in progress, history) is kept.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from .schedule import (
    Schedule,
    Window,
    catch_up,
    first_window,
    format_dates,
    month_end,
    window_after,
)

OPEN = ("todo", "in_progress")
STATUS_LABELS = {
    "todo": "To do",
    "in_progress": "In progress",
    "done": "Done",
    "skipped": "Skipped",
    "missed": "Missed",
}


def _d(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


# ---- tasks ------------------------------------------------------------------------


@dataclass(frozen=True)
class TaskInput:
    title: str
    notes: str
    area: str
    owner_id: int | None
    schedule: Schedule


def _schedule_columns(s: Schedule) -> dict[str, object]:
    return {
        "kind": s.kind,
        "months": ",".join(str(m) for m in s.months),
        "dates": ",".join(f"{m:02d}-{d:02d}" for m, d in s.dates),
        "every": s.every,
        "unit": s.unit,
        "fixed": int(s.fixed),
        "start_date": s.start.isoformat() if s.start else None,
    }


def schedule_of(row: sqlite3.Row) -> Schedule:
    return Schedule(
        kind=row["kind"],
        months=tuple(int(m) for m in row["months"].split(",") if m),
        dates=tuple((int(md[:2]), int(md[3:])) for md in row["dates"].split(",") if md),
        every=row["every"],
        unit=row["unit"],
        fixed=bool(row["fixed"]),
        start=_d(row["start_date"]),
    )


def dates_text(row: sqlite3.Row) -> str:
    return format_dates(schedule_of(row).dates) if row["dates"] else ""


def create_task(conn: sqlite3.Connection, data: TaskInput, today: date) -> int:
    cols = {
        "title": data.title,
        "notes": data.notes,
        "area": data.area,
        "owner_id": data.owner_id,
        **_schedule_columns(data.schedule),
    }
    names = ", ".join(cols)
    marks = ", ".join(f":{k}" for k in cols)
    cur = conn.execute(f"INSERT INTO tasks ({names}) VALUES ({marks})", cols)  # noqa: S608
    task_id = cur.lastrowid
    if task_id is None:
        raise RuntimeError("insert did not return an id")
    ensure_task(conn, task_id, today)
    return task_id


def _following(s: Schedule, last: sqlite3.Row) -> Window | None:
    """The window after a closed occurrence.

    For interval tasks, a start date later than the last occurrence means the
    next due date was set by hand (edit form) and wins over the computed one.
    """
    last_start = _d(last["due_start"])
    if s.kind == "interval" and s.start and last_start and s.start > last_start:
        return Window(s.start, s.start)
    prev = Window(last_start, _d(last["due_end"]))
    return window_after(s, prev, closed_on=_d(last["completed_on"]))


def next_due(conn: sqlite3.Connection, task: sqlite3.Row) -> date | None:
    """For the edit form: when an interval task is next due, even if that item
    has not been created yet (it is only created in its own month)."""
    if task["kind"] == "interval":
        last = conn.execute(
            "SELECT * FROM occurrences WHERE task_id = ? ORDER BY id DESC LIMIT 1", (task["id"],)
        ).fetchone()
        if last is not None:
            if last["status"] in OPEN or last["status"] == "missed":
                return _d(last["due_start"])
            w = _following(schedule_of(task), last)
            return w.start if w else None
    return _d(task["start_date"])


def update_task(conn: sqlite3.Connection, task_id: int, data: TaskInput, today: date) -> None:
    old = get_task(conn, task_id)
    if old is None:
        raise KeyError(task_id)
    schedule_cols = _schedule_columns(data.schedule)
    # The form shows an interval task's *next due* date as its start; leaving it
    # unchanged is not a schedule change.
    current = _schedule_columns(schedule_of(old))
    nd = next_due(conn, old)
    current["start_date"] = nd.isoformat() if nd else None
    schedule_changed = current != schedule_cols
    cols = {
        "title": data.title,
        "notes": data.notes,
        "area": data.area,
        "owner_id": data.owner_id,
        **schedule_cols,
    }
    assignments = ", ".join(f"{k} = :{k}" for k in cols)
    conn.execute(
        f"UPDATE tasks SET {assignments}, updated_at = datetime('now') WHERE id = :id",  # noqa: S608
        {**cols, "id": task_id},
    )
    if schedule_changed:
        _drop_untouched_todo(conn, task_id)
        ensure_task(conn, task_id, today, restart=True)
        return
    if old["owner_id"] != data.owner_id:
        # New default owner applies to the open item too, if nobody changed it.
        conn.execute(
            "UPDATE occurrences SET owner_id = ? WHERE task_id = ? AND status = 'todo' "
            "AND owner_id IS ?",
            (data.owner_id, task_id, old["owner_id"]),
        )
    ensure_task(conn, task_id, today)


def _drop_untouched_todo(conn: sqlite3.Connection, task_id: int) -> None:
    conn.execute("DELETE FROM occurrences WHERE task_id = ? AND status = 'todo'", (task_id,))


def archive_task(conn: sqlite3.Connection, task_id: int) -> None:
    """Stop scheduling and hide it; history is kept."""
    conn.execute(
        "UPDATE tasks SET archived_at = datetime('now') WHERE id = ? AND archived_at IS NULL",
        (task_id,),
    )
    _drop_untouched_todo(conn, task_id)


def restore_task(conn: sqlite3.Connection, task_id: int, today: date) -> None:
    conn.execute("UPDATE tasks SET archived_at = NULL WHERE id = ?", (task_id,))
    ensure_task(conn, task_id, today, restart=True)


def delete_task(conn: sqlite3.Connection, task_id: int) -> None:
    """Permanent: removes the task and all of its history."""
    conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))


def get_task(conn: sqlite3.Connection, task_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()


def list_tasks(conn: sqlite3.Connection, archived: bool = False) -> list[sqlite3.Row]:
    return conn.execute(
        f"""
        SELECT t.*,
               u.username AS owner_name,
               last.completed_on AS last_done_on,
               lu.username AS last_done_by
        FROM tasks t
        LEFT JOIN users u ON u.id = t.owner_id
        LEFT JOIN occurrences last ON last.id = (
            SELECT id FROM occurrences
            WHERE task_id = t.id AND status = 'done'
            ORDER BY completed_on DESC, id DESC LIMIT 1)
        LEFT JOIN users lu ON lu.id = last.completed_by
        WHERE t.archived_at IS {"NOT" if archived else ""} NULL
        ORDER BY t.title COLLATE NOCASE
        """  # noqa: S608 - only a fixed keyword is interpolated
    ).fetchall()


# ---- occurrences ------------------------------------------------------------------


def ensure_task(conn: sqlite3.Connection, task_id: int, today: date, restart: bool = False) -> None:
    """Bring one task's occurrences up to date (see module docstring).

    restart=True (after a schedule change or restoring from the archive) starts
    from the schedule's first window instead of continuing from the history, but
    never repeats a window that was already done or skipped.
    """
    task = get_task(conn, task_id)
    if task is None or task["archived_at"] is not None:
        return
    s = schedule_of(task)
    rows = conn.execute(
        "SELECT * FROM occurrences WHERE task_id = ? ORDER BY id DESC LIMIT 1", (task_id,)
    ).fetchall()
    last = rows[0] if rows else None
    horizon = month_end(today)

    if restart and (last is None or last["status"] not in OPEN):
        w = first_window(s, today)
        if (
            w is not None
            and w.start is not None
            and last is not None
            and s.kind in ("months", "dates")
            and last["status"] in ("done", "skipped")
            and last["due_end"]
            and w.start <= date.fromisoformat(last["due_end"])
        ):
            w = window_after(s, w)
        if s.kind == "once" and last is not None:
            w = None  # a one-off that was already done stays done
    elif last is not None and last["status"] in OPEN:
        if s.floating or s.kind == "once":
            return
        nxt = window_after(s, Window(_d(last["due_start"]), _d(last["due_end"])))
        if nxt is None or nxt.start is None or nxt.start > today:
            return
        conn.execute("UPDATE occurrences SET status = 'missed' WHERE id = ?", (last["id"],))
        w: Window | None = nxt
    elif last is None:
        w = first_window(s, today)
    else:
        w = _following(s, last)

    if w is None:
        return
    w = catch_up(s, w, today)
    if w.start is not None and w.start > horizon:
        return  # not this month yet; created when its month comes
    conn.execute(
        "INSERT INTO occurrences (task_id, due_start, due_end, owner_id) VALUES (?, ?, ?, ?)",
        (
            task_id,
            w.start.isoformat() if w.start else None,
            w.end.isoformat() if w.end else None,
            task["owner_id"],
        ),
    )


def ensure_all(conn: sqlite3.Connection, today: date) -> None:
    for (task_id,) in conn.execute("SELECT id FROM tasks WHERE archived_at IS NULL").fetchall():
        ensure_task(conn, task_id, today)


@dataclass(frozen=True)
class Item:
    id: int
    task_id: int
    title: str
    notes: str
    area: str
    kind: str
    schedule: str
    due_start: date | None
    due_end: date | None
    status: str
    owner_id: int | None
    owner_name: str | None
    completed_on: date | None
    completed_by_name: str | None
    overdue: bool

    @property
    def status_label(self) -> str:
        return STATUS_LABELS[self.status]

    @property
    def is_open(self) -> bool:
        return self.status in OPEN

    @property
    def due_label(self) -> str:
        if self.due_start is None:
            return "No date"
        if self.due_start == self.due_end:
            return f"{self.due_start:%a %d %b}"
        if self.due_start.day == 1 and self.due_end == month_end(self.due_start):
            return f"Any time in {self.due_start:%B}"
        return f"{self.due_start:%d %b} – {self.due_end:%d %b}"


_ITEM_SQL = """
    SELECT o.*, t.title, t.notes, t.area, t.kind, t.months, t.dates, t.every, t.unit,
           t.fixed, t.start_date, ou.username AS owner_name, cu.username AS completed_by_name
    FROM occurrences o
    JOIN tasks t ON t.id = o.task_id
    LEFT JOIN users ou ON ou.id = o.owner_id
    LEFT JOIN users cu ON cu.id = o.completed_by
"""


def _item(row: sqlite3.Row, today: date) -> Item:
    due_end = _d(row["due_end"])
    status = row["status"]
    return Item(
        id=row["id"],
        task_id=row["task_id"],
        title=row["title"],
        notes=row["notes"],
        area=row["area"],
        kind=row["kind"],
        schedule=schedule_of(row).describe(),
        due_start=_d(row["due_start"]),
        due_end=due_end,
        status=status,
        owner_id=row["owner_id"],
        owner_name=row["owner_name"],
        completed_on=_d(row["completed_on"]),
        completed_by_name=row["completed_by_name"],
        overdue=status in OPEN and due_end is not None and due_end < today,
    )


def month_items(
    conn: sqlite3.Connection, today: date, owner_id: int | None = None
) -> tuple[list[Item], list[Item]]:
    """(open items due by the end of this month incl. overdue, items closed this month).

    With owner_id, only that person's items plus the "either of us" ones.
    """
    first, last = today.replace(day=1).isoformat(), month_end(today).isoformat()
    owner_sql, params = "", []
    if owner_id is not None:
        owner_sql, params = " AND (o.owner_id = ? OR o.owner_id IS NULL)", [owner_id]
    open_rows = conn.execute(
        _ITEM_SQL
        + " WHERE o.status IN ('todo', 'in_progress') AND (o.due_start IS NULL OR o.due_start <= ?)"
        + owner_sql
        + " ORDER BY o.due_end IS NULL, o.due_end, t.title COLLATE NOCASE",
        [last, *params],
    ).fetchall()
    closed_rows = conn.execute(
        _ITEM_SQL
        + " WHERE o.status IN ('done', 'skipped') AND o.completed_on BETWEEN ? AND ?"
        + owner_sql
        + " ORDER BY o.completed_on DESC, o.id DESC",
        [first, last, *params],
    ).fetchall()
    return [_item(r, today) for r in open_rows], [_item(r, today) for r in closed_rows]


class ActionError(ValueError):
    pass


ACTIONS = ("start", "done", "skip", "reopen")


def apply_action(
    conn: sqlite3.Connection, occurrence_id: int, action: str, user_id: int, today: date
) -> None:
    row = conn.execute("SELECT * FROM occurrences WHERE id = ?", (occurrence_id,)).fetchone()
    if row is None:
        raise ActionError("That item no longer exists.")
    status = row["status"]
    if (
        action == "reopen"
        and conn.execute(
            "SELECT 1 FROM occurrences WHERE task_id = ? AND id > ? AND status != 'todo'",
            (row["task_id"], occurrence_id),
        ).fetchone()
    ):
        raise ActionError("A newer one is already in progress or done.")
    owner = row["owner_id"] if row["owner_id"] is not None else user_id  # picking it up

    if action == "start" and status == "todo":
        conn.execute(
            "UPDATE occurrences SET status = 'in_progress', owner_id = ? WHERE id = ?",
            (owner, occurrence_id),
        )
    elif action in ("done", "skip") and status in OPEN:
        conn.execute(
            "UPDATE occurrences SET status = ?, owner_id = ?, completed_on = ?, completed_by = ? "
            "WHERE id = ?",
            (
                "done" if action == "done" else "skipped",
                owner,
                today.isoformat(),
                user_id,
                occurrence_id,
            ),
        )
        ensure_task(conn, row["task_id"], today)
    elif action == "reopen" and status in ("done", "skipped"):
        # Undo: remove the follow-up it created (if untouched) so only one is open.
        conn.execute(
            "DELETE FROM occurrences WHERE task_id = ? AND id > ? AND status = 'todo'",
            (row["task_id"], occurrence_id),
        )
        conn.execute(
            "UPDATE occurrences SET status = 'todo', completed_on = NULL, completed_by = NULL "
            "WHERE id = ?",
            (occurrence_id,),
        )
    else:
        raise ActionError("That change is not possible any more. The page has been refreshed.")


def set_owner(conn: sqlite3.Connection, occurrence_id: int, owner_id: int | None) -> None:
    conn.execute("UPDATE occurrences SET owner_id = ? WHERE id = ?", (owner_id, occurrence_id))
