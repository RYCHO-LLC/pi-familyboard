-- Step 2.3: where new events go for each member (one default calendar per member).
-- Remote ids differ per account, so the Pi's rows are marked by hand; see app/google_setup.py.
ALTER TABLE calendar_sources ADD COLUMN is_default INTEGER NOT NULL DEFAULT 0;
