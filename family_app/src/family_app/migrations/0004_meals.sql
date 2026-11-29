-- Recipe catalog (name only for now; ingredients and steps come later as new
-- columns/tables) and the dinner plan: at most one recipe per day.
CREATE TABLE recipes (
    id         INTEGER PRIMARY KEY,
    name       TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE meal_plan (
    day        TEXT    PRIMARY KEY,           -- ISO date of the dinner
    recipe_id  INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    planned_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    updated_at TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX meal_plan_by_recipe ON meal_plan(recipe_id, day);
