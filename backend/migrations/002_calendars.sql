-- Brief section 4: calendar_sources and events.
-- One member can own several calendars (e.g. Julie's two Google calendars).
CREATE TABLE calendar_sources (
    id         INTEGER PRIMARY KEY,
    member_id  INTEGER NOT NULL REFERENCES members(id),
    provider   TEXT NOT NULL CHECK (provider IN ('google', 'icloud')),
    remote_id  TEXT NOT NULL,
    sync_token TEXT,
    writable   INTEGER NOT NULL DEFAULT 0,
    UNIQUE (provider, remote_id)
);

-- Cached copy of remote events; the remote calendar stays the source of truth.
-- Recurring events keep their rule in rrule and are expanded at query time (step 2.2).
CREATE TABLE events (
    id         INTEGER PRIMARY KEY,
    source_id  INTEGER NOT NULL REFERENCES calendar_sources(id) ON DELETE CASCADE,
    remote_uid TEXT NOT NULL,
    title      TEXT NOT NULL,
    start      TEXT NOT NULL,  -- ISO-8601 date-time, or YYYY-MM-DD when all_day
    "end"      TEXT NOT NULL,
    all_day    INTEGER NOT NULL DEFAULT 0,
    rrule      TEXT,
    location   TEXT,
    updated_at TEXT,
    UNIQUE (source_id, remote_uid)
);

CREATE INDEX events_start ON events(start);
