-- Tasks are definitions; occurrences are each time a task comes due.
CREATE TABLE tasks (
    id          INTEGER PRIMARY KEY,
    title       TEXT    NOT NULL,
    notes       TEXT    NOT NULL DEFAULT '',
    area        TEXT    NOT NULL DEFAULT '',
    owner_id    INTEGER REFERENCES users(id) ON DELETE SET NULL,  -- NULL = either of us
    kind        TEXT    NOT NULL CHECK (kind IN ('months', 'dates', 'interval', 'once')),
    months      TEXT    NOT NULL DEFAULT '',  -- kind=months: "3,5,9"
    dates       TEXT    NOT NULL DEFAULT '',  -- kind=dates: "10-15,04-01" (MM-DD)
    every       INTEGER NOT NULL DEFAULT 1 CHECK (every >= 1),
    unit        TEXT    NOT NULL DEFAULT 'month' CHECK (unit IN ('day', 'week', 'month')),
    fixed       INTEGER NOT NULL DEFAULT 0,   -- kind=interval: 1 = calendar rhythm, 0 = from last done
    start_date  TEXT,                         -- kind=interval: first due; kind=once: due date (optional)
    archived_at TEXT,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE occurrences (
    id           INTEGER PRIMARY KEY,
    task_id      INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    due_start    TEXT,  -- NULL only for a one-off task without a due date
    due_end      TEXT,
    status       TEXT    NOT NULL DEFAULT 'todo'
                 CHECK (status IN ('todo', 'in_progress', 'done', 'skipped', 'missed')),
    owner_id     INTEGER REFERENCES users(id) ON DELETE SET NULL,  -- NULL = either of us
    completed_on TEXT,
    completed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at   TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX occurrences_by_task ON occurrences(task_id, id);
CREATE INDEX occurrences_by_status ON occurrences(status);
