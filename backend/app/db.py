"""SQLite connection + migrations.

Migrations are numbered files in backend/migrations (001_x.sql, 002_y.sql, ...).
SQLite's built-in `user_version` records the last one applied, so each runs exactly once.
"""
import os
import sqlite3
import threading
from pathlib import Path

_migrating = threading.Lock()
MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"


def connect(path: str | None = None) -> sqlite3.Connection:
    path = path or os.environ.get("DATABASE_PATH", "data/familyboard.db")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    with _migrating:  # two threads opening a new database at once would both create the tables
        migrate(conn)
    return conn


_local = threading.local()


def here() -> sqlite3.Connection:
    """This thread's own connection. Web requests run on several threads at once (all the cards
    reload together when the screen wakes), and one sqlite connection used by two threads at the
    same time mixes up their results."""
    path = os.environ.get("DATABASE_PATH", "data/familyboard.db")
    conns = _local.__dict__.setdefault("conns", {})
    if path not in conns:
        conns[path] = connect(path)
    return conns[path]


def migrate(conn: sqlite3.Connection) -> None:
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    for file in sorted(MIGRATIONS.glob("*.sql")):
        number = int(file.name.split("_")[0])
        if number > current:
            # One transaction per migration: it applies fully or not at all.
            conn.executescript(f"BEGIN;\n{file.read_text()}\nPRAGMA user_version = {number};\nCOMMIT;")


KEEP_FROM = "2026-07-01"  # the board never shows anything older; repeating events are always kept


COLUMNS = ("source_id", "remote_uid", "title", "start", "end", "all_day", "rrule", "location", "updated_at",
           "timezone", "series_uid", "original_start", "cancelled")


def upsert_event(conn: sqlite3.Connection, ev: dict) -> None:
    """Insert or update one cached event; keys as in COLUMNS (missing ones are NULL / 0)."""
    if not ev.get("rrule") and ev["end"] < KEEP_FROM:  # one-off event that ended before KEEP_FROM
        conn.execute("DELETE FROM events WHERE source_id = ? AND remote_uid = ?", (ev["source_id"], ev["remote_uid"]))
        return
    names = ", ".join(f'"{c}"' for c in COLUMNS)
    updates = ", ".join(f'"{c}" = excluded."{c}"' for c in COLUMNS[2:])
    conn.execute(
        f"""INSERT INTO events ({names}) VALUES ({", ".join("?" * len(COLUMNS))})
            ON CONFLICT (source_id, remote_uid) DO UPDATE SET {updates}""",
        tuple(ev.get(c, 0 if c == "cancelled" else None) for c in COLUMNS),
    )
