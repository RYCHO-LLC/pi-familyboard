-- The board only keeps events from July 2026 on (repeating series are always kept). Clears what was cached before.
DELETE FROM events WHERE rrule IS NULL AND "end" < '2026-07-01';
