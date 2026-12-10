"""Google Calendar: sign-in token, calendar list, and incremental event sync into SQLite.

Sync follows Google's sync-token protocol: the first sync downloads everything, later syncs
only what changed; a 410 Gone means the token expired, so wipe that calendar and start over.
"""
import os
import sqlite3
from urllib.parse import quote
from pathlib import Path

from google.auth.transport.requests import AuthorizedSession, Request
from google.oauth2.credentials import Credentials

from app import db

SCOPES = [
    "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
    "https://www.googleapis.com/auth/calendar.events",
]
API = "https://www.googleapis.com/calendar/v3"


def token_path() -> Path:
    return Path(os.environ.get("GOOGLE_TOKEN_FILE", "data/google_token.json"))


def session() -> AuthorizedSession | None:
    """Authorized HTTP session from the saved token, refreshing (and re-saving) it if needed."""
    path = token_path()
    if not path.exists():
        return None
    creds = Credentials.from_authorized_user_file(str(path), SCOPES)
    if not creds.valid and creds.refresh_token:
        creds.refresh(Request())
        path.write_text(creds.to_json())
    return AuthorizedSession(creds)


def list_calendars(http) -> list[dict]:
    r = http.get(f"{API}/users/me/calendarList")
    r.raise_for_status()
    return r.json().get("items", [])


def _when(t: dict | None) -> str | None:
    return (t or {}).get("date") or (t or {}).get("dateTime")


def _row(source_id: int, ev: dict, cancelled: bool = False) -> dict:
    """One cached row. A single occurrence of a series (moved, edited or cancelled) carries
    recurringEventId + originalStartTime; a cancelled one may have no start/end of its own."""
    original = _when(ev.get("originalStartTime"))
    start, end = ev.get("start", {}), ev.get("end", {})
    return {
        "source_id": source_id,
        "remote_uid": ev["id"],
        "title": ev.get("summary", "(no title)"),
        "start": _when(start) or original,
        "end": _when(end) or original,
        "all_day": int("date" in start or "date" in ev.get("originalStartTime", {})),
        "rrule": "\n".join(ev["recurrence"]) if ev.get("recurrence") else None,
        "location": ev.get("location"),
        "updated_at": ev.get("updated"),
        "timezone": start.get("timeZone") if "dateTime" in start else None,
        "series_uid": ev.get("recurringEventId"),
        "original_start": original,
        "cancelled": int(cancelled),
    }


class _Gone(Exception):
    pass


def _pull(conn: sqlite3.Connection, http, source_id: int, calendar_id: str, sync_token: str | None) -> str:
    """Apply every page of changes; return the new sync token."""
    params = {"maxResults": 2500, "showDeleted": "true"}
    if sync_token:
        params["syncToken"] = sync_token
    url = f"{API}/calendars/{quote(calendar_id, safe='')}/events"  # ids contain @ and #
    while True:
        r = http.get(url, params=params)
        if r.status_code == 410:
            raise _Gone()
        r.raise_for_status()
        page = r.json()
        for ev in page.get("items", []):
            declined = any(a.get("self") and a.get("responseStatus") == "declined" for a in ev.get("attendees", []))
            gone = ev.get("status") == "cancelled" or declined
            if gone and ev.get("recurringEventId"):
                db.upsert_event(conn, _row(source_id, ev, cancelled=True))  # hides that one occurrence
            elif gone:  # a whole event or series: drop it and any single occurrences of it
                conn.execute("DELETE FROM events WHERE source_id = ? AND (remote_uid = ? OR series_uid = ?)",
                             (source_id, ev["id"], ev["id"]))
            else:
                db.upsert_event(conn, _row(source_id, ev))
        if "nextPageToken" in page:
            params["pageToken"] = page["nextPageToken"]
        else:
            return page["nextSyncToken"]


def sync_source(conn: sqlite3.Connection, http, source: sqlite3.Row) -> None:
    """Sync one calendar in a single transaction, so a failure leaves the old cache intact."""
    try:
        with conn:
            token = _pull(conn, http, source["id"], source["remote_id"], source["sync_token"])
            conn.execute("UPDATE calendar_sources SET sync_token = ? WHERE id = ?", (token, source["id"]))
    except _Gone:
        with conn:
            conn.execute("DELETE FROM events WHERE source_id = ?", (source["id"],))
            token = _pull(conn, http, source["id"], source["remote_id"], None)
            conn.execute("UPDATE calendar_sources SET sync_token = ? WHERE id = ?", (token, source["id"]))


def sync_all(conn: sqlite3.Connection, http=None) -> int:
    """Sync every Google calendar mapped to a member. Returns how many were synced."""
    sources = conn.execute("SELECT * FROM calendar_sources WHERE provider = 'google'").fetchall()
    if not sources:
        return 0
    http = http or session()
    if http is None:
        return 0
    for source in sources:
        sync_source(conn, http, source)
    return len(sources)
