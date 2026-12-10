"""iCloud calendars over CalDAV: calendar list and incremental event sync into SQLite (writes: app/edit.py).

Same idea as google_cal: a sync token asks iCloud "what changed since last time"; if iCloud no
longer knows the token, wipe that calendar and download it again. Sign-in is an app-specific
password from account.apple.com (ICLOUD_USERNAME / ICLOUD_APP_PASSWORD in .env).
"""
import os
import sqlite3
from datetime import datetime

import caldav
import icalendar
import niquests
from caldav.lib.error import DAVError

from app import db

SERVER = "https://caldav.icloud.com"
RECURRENCE = ("RRULE", "RDATE", "EXDATE")


def client() -> caldav.DAVClient | None:
    user, password = os.environ.get("ICLOUD_USERNAME"), os.environ.get("ICLOUD_APP_PASSWORD")
    if not user or not password:
        return None
    dav = caldav.DAVClient(url=SERVER, username=user, password=password, timeout=30)  # never hang forever
    dav.session = niquests.Session(disable_http3=True)  # HTTP/3 to iCloud stalled on the Pi; plain HTTPS works
    return dav


def list_calendars(dav) -> list[tuple[str, str]]:
    """(url, name) of every calendar on the account."""
    return [(str(c.url), c.get_display_name() or "(unnamed)") for c in dav.principal().calendars()]


def _as_list(value) -> list:
    return value if isinstance(value, list) else [] if value is None else [value]


def _iso(value) -> str:
    return value.isoformat()


def _zone(value) -> str | None:
    """IANA name of a datetime's zone (icalendar gives zoneinfo zones), None for dates and floating times."""
    return getattr(getattr(value, "tzinfo", None), "key", None)


def _declined(ev) -> bool:
    me = f"mailto:{os.environ.get('ICLOUD_USERNAME', '')}".lower()
    return any(str(a).lower() == me and a.params.get("PARTSTAT") == "DECLINED" for a in _as_list(ev.get("ATTENDEE")))


def _rows(source_id: int, url: str, data: str) -> list[dict]:
    """Rows for one iCalendar object: the event or series (remote_uid = url) plus any single
    occurrences it overrides (RECURRENCE-ID), linked back to it. Tasks give no rows."""
    rows = []
    for ev in icalendar.Calendar.from_ical(data).walk("VEVENT"):
        original = ev.get("RECURRENCE-ID")
        if original is None and _declined(ev):
            return []  # declined the whole invitation
        rules = [str(ev.content_line(name, v)) for name in RECURRENCE for v in _as_list(ev.get(name))]
        modified = ev.get("LAST-MODIFIED")
        rows.append({
            "source_id": source_id,
            "remote_uid": url if original is None else f"{url}#{_iso(original.dt)}",
            "title": str(ev.get("SUMMARY", "(no title)")),
            "start": _iso(ev.start),
            "end": _iso(ev.end),
            "all_day": int(not isinstance(ev.start, datetime)),  # all-day events start on a plain date
            "rrule": ("\n".join(rules) or None) if original is None else None,
            "location": str(ev["LOCATION"]) if "LOCATION" in ev else None,
            "updated_at": modified.dt.isoformat() if modified else None,
            "timezone": _zone(ev.start),
            "series_uid": None if original is None else url,
            "original_start": None if original is None else _iso(original.dt),
            "cancelled": int(original is not None and _declined(ev)),
        })
    return rows


def _fetch(cal, token: str | None):
    """(objects, new token, full): changes since token, or every event from KEEP_FROM on."""
    # "fake-" tokens mean caldav had to emulate sync; they can't report deletions, so start over.
    if token and not token.startswith("fake-"):
        try:
            changes = cal.get_objects_by_sync_token(token, load_objects=True, disable_fallback=True)
            return changes, changes.sync_token, False
        except DAVError:
            pass  # iCloud forgot the token: download again
    token = cal.get_objects_by_sync_token().sync_token  # a list of etags only; nothing downloaded
    # One request for every event from KEEP_FROM on (repeating series that started earlier are included).
    return cal.search(event=True, start=datetime.fromisoformat(db.KEEP_FROM)), token, True


def sync_source(conn: sqlite3.Connection, dav, source: sqlite3.Row) -> None:
    """Download first, then apply in one transaction, so a failure leaves the old cache intact."""
    objects, token, full = _fetch(dav.calendar(url=source["remote_id"]), source["sync_token"])
    with conn:
        if full:
            conn.execute("DELETE FROM events WHERE source_id = ?", (source["id"],))
        for obj in objects:
            url = str(obj.url)
            # Replace everything this object held (series and its single occurrences); no data = deleted.
            conn.execute("DELETE FROM events WHERE source_id = ? AND (remote_uid = ? OR series_uid = ?)",
                         (source["id"], url, url))
            for row in _rows(source["id"], url, obj.data) if obj.data else []:
                db.upsert_event(conn, row)
        conn.execute("UPDATE calendar_sources SET sync_token = ? WHERE id = ?", (token, source["id"]))


def sync_all(conn: sqlite3.Connection, dav=None) -> int:
    """Sync every iCloud calendar mapped to a member. Returns how many were synced."""
    sources = conn.execute("SELECT * FROM calendar_sources WHERE provider = 'icloud'").fetchall()
    if not sources:
        return 0
    dav = dav or client()
    if dav is None:
        return 0
    dav.principal().calendar_home_set  # moves the client to this account's own server (pNN-caldav.icloud.com)
    for source in sources:
        sync_source(conn, dav, source)
    return len(sources)
