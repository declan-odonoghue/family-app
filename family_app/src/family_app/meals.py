"""Recipe catalog and the weekly dinner plan.

Rules:
- A recipe is (for now) just a unique name, case-insensitive.
- Each day has at most one dinner, always a recipe from the catalog. Typing a
  name that is not in the catalog yet adds it, so planning never needs a detour.
- Weeks run Monday to Sunday.
- Deleting a recipe removes it from every day it was planned on.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

MAX_NAME = 100


class MealError(ValueError):
    pass


def clean_name(name: str) -> str:
    name = " ".join(name.split())
    if not name:
        raise MealError("Type the name of a dish.")
    if len(name) > MAX_NAME:
        raise MealError(f"Keep the name under {MAX_NAME} characters.")
    return name[0].upper() + name[1:]


def week_start(day: date) -> date:
    """The Monday of the week `day` is in."""
    return day - timedelta(days=day.weekday())


# ---- recipes ------------------------------------------------------------------------


@dataclass(frozen=True)
class Recipe:
    id: int
    name: str
    times_planned: int
    last_planned: date | None
    next_planned: date | None


def find_or_create_recipe(
    conn: sqlite3.Connection, name: str, user_id: int | None
) -> tuple[int, bool]:
    """Returns (recipe id, created)."""
    name = clean_name(name)
    row = conn.execute("SELECT id FROM recipes WHERE name = ?", (name,)).fetchone()
    if row:
        return row["id"], False
    cur = conn.execute("INSERT INTO recipes (name, created_by) VALUES (?, ?)", (name, user_id))
    if cur.lastrowid is None:
        raise RuntimeError("insert did not return an id")
    return cur.lastrowid, True


def rename_recipe(conn: sqlite3.Connection, recipe_id: int, name: str) -> None:
    name = clean_name(name)
    clash = conn.execute(
        "SELECT id FROM recipes WHERE name = ? AND id != ?", (name, recipe_id)
    ).fetchone()
    if clash:
        raise MealError(f"There is already a recipe called “{name}”.")
    cur = conn.execute("UPDATE recipes SET name = ? WHERE id = ?", (name, recipe_id))
    if cur.rowcount == 0:
        raise MealError("That recipe no longer exists.")


def delete_recipe(conn: sqlite3.Connection, recipe_id: int) -> str | None:
    """Delete a recipe (and its planned days). Returns its name, or None if gone."""
    row = conn.execute("SELECT name FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
    if row is None:
        return None
    conn.execute("DELETE FROM recipes WHERE id = ?", (recipe_id,))
    return row["name"]


def list_recipes(conn: sqlite3.Connection, today: date) -> list[Recipe]:
    rows = conn.execute(
        """
        SELECT r.id, r.name,
               COUNT(m.day) AS times_planned,
               MAX(CASE WHEN m.day <= :today THEN m.day END) AS last_planned,
               MIN(CASE WHEN m.day > :today THEN m.day END) AS next_planned
        FROM recipes r LEFT JOIN meal_plan m ON m.recipe_id = r.id
        GROUP BY r.id
        ORDER BY r.name COLLATE NOCASE
        """,
        {"today": today.isoformat()},
    ).fetchall()
    return [
        Recipe(
            id=r["id"],
            name=r["name"],
            times_planned=r["times_planned"],
            last_planned=date.fromisoformat(r["last_planned"]) if r["last_planned"] else None,
            next_planned=date.fromisoformat(r["next_planned"]) if r["next_planned"] else None,
        )
        for r in rows
    ]


def recipe_names(conn: sqlite3.Connection) -> list[str]:
    return [
        r["name"] for r in conn.execute("SELECT name FROM recipes ORDER BY name COLLATE NOCASE")
    ]


def count_recipes(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM recipes").fetchone()[0]


# ---- the plan -----------------------------------------------------------------------


@dataclass(frozen=True)
class Day:
    day: date
    recipe_id: int | None
    recipe_name: str | None
    planned_by: str | None


def plan_dinner(
    conn: sqlite3.Connection, day: date, name: str, user_id: int | None
) -> tuple[int, bool]:
    """Plan `name` for `day` (replacing what was there). Returns (recipe id, new recipe)."""
    recipe_id, created = find_or_create_recipe(conn, name, user_id)
    conn.execute(
        """
        INSERT INTO meal_plan (day, recipe_id, planned_by) VALUES (?, ?, ?)
        ON CONFLICT(day) DO UPDATE SET recipe_id = excluded.recipe_id,
            planned_by = excluded.planned_by, updated_at = datetime('now')
        """,
        (day.isoformat(), recipe_id, user_id),
    )
    return recipe_id, created


def clear_dinner(conn: sqlite3.Connection, day: date) -> None:
    conn.execute("DELETE FROM meal_plan WHERE day = ?", (day.isoformat(),))


def week(conn: sqlite3.Connection, monday: date) -> list[Day]:
    days = [monday + timedelta(days=i) for i in range(7)]
    rows = {
        r["day"]: r
        for r in conn.execute(
            """
            SELECT m.day, m.recipe_id, r.name, u.username
            FROM meal_plan m JOIN recipes r ON r.id = m.recipe_id
            LEFT JOIN users u ON u.id = m.planned_by
            WHERE m.day BETWEEN ? AND ?
            """,
            (days[0].isoformat(), days[-1].isoformat()),
        )
    }
    out = []
    for d in days:
        r = rows.get(d.isoformat())
        out.append(
            Day(
                day=d,
                recipe_id=r["recipe_id"] if r else None,
                recipe_name=r["name"] if r else None,
                planned_by=r["username"] if r else None,
            )
        )
    return out


def copy_week(conn: sqlite3.Connection, from_monday: date, to_monday: date, user_id: int) -> int:
    """Fill the empty days of one week from the same weekdays of another. Returns
    how many days were filled; days already planned are left alone."""
    filled = 0
    for i in range(7):
        src = (from_monday + timedelta(days=i)).isoformat()
        dst = (to_monday + timedelta(days=i)).isoformat()
        cur = conn.execute(
            """
            INSERT INTO meal_plan (day, recipe_id, planned_by)
            SELECT ?, recipe_id, ? FROM meal_plan WHERE day = ?
            ON CONFLICT(day) DO NOTHING
            """,
            (dst, user_id, src),
        )
        filled += cur.rowcount
    return filled


def dinner_on(conn: sqlite3.Connection, day: date) -> str | None:
    row = conn.execute(
        "SELECT r.name FROM meal_plan m JOIN recipes r ON r.id = m.recipe_id WHERE m.day = ?",
        (day.isoformat(),),
    ).fetchone()
    return row["name"] if row else None
