-- Two new kinds of entry: a temperature (°C, one decimal) and vomiting
-- (small, medium or large). SQLite can't change a CHECK, so the table is
-- rebuilt; 'wake' is no longer stored (since 0006) and is dropped from it.
CREATE TABLE baby_events_new (
    id         INTEGER PRIMARY KEY,
    baby_id    INTEGER NOT NULL REFERENCES babies(id) ON DELETE CASCADE,
    day        TEXT    NOT NULL,              -- ISO date
    minute     INTEGER NOT NULL CHECK (minute BETWEEN 0 AND 1425 AND minute % 15 = 0),
    kind       TEXT    NOT NULL
               CHECK (kind IN ('milk', 'food', 'sleep', 'diaper', 'temp', 'vomit')),
    milk       TEXT    CHECK (milk IN ('formula', 'breast')),
    ml         INTEGER CHECK (ml > 0),
    food       TEXT,
    grams      INTEGER CHECK (grams > 0),
    diaper     TEXT    CHECK (diaper IN ('wet', 'dirty', 'both')),
    logged_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT    NOT NULL DEFAULT (datetime('now')),
    slept      INTEGER CHECK (slept > 0),
    temp       REAL    CHECK (temp BETWEEN 30 AND 45),
    vomit      TEXT    CHECK (vomit IN ('s', 'm', 'l'))
);

INSERT INTO baby_events_new
    (id, baby_id, day, minute, kind, milk, ml, food, grams, diaper, logged_by, created_at, slept)
SELECT id, baby_id, day, minute, kind, milk, ml, food, grams, diaper, logged_by, created_at, slept
FROM baby_events WHERE kind != 'wake';

DROP TABLE baby_events;
ALTER TABLE baby_events_new RENAME TO baby_events;
CREATE INDEX baby_events_by_day ON baby_events(baby_id, day, minute);
