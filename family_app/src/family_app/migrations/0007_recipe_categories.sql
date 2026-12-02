-- Recipe categories: a diet (one of four, or not set), a free-text cuisine, a
-- "quick" flag, a favourite star, and the meals a dish suits (any number).
ALTER TABLE recipes ADD COLUMN diet TEXT CHECK (diet IN ('vegan', 'vegetarian', 'fish', 'meat'));
ALTER TABLE recipes ADD COLUMN cuisine TEXT NOT NULL DEFAULT '';
ALTER TABLE recipes ADD COLUMN quick INTEGER NOT NULL DEFAULT 0 CHECK (quick IN (0, 1));
ALTER TABLE recipes ADD COLUMN favourite INTEGER NOT NULL DEFAULT 0 CHECK (favourite IN (0, 1));

CREATE TABLE recipe_meals (
    recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    meal      TEXT    NOT NULL CHECK (meal IN ('breakfast', 'lunch', 'dinner', 'snack', 'dessert')),
    PRIMARY KEY (recipe_id, meal)
) WITHOUT ROWID;
