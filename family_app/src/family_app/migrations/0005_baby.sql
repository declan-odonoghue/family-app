-- Baby log: babies with their date of birth, one row per logged moment of the
-- day (milk, food, falling asleep, waking up, diaper change), and whether the
-- baby was at daycare on a given day. Times are minutes after midnight on a
-- 15-minute grid.
CREATE TABLE babies (
    id         INTEGER PRIMARY KEY,
    name       TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    birth_date TEXT    NOT NULL,              -- ISO date
    created_at TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE baby_events (
    id         INTEGER PRIMARY KEY,
    baby_id    INTEGER NOT NULL REFERENCES babies(id) ON DELETE CASCADE,
    day        TEXT    NOT NULL,              -- ISO date
    minute     INTEGER NOT NULL CHECK (minute BETWEEN 0 AND 1425 AND minute % 15 = 0),
    kind       TEXT    NOT NULL CHECK (kind IN ('milk', 'food', 'sleep', 'wake', 'diaper')),
    milk       TEXT    CHECK (milk IN ('formula', 'breast')),
    ml         INTEGER CHECK (ml > 0),
    food       TEXT,
    grams      INTEGER CHECK (grams > 0),
    diaper     TEXT    CHECK (diaper IN ('wet', 'dirty', 'both')),
    logged_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX baby_events_by_day ON baby_events(baby_id, day, minute);

CREATE TABLE baby_days (
    baby_id INTEGER NOT NULL REFERENCES babies(id) ON DELETE CASCADE,
    day     TEXT    NOT NULL,                 -- ISO date
    daycare INTEGER NOT NULL DEFAULT 0 CHECK (daycare IN (0, 1)),
    PRIMARY KEY (baby_id, day)
) WITHOUT ROWID;
