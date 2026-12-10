-- Step 6.4 (approved by Ryan): the countdown on Screen 2. The board shows the newest row; setting a new one
-- replaces the old (Signal's undo keeps the old one in agent_log).
CREATE TABLE countdowns (
    id         INTEGER PRIMARY KEY,
    title      TEXT NOT NULL,
    target     TEXT NOT NULL,           -- local wall time, "2026-12-25T00:00"
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
