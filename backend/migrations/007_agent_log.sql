-- Brief section 4: agent_log. Every accepted Signal message; parsed_action and result are filled from step 4.3.
CREATE TABLE agent_log (
    id            INTEGER PRIMARY KEY,
    from_member   INTEGER REFERENCES members(id),
    message       TEXT NOT NULL,
    parsed_action TEXT,  -- JSON from Claude (step 4.3)
    result        TEXT,  -- what the board did / replied
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))  -- UTC
);
