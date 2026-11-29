"""The shared shopping list.

Rules:
- One list. An item name appears at most once (case-insensitive). Adding an item
  that is already there merges the note instead of creating a duplicate; adding
  one that is in the basket puts it back on the list.
- Every added name is remembered with its category, so the next time it goes to
  the right category by itself and shows up as a suggestion.
- Ticked items stay (in the basket) until "Clear basket".
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

# Order = the order they are shown in, roughly the route through a supermarket.
CATEGORIES: dict[str, str] = {
    "produce": "Fruit & veg",
    "bakery": "Bakery",
    "meat_fish": "Meat & fish",
    "dairy": "Dairy",
    "cupboard": "Cupboard",
    "frozen": "Frozen",
    "drinks": "Drinks",
    "household": "Household",
    "other": "Other",
}
MAX_NAME = 80
MAX_NOTE = 80


class ShoppingError(ValueError):
    pass


@dataclass(frozen=True)
class Item:
    id: int
    name: str
    note: str
    category: str
    ticked: bool
    added_by_name: str | None

    @property
    def category_label(self) -> str:
        return CATEGORIES.get(self.category, CATEGORIES["other"])


@dataclass(frozen=True)
class Group:
    category: str
    label: str
    items: list[Item]


def clean_name(name: str) -> str:
    name = " ".join(name.split())
    if not name:
        raise ShoppingError("Type what you need.")
    if len(name) > MAX_NAME:
        raise ShoppingError(f"Keep it under {MAX_NAME} characters.")
    return name[0].upper() + name[1:]


def clean_note(note: str) -> str:
    return " ".join(note.split())[:MAX_NOTE]


def remembered_category(conn: sqlite3.Connection, name: str) -> str | None:
    row = conn.execute("SELECT category FROM shopping_memory WHERE name = ?", (name,)).fetchone()
    return row["category"] if row else None


def _remember(conn: sqlite3.Connection, name: str, category: str) -> None:
    conn.execute(
        "INSERT INTO shopping_memory (name, category) VALUES (?, ?) "
        "ON CONFLICT(name) DO UPDATE SET category = excluded.category, last_used = datetime('now')",
        (name, category),
    )


def add_item(
    conn: sqlite3.Connection,
    name: str,
    user_id: int | None,
    note: str = "",
    category: str | None = None,
) -> tuple[int, bool]:
    """Add to the list. Returns (item id, created). `category` None = remembered or Other."""
    name, note = clean_name(name), clean_note(note)
    if category is not None and category not in CATEGORIES:
        category = None
    category = category or remembered_category(conn, name) or "other"

    existing = conn.execute("SELECT * FROM shopping_items WHERE name = ?", (name,)).fetchone()
    if existing is None:
        cur = conn.execute(
            "INSERT INTO shopping_items (name, note, category, added_by) VALUES (?, ?, ?, ?)",
            (name, note, category, user_id),
        )
        _remember(conn, name, category)
        if cur.lastrowid is None:
            raise RuntimeError("insert did not return an id")
        return cur.lastrowid, True

    merged = existing["note"]
    if note and note.lower() not in merged.lower():
        merged = f"{merged} + {note}" if merged else note
    conn.execute(
        "UPDATE shopping_items SET note = ?, ticked_at = NULL WHERE id = ?",
        (clean_note(merged), existing["id"]),
    )
    return existing["id"], False


def update_item(
    conn: sqlite3.Connection, item_id: int, note: str | None = None, category: str | None = None
) -> None:
    row = conn.execute("SELECT name FROM shopping_items WHERE id = ?", (item_id,)).fetchone()
    if row is None:
        raise ShoppingError("That item is no longer on the list.")
    if note is not None:
        conn.execute("UPDATE shopping_items SET note = ? WHERE id = ?", (clean_note(note), item_id))
    if category is not None:
        if category not in CATEGORIES:
            raise ShoppingError("Pick a category from the list.")
        conn.execute("UPDATE shopping_items SET category = ? WHERE id = ?", (category, item_id))
        _remember(conn, row["name"], category)


def set_ticked(conn: sqlite3.Connection, item_id: int, ticked: bool) -> None:
    if ticked:
        sql = (
            "UPDATE shopping_items SET ticked_at = COALESCE(ticked_at, datetime('now')) "
            "WHERE id = ?"
        )
    else:
        sql = "UPDATE shopping_items SET ticked_at = NULL WHERE id = ?"
    cur = conn.execute(sql, (item_id,))
    if cur.rowcount == 0:
        raise ShoppingError("That item is no longer on the list.")


def remove_item(conn: sqlite3.Connection, item_id: int) -> None:
    conn.execute("DELETE FROM shopping_items WHERE id = ?", (item_id,))


def clear_basket(conn: sqlite3.Connection) -> int:
    """Remove ticked items, counting them as bought. Returns how many."""
    conn.execute(
        "UPDATE shopping_memory SET times_bought = times_bought + 1, last_used = datetime('now') "
        "WHERE name IN (SELECT name FROM shopping_items WHERE ticked_at IS NOT NULL)"
    )
    return conn.execute("DELETE FROM shopping_items WHERE ticked_at IS NOT NULL").rowcount


def list_items(conn: sqlite3.Connection) -> tuple[list[Group], list[Item]]:
    """(groups of items still to get, in category order; items in the basket)."""
    rows = conn.execute(
        """
        SELECT i.*, u.username AS added_by_name
        FROM shopping_items i LEFT JOIN users u ON u.id = i.added_by
        ORDER BY i.ticked_at IS NOT NULL, i.ticked_at DESC, i.name COLLATE NOCASE
        """
    ).fetchall()
    items = [
        Item(
            id=r["id"],
            name=r["name"],
            note=r["note"],
            category=r["category"] if r["category"] in CATEGORIES else "other",
            ticked=r["ticked_at"] is not None,
            added_by_name=r["added_by_name"],
        )
        for r in rows
    ]
    groups = [
        Group(key, label, [i for i in items if not i.ticked and i.category == key])
        for key, label in CATEGORIES.items()
    ]
    return [g for g in groups if g.items], [i for i in items if i.ticked]


def suggestions(conn: sqlite3.Connection, limit: int = 300) -> list[str]:
    """Previously used names, most bought first, for the add box."""
    return [
        r["name"]
        for r in conn.execute(
            "SELECT name FROM shopping_memory ORDER BY times_bought DESC, last_used DESC LIMIT ?",
            (limit,),
        )
    ]


def count_to_get(conn: sqlite3.Connection) -> int:
    """Items on the list that are not in the basket yet."""
    return conn.execute("SELECT COUNT(*) FROM shopping_items WHERE ticked_at IS NULL").fetchone()[0]
