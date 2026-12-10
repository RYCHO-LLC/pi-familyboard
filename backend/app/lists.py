"""Lists (shopping, to-dos, family): read, add, check off, clear. Used by the screen now, Signal later."""
import sqlite3

MAX_TEXT = 80


def _list_id(conn: sqlite3.Connection, kind: str) -> int | None:
    row = conn.execute("SELECT id FROM lists WHERE kind = ?", (kind,)).fetchone()
    return row["id"] if row else None


def items(conn: sqlite3.Connection, kind: str) -> list[dict] | None:
    """Open items first (oldest first), then done ones. None if there is no such list."""
    list_id = _list_id(conn, kind)
    if list_id is None:
        return None
    rows = conn.execute(
        "SELECT id, text, done, added_by, created_at FROM list_items WHERE list_id = ? ORDER BY done, id",
        (list_id,),
    )
    return [{**dict(r), "done": bool(r["done"])} for r in rows]


def clean(text: str) -> str:
    """Trimmed, single-spaced, first letter capital ("apples" -> "Apples"); ValueError if empty or too long."""
    text = " ".join(text.split())
    if not text or len(text) > MAX_TEXT:
        raise ValueError(f"item must be 1 to {MAX_TEXT} characters")
    return text[0].upper() + text[1:]


def add(conn: sqlite3.Connection, kind: str, text: str, added_by: str) -> dict | None:
    list_id = _list_id(conn, kind)
    if list_id is None:
        return None
    with conn:
        cur = conn.execute("INSERT INTO list_items (list_id, text, added_by) VALUES (?, ?, ?)",
                           (list_id, clean(text), added_by))
    row = conn.execute("SELECT id, text, done, added_by, created_at FROM list_items WHERE id = ?",
                       (cur.lastrowid,)).fetchone()
    return {**dict(row), "done": bool(row["done"])}


def set_done(conn: sqlite3.Connection, item_id: int, done: bool) -> bool:
    with conn:
        return conn.execute("UPDATE list_items SET done = ? WHERE id = ?", (int(done), item_id)).rowcount == 1


def delete(conn: sqlite3.Connection, item_id: int) -> bool:
    with conn:
        return conn.execute("DELETE FROM list_items WHERE id = ?", (item_id,)).rowcount == 1


def clear_done(conn: sqlite3.Connection, kind: str) -> int | None:
    """Delete checked items; how many went. None if there is no such list."""
    list_id = _list_id(conn, kind)
    if list_id is None:
        return None
    with conn:
        return conn.execute("DELETE FROM list_items WHERE list_id = ? AND done = 1", (list_id,)).rowcount


def find(conn: sqlite3.Connection, kind: str, text: str, done: bool | None = None) -> dict | None:
    """The item that best matches `text` (exact, else one containing it, else one it contains), any case."""
    want = " ".join(text.casefold().split())
    rows = [i for i in items(conn, kind) or [] if done is None or i["done"] == done]
    for test in (lambda t: t == want, lambda t: want in t, lambda t: t in want):
        for i in rows:
            if test(i["text"].casefold()):
                return i
    return None


def clear(conn: sqlite3.Connection, kind: str) -> list[dict]:
    """Delete every item; the deleted rows, so they can be restored."""
    gone = items(conn, kind) or []
    with conn:
        conn.execute("DELETE FROM list_items WHERE list_id = ?", (_list_id(conn, kind),))
    return gone


def restore(conn: sqlite3.Connection, kind: str, rows: list[dict]) -> None:
    """Put deleted items back as they were (text, checked, who added, when)."""
    list_id = _list_id(conn, kind)
    with conn:
        conn.executemany(
            "INSERT INTO list_items (list_id, text, done, added_by, created_at) VALUES (?, ?, ?, ?, ?)",
            [(list_id, r["text"], int(r["done"]), r["added_by"], r["created_at"]) for r in rows],
        )
