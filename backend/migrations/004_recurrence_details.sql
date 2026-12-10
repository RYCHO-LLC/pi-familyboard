-- Step 2.2: repeat series in their own time zone, and apply moved / cancelled single occurrences.
ALTER TABLE events ADD COLUMN timezone TEXT;        -- IANA zone of the start, e.g. America/New_York
ALTER TABLE events ADD COLUMN series_uid TEXT;      -- a single occurrence's series (its remote_uid)
ALTER TABLE events ADD COLUMN original_start TEXT;  -- which occurrence of that series it replaces
ALTER TABLE events ADD COLUMN cancelled INTEGER NOT NULL DEFAULT 0;
-- Rows cached so far have no zone: forget sync tokens so the next sync downloads everything again.
UPDATE calendar_sources SET sync_token = NULL;
