"""The countdown on Screen 2 (step 6.4): one at a time, set on the screen or by Signal."""
import sqlite3
from datetime import datetime

from app.lists import clean


def current(conn: sqlite3.Connection) -> dict | None:
    row = conn.execute("SELECT title, target FROM countdowns ORDER BY id DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def put(conn: sqlite3.Connection, title: str, target: str) -> tuple[dict, dict | None]:
    """Replace the countdown. target: local "YYYY-MM-DDTHH:MM" (or a date = midnight). Returns (new, old).
    ValueError on an empty/too-long title or a bad time."""
    title = clean(title)
    target = datetime.fromisoformat(target).replace(second=0, microsecond=0, tzinfo=None).isoformat(timespec="minutes")
    old = current(conn)
    with conn:
        conn.execute("DELETE FROM countdowns")
        conn.execute("INSERT INTO countdowns (title, target) VALUES (?, ?)", (title, target))
    return {"title": title, "target": target}, old


def clear(conn: sqlite3.Connection) -> None:
    with conn:
        conn.execute("DELETE FROM countdowns")


def left(target: str, now: datetime) -> str:
    """What's left, as the card says it (frontend layout.js timeLeft): "19 days" (calendar days, from a day out),
    "5 hours, 12 minutes" (under a day, minutes rounded up), or "" once it has arrived."""
    t = datetime.fromisoformat(target)
    seconds = (t - now).total_seconds()
    if seconds <= 0:
        return ""
    if seconds >= 86400:
        days = (t.date() - now.date()).days
        return f"{days} day{'s' if days != 1 else ''}"
    m = -(-int(seconds) // 60)
    h, m = divmod(m, 60)
    return f"{h} hour{'s' if h != 1 else ''}, {m} minute{'s' if m != 1 else ''}"
