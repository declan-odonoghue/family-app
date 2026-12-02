-- A sleep becomes one entry: it starts at (day, minute) and lasts `slept`
-- minutes (NULL while the baby is still asleep). Existing "fell asleep" entries
-- take their length from the "woke up" right after them, and those wake-ups go.
-- A "woke up" without a sleep just before it has no sleep to belong to and is
-- removed too. ('wake' stays allowed by the old CHECK but is no longer stored.)
ALTER TABLE baby_events ADD COLUMN slept INTEGER CHECK (slept > 0);

CREATE TEMP TABLE sleep_marks AS
SELECT id, kind,
       LEAD(kind) OVER w AS next_kind,
       LEAD(id) OVER w AS next_id,
       CAST(round((julianday(LEAD(day) OVER w) - julianday(day)) * 1440) AS INTEGER)
           + (LEAD(minute) OVER w) - minute AS gap
FROM baby_events
WHERE kind IN ('sleep', 'wake')
WINDOW w AS (PARTITION BY baby_id ORDER BY day, minute, id);

UPDATE baby_events
SET slept = (SELECT gap FROM sleep_marks m WHERE m.id = baby_events.id)
WHERE id IN (SELECT id FROM sleep_marks WHERE kind = 'sleep' AND next_kind = 'wake' AND gap > 0);

DELETE FROM baby_events WHERE kind = 'wake';

DROP TABLE sleep_marks;
