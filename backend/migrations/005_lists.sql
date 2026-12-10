-- Brief section 4: lists and their items. Lists live only on the Pi.
CREATE TABLE lists (
    id     INTEGER PRIMARY KEY,
    name   TEXT NOT NULL UNIQUE,
    kind   TEXT NOT NULL CHECK (kind IN ('shopping', 'todo', 'family')),
    shared INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE list_items (
    id         INTEGER PRIMARY KEY,
    list_id    INTEGER NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
    text       TEXT NOT NULL,
    done       INTEGER NOT NULL DEFAULT 0,
    added_by   TEXT NOT NULL,           -- 'screen', or a member name once Signal adds items
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

INSERT INTO lists (name, kind) VALUES
    ('Shopping', 'shopping'),
    ('To-dos',   'todo'),
    ('Family',   'family');
