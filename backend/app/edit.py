"""Create, change and delete events from the screen (step 2.3).

The remote calendar is the source of truth (brief section 4): every change goes to Google or iCloud
first, then that calendar is re-synced, so the board never shows something the phone doesn't.

An event is named the way /api/events names it: source_id + uid (its cached remote_uid), plus
`occurrence` (that date's original start) when it is one date of a repeating series. `scope` says
whether a change is for that one date ("one") or the whole series ("all").
"""
import os
import sqlite3
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import icalendar

from app import google_cal, icloud_cal
from app.today import _parse

MAX_TITLE = 200


class EditError(ValueError):
    """The request can't be done as asked; the message is shown on the screen."""


def local_zone() -> str:
    """IANA name of the board's time zone (the Pi's /etc/localtime), e.g. America/New_York."""
    if os.environ.get("TZ"):
        return os.environ["TZ"]
    path = str(Path("/etc/localtime").resolve())
    return path.split("zoneinfo/", 1)[1] if "zoneinfo/" in path else "UTC"


def fields(f: dict) -> tuple[str, date | datetime, date | datetime, bool]:
    """(title, start, end, all_day) from the editor. Times arrive as local wall time ("2026-12-05T18:00");
    all-day events as dates, end exclusive (a one-day event ends the next day)."""
    title = " ".join(str(f.get("title", "")).split())
    if not 1 <= len(title) <= MAX_TITLE:
        raise EditError(f"title must be 1 to {MAX_TITLE} characters")
    all_day = bool(f.get("all_day"))
    try:
        start, end = _parse(str(f["start"])), _parse(str(f["end"]))
    except (KeyError, ValueError):
        raise EditError("start and end must be ISO dates or times")
    if all_day:
        start = start.date() if isinstance(start, datetime) else start
        end = end.date() if isinstance(end, datetime) else end
    else:
        if not isinstance(start, datetime) or not isinstance(end, datetime):
            raise EditError("a timed event needs start and end times")
        zone = ZoneInfo(local_zone())
        start, end = (t if t.tzinfo else t.replace(tzinfo=zone) for t in (start, end))
    if end <= start:
        raise EditError("end must be after start")
    return title, start, end, all_day


# --- Which calendar ------------------------------------------------------------------------------

def _source(conn: sqlite3.Connection, source_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM calendar_sources WHERE id = ?", (source_id,)).fetchone()
    if row is None or not row["writable"]:
        raise EditError("that calendar is read-only on the board")
    return row


def default_source(conn: sqlite3.Connection, member_id: int) -> sqlite3.Row:
    """Where new events for a member go: their is_default calendar, else their first writable one."""
    row = conn.execute(
        "SELECT * FROM calendar_sources WHERE member_id = ? AND writable = 1 ORDER BY is_default DESC, id LIMIT 1",
        (member_id,),
    ).fetchone()
    if row is None:
        raise EditError("that person has no calendar the board can write to")
    return row


def _event(conn: sqlite3.Connection, source_id: int, uid: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM events WHERE source_id = ? AND remote_uid = ?", (source_id, uid)).fetchone()
    if row is None:
        raise EditError("that event just changed on another device; try again")
    return row


def _resync(conn: sqlite3.Connection, source_id: int, remote) -> None:
    source = conn.execute("SELECT * FROM calendar_sources WHERE id = ?", (source_id,)).fetchone()
    (google_cal if source["provider"] == "google" else icloud_cal).sync_source(conn, remote, source)


def _remote(source: sqlite3.Row):
    """Signed-in Google session or iCloud client for this calendar."""
    if source["provider"] == "google":
        http = google_cal.session()
        if http is None:
            raise EditError("Google is not signed in on the board")
        return http
    dav = icloud_cal.client()
    if dav is None:
        raise EditError("iCloud is not set up on the board")
    dav.principal().calendar_home_set  # moves the client to this account's own server
    return dav


# --- Google --------------------------------------------------------------------------------------

def _g_url(source, event_id: str = "") -> str:
    url = f"{google_cal.API}/calendars/{quote(source['remote_id'], safe='')}/events"
    return f"{url}/{quote(event_id, safe='')}" if event_id else url


def _g_when(value, all_day: bool, zone: str) -> dict:
    return {"date": value.isoformat()} if all_day else {"dateTime": value.isoformat(), "timeZone": zone}


def _g_body(title, start, end, all_day, zone) -> dict:
    return {"summary": title, "start": _g_when(start, all_day, zone), "end": _g_when(end, all_day, zone)}


def _g_check(r) -> None:
    if r.status_code not in (200, 204, 410):  # 410: already deleted
        r.raise_for_status()


def _g_instance(http, source, master_id: str, occurrence: str) -> str:
    """Id of the one date of a series that originally started at `occurrence`."""
    occ = _parse(occurrence)
    lo = occ if isinstance(occ, datetime) else datetime.combine(occ, datetime.min.time(), ZoneInfo(local_zone()))
    r = http.get(f"{_g_url(source, master_id)}/instances",
                 params={"timeMin": lo.isoformat(), "timeMax": (lo + timedelta(days=1)).isoformat(), "maxResults": 10})
    r.raise_for_status()
    for item in r.json().get("items", []):
        original = _parse(google_cal._when(item.get("originalStartTime")))
        if original == occ:
            return item["id"]
    raise EditError("couldn't find that date of the series; it may have just changed")


# --- iCloud --------------------------------------------------------------------------------------

def _i_master(cal: icalendar.Calendar):
    return next(e for e in cal.walk("VEVENT") if "RECURRENCE-ID" not in e)


def _i_like(value, template):
    """`value` as the same kind of moment as `template` (a series' DTSTART): a date, a time in the
    series' zone, or a floating wall time."""
    if not isinstance(template, datetime):
        return value.date() if isinstance(value, datetime) else value
    if not isinstance(value, datetime):
        value = datetime.combine(value, datetime.min.time(), ZoneInfo(local_zone()))
    if template.tzinfo is None:
        return value.astimezone(ZoneInfo(local_zone())).replace(tzinfo=None) if value.tzinfo else value
    return value.astimezone(template.tzinfo) if value.tzinfo else value.replace(tzinfo=template.tzinfo)


def _i_set(ev, title, start, end) -> None:
    for name in ("SUMMARY", "DTSTART", "DTEND", "DURATION", "DTSTAMP"):
        ev.pop(name, None)
    ev.add("SUMMARY", title)
    ev.add("DTSTART", start)
    ev.add("DTEND", end)
    ev.add("DTSTAMP", datetime.now(timezone.utc))


def ical_new(title, start, end, uid: str | None = None) -> str:
    cal = icalendar.Calendar()
    cal.add("PRODID", "-//Family Board//EN")
    cal.add("VERSION", "2.0")
    ev = icalendar.Event()
    ev.add("UID", uid or f"{uuid.uuid4()}@familyboard")
    _i_set(ev, title, start, end)
    cal.add_component(ev)
    cal.add_missing_timezones()
    return cal.to_ical().decode()


def ical_update(cal: icalendar.Calendar, occurrence, scope: str, title, start, end) -> None:
    """Change one event, one date of a series (an override with RECURRENCE-ID), or the whole series
    (moved by however far this date was moved, keeping the series' own zone)."""
    master = _i_master(cal)
    if occurrence is None:
        _i_set(master, title, start, end)
    elif scope == "all":
        first = master.start
        shift = _i_like(start, first) - _i_like(_parse(occurrence), first)
        _i_set(master, title, first + shift, first + shift + (end - start))
    else:
        occ = _i_like(_parse(occurrence), master.start)
        override = next((e for e in cal.walk("VEVENT") if "RECURRENCE-ID" in e and e["RECURRENCE-ID"].dt == occ), None)
        if override is None:
            override = icalendar.Event()
            override.add("UID", str(master["UID"]))
            override.add("RECURRENCE-ID", occ)
            cal.add_component(override)
        _i_set(override, title, start, end)
    cal.add_missing_timezones()


def ical_delete(cal: icalendar.Calendar, occurrence, scope: str) -> bool:
    """Remove one date of a series (EXDATE, and any override for it). True = delete the whole object."""
    if occurrence is None or scope == "all":
        return True
    master = _i_master(cal)
    occ = _i_like(_parse(occurrence), master.start)
    for e in [e for e in cal.subcomponents if "RECURRENCE-ID" in e and e["RECURRENCE-ID"].dt == occ]:
        cal.subcomponents.remove(e)
    master.add("EXDATE", occ)
    return False


def _i_object(dav, source, uid: str):
    obj = dav.calendar(url=source["remote_id"]).event_by_url(uid.split("#")[0])
    obj.load()
    return obj


# --- Create / update / delete --------------------------------------------------------------------

def _create(conn, source, remote, title, start, end, all_day) -> str:
    """The new event's remote id."""
    if source["provider"] == "google":
        r = remote.post(_g_url(source), json=_g_body(title, start, end, all_day, local_zone()))
        _g_check(r)
        return r.json().get("id", "")
    uid = f"{uuid.uuid4()}@familyboard"
    remote.calendar(url=source["remote_id"]).add_event(ical=ical_new(title, start, end, uid))
    return uid


def create(conn: sqlite3.Connection, member_id: int, f: dict) -> tuple[int, str]:
    """(calendar source id, remote uid) of the new event, so it can be undone."""
    title, start, end, all_day = fields(f)
    source = default_source(conn, member_id)
    remote = _remote(source)
    uid = _create(conn, source, remote, title, start, end, all_day)
    _resync(conn, source["id"], remote)
    return source["id"], uid


def _target(conn, source_id: int, uid: str, occurrence: str | None):
    """(event row, series uid or None, this date's original start or None)."""
    row = _event(conn, source_id, uid)
    if row["series_uid"]:  # an already-changed single date: it knows its own original start
        return row, row["series_uid"], row["original_start"]
    if row["rrule"]:
        if not occurrence:
            raise EditError("which date of the repeating event?")
        return row, uid, occurrence
    return row, None, None


def update(conn: sqlite3.Connection, source_id: int, uid: str, occurrence: str | None, scope: str,
           member_id: int, f: dict) -> None:
    title, start, end, all_day = fields(f)
    source = _source(conn, source_id)
    row, series, occ = _target(conn, source_id, uid, occurrence)
    if series and all_day != bool(row["all_day"]):
        raise EditError("can't switch all-day on a repeating event")
    if member_id != source["member_id"]:  # moving to someone else: new event there, old one removed
        if series:
            raise EditError("a repeating event can't be moved to someone else")
        new = default_source(conn, member_id)
        new_remote = _remote(new)
        _create(conn, new, new_remote, title, start, end, all_day)
        _resync(conn, new["id"], new_remote)
        delete(conn, source_id, uid, None, "all")
        return

    remote = _remote(source)
    if source["provider"] == "google":
        zone = row["timezone"] or local_zone()
        if not series:
            _g_check(remote.patch(_g_url(source, uid), json=_g_body(title, start, end, all_day, zone)))
        elif scope == "all":
            master = _event(conn, source_id, series)
            first = _parse(master["start"])
            shift = _i_like(start, first) - _i_like(_parse(occ), first)
            body = _g_body(title, first + shift, first + shift + (end - start), all_day, zone)
            _g_check(remote.patch(_g_url(source, series), json=body))
        else:
            instance = uid if row["series_uid"] else _g_instance(remote, source, series, occ)
            _g_check(remote.patch(_g_url(source, instance), json=_g_body(title, start, end, all_day, zone)))
    else:
        obj = _i_object(remote, source, uid)
        with obj.edit_icalendar_instance() as cal:
            ical_update(cal, occ, scope if series else "all", title, start, end)
        obj.save()
    _resync(conn, source_id, remote)


def delete(conn: sqlite3.Connection, source_id: int, uid: str, occurrence: str | None, scope: str) -> None:
    source = _source(conn, source_id)
    row, series, occ = _target(conn, source_id, uid, occurrence)
    remote = _remote(source)
    if source["provider"] == "google":
        if not series:
            _g_check(remote.delete(_g_url(source, uid)))
        elif scope == "all":
            _g_check(remote.delete(_g_url(source, series)))
        else:  # Google cancels one date of a series by marking that instance cancelled
            instance = uid if row["series_uid"] else _g_instance(remote, source, series, occ)
            _g_check(remote.patch(_g_url(source, instance), json={"status": "cancelled"}))
    else:
        obj = _i_object(remote, source, uid)
        with obj.edit_icalendar_instance() as cal:
            whole = ical_delete(cal, occ, scope if series else "all")
        obj.delete() if whole else obj.save()
    _resync(conn, source_id, remote)
