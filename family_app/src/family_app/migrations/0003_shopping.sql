-- The shared shopping list. Categories are fixed keys defined in shopping.py.
CREATE TABLE shopping_items (
    id         INTEGER PRIMARY KEY,
    name       TEXT    NOT NULL COLLATE NOCASE,
    note       TEXT    NOT NULL DEFAULT '',   -- quantity or remark, e.g. "2 kg"
    category   TEXT    NOT NULL DEFAULT 'other',
    ticked_at  TEXT,                          -- set = in the basket
    added_by   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE UNIQUE INDEX shopping_items_unique_name ON shopping_items(name);

-- Everything ever added: remembers each item's category and powers suggestions.
CREATE TABLE shopping_memory (
    name         TEXT    PRIMARY KEY COLLATE NOCASE,
    category     TEXT    NOT NULL DEFAULT 'other',
    times_bought INTEGER NOT NULL DEFAULT 0,
    last_used    TEXT    NOT NULL DEFAULT (datetime('now'))
);
