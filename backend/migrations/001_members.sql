-- Brief section 4: members. One row per person (plus Family for shared events).
-- Color drives every view. signal_number is filled in at step 4.2.
CREATE TABLE members (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL UNIQUE,
    color         TEXT NOT NULL,
    signal_number TEXT
);

INSERT INTO members (name, color) VALUES
    ('Ryan',   '#34C759'),  -- green
    ('Julie',   '#1E3A8A'),  -- navy
    ('Family', '#E6A800');  -- gold
