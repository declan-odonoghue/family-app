"""Recipe catalog and the weekly dinner plan.

Rules:
- A recipe has a unique name (case-insensitive) and optional categories: a
  diet, a cuisine, the meals it suits, "quick" and a favourite star. The recipe
  page groups recipes by these, plus two worked out from the plan: "not made
  lately" and "most made".
- Each day has at most one dinner, always a recipe from the catalog. Typing a
  name that is not in the catalog yet adds it, so planning never needs a detour.
- Weeks run Monday to Sunday.
- Deleting a recipe removes it from every day it was planned on.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from datetime import date, timedelta
from urllib.parse import urlencode

MAX_NAME = 100
MAX_CUISINE = 40
DIETS = {"vegan": "Vegan", "vegetarian": "Vegetarian", "fish": "Fish", "meat": "Meat"}
MEALS = {
    "breakfast": "Breakfast",
    "lunch": "Lunch",
    "dinner": "Dinner",
    "snack": "Snack",
    "dessert": "Dessert & baking",
}
STALE_DAYS = 60  # "not made lately": not planned in this many days, nor coming up
REGULAR_TIMES = 3  # "most made": planned at least this many times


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
    diet: str | None = None
    cuisine: str = ""
    meals: tuple[str, ...] = ()
    quick: bool = False
    favourite: bool = False

    @property
    def tags(self) -> list[str]:
        """Category labels, for the line under the name."""
        out = [DIETS[self.diet]] if self.diet else []
        if self.cuisine:
            out.append(self.cuisine)
        out += [MEALS[m] for m in self.meals]
        if self.quick:
            out.append("Quick")
        return out


def clean_cuisine(text: str) -> str:
    text = " ".join(text.split())[:MAX_CUISINE]
    return text[:1].upper() + text[1:]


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
    meals_of: dict[int, list[str]] = {}
    for r in conn.execute("SELECT recipe_id, meal FROM recipe_meals"):
        meals_of.setdefault(r["recipe_id"], []).append(r["meal"])
    rows = conn.execute(
        """
        SELECT r.id, r.name, r.diet, r.cuisine, r.quick, r.favourite,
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
            diet=r["diet"],
            cuisine=r["cuisine"],
            meals=tuple(m for m in MEALS if m in meals_of.get(r["id"], ())),
            quick=bool(r["quick"]),
            favourite=bool(r["favourite"]),
        )
        for r in rows
    ]


def update_recipe(
    conn: sqlite3.Connection,
    recipe_id: int,
    *,
    name: str,
    diet: str,
    cuisine: str,
    meals: list[str],
    quick: bool,
) -> None:
    """Save a recipe's name and categories (the favourite star is set on its own)."""
    rename_recipe(conn, recipe_id, name)
    conn.execute(
        "UPDATE recipes SET diet = ?, cuisine = ?, quick = ? WHERE id = ?",
        (diet if diet in DIETS else None, clean_cuisine(cuisine), int(quick), recipe_id),
    )
    conn.execute("DELETE FROM recipe_meals WHERE recipe_id = ?", (recipe_id,))
    conn.executemany(
        "INSERT INTO recipe_meals (recipe_id, meal) VALUES (?, ?)",
        [(recipe_id, m) for m in MEALS if m in meals],
    )


def set_favourite(conn: sqlite3.Connection, recipe_id: int, on: bool) -> None:
    conn.execute("UPDATE recipes SET favourite = ? WHERE id = ?", (int(on), recipe_id))


def cuisines(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT DISTINCT cuisine FROM recipes WHERE cuisine != '' ORDER BY cuisine COLLATE NOCASE"
    )
    return [r["cuisine"] for r in rows]


# ---- categories ---------------------------------------------------------------------


@dataclass(frozen=True)
class Filter:
    """Which recipes to show. Every part that is set must match (AND)."""

    favourite: bool = False
    quick: bool = False
    stale: bool = False
    regular: bool = False
    diet: str = ""
    meal: str = ""
    cuisine: str = ""

    @classmethod
    def from_params(cls, params: Mapping[str, str]) -> Filter:
        diet, meal = params.get("diet", ""), params.get("meal", "")
        return cls(
            favourite=params.get("favourite") == "1",
            quick=params.get("quick") == "1",
            stale=params.get("stale") == "1",
            regular=params.get("regular") == "1",
            diet=diet if diet in DIETS else "",
            meal=meal if meal in MEALS else "",
            cuisine=clean_cuisine(params.get("cuisine", "")),
        )

    @property
    def active(self) -> bool:
        return any(getattr(self, f.name) for f in fields(self))

    def url(self) -> str:
        """Relative link to this list ("recipes?all=1" when nothing is set)."""
        params = {}
        for f in fields(self):
            value = getattr(self, f.name)
            if value:
                params[f.name] = "1" if value is True else value
        return "recipes?" + (urlencode(params) if params else "all=1")

    def parts(self) -> list[tuple[str, str]]:
        """(label, link without this part) for each part that is set."""
        labels = {
            "favourite": "Favourites",
            "quick": "Quick",
            "stale": "Not made lately",
            "regular": "Most made",
            "diet": DIETS.get(self.diet, ""),
            "meal": MEALS.get(self.meal, ""),
            "cuisine": self.cuisine,
        }
        out = []
        for key, label in labels.items():
            value = getattr(self, key)
            if value:
                rest = replace(self, **{key: False if value is True else ""})
                out.append((label, rest.url()))
        return out

    def title(self) -> str:
        return " · ".join(label for label, _ in self.parts()) or "All recipes"

    def matches(self, r: Recipe, today: date) -> bool:
        checks = [
            not self.favourite or r.favourite,
            not self.quick or r.quick,
            not self.stale or is_stale(r, today),
            not self.regular or r.times_planned >= REGULAR_TIMES,
            # Vegan dishes are vegetarian too.
            not self.diet or r.diet == self.diet or (self.diet, r.diet) == ("vegetarian", "vegan"),
            not self.meal or self.meal in r.meals,
            not self.cuisine or r.cuisine.casefold() == self.cuisine.casefold(),
        ]
        return all(checks)


def is_stale(r: Recipe, today: date) -> bool:
    """Nothing coming up, and not planned in the last STALE_DAYS days (or ever)."""
    if r.next_planned is not None:
        return False
    return r.last_planned is None or (today - r.last_planned).days > STALE_DAYS


def filter_recipes(recipes: list[Recipe], flt: Filter, today: date) -> list[Recipe]:
    out = [r for r in recipes if flt.matches(r, today)]
    if flt.regular:
        out.sort(key=lambda r: -r.times_planned)  # stable: ties stay by name
    elif flt.stale:
        out.sort(key=lambda r: (r.last_planned is None, r.last_planned or today))
    return out


@dataclass(frozen=True)
class Category:
    label: str
    url: str
    count: int
    group: str  # "special", "diet", "meal" or "cuisine": sets the tile colour


def categories(recipes: list[Recipe], today: date, base: Filter | None = None) -> list[Category]:
    """Every category with at least one recipe, narrowing `base` (default: none).

    On the start page this is the grid. Under a filter it lists what can narrow
    the list further: parts already set, and categories every recipe in the
    list has anyway, are left out.
    """
    base = base or Filter()
    pool = filter_recipes(recipes, base, today)
    unique = {r.cuisine.casefold(): r.cuisine for r in recipes if r.cuisine}
    options: list[tuple[str, str, str, object]] = [
        ("special", "Favourites", "favourite", True),
        ("special", "Quick", "quick", True),
        ("special", "Not made lately", "stale", True),
        ("special", "Most made", "regular", True),
        *[("diet", label, "diet", key) for key, label in DIETS.items()],
        *[("meal", label, "meal", key) for key, label in MEALS.items()],
        *[("cuisine", c, "cuisine", c) for c in sorted(unique.values(), key=str.casefold)],
    ]
    out = []
    for group, label, key, value in options:
        if getattr(base, key):
            continue
        flt = replace(base, **{key: value})
        count = sum(1 for r in pool if flt.matches(r, today))
        if count == 0 or (base.active and count == len(pool)):
            continue
        out.append(Category(label, flt.url(), count, group))
    return out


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
