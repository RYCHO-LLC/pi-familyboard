"""Which cached events happen on a given day, per member. Repeating events are expanded here.

Times are compared in the Pi's own time zone, so "today" means today on the wall.
"""
import logging
import sqlite3
from datetime import date, datetime, time, timedelta

from dateutil import tz
from dateutil.rrule import rrulestr
from zoneinfo import ZoneInfo

log = logging.getLogger("uvicorn.error")


def _parse(value: str) -> date | datetime:
    return date.fromisoformat(value) if len(value) == 10 else datetime.fromisoformat(value)


def _key(value, zone):
    """Compare occurrences by moment: a date for all-day, else epoch seconds (floating = wall time)."""
    if not isinstance(value, datetime):
        return value.isoformat()
    return (value if value.tzinfo else value.replace(tzinfo=zone)).timestamp()


def _occurrences(row, first: date, last: date, zone, skip=frozenset()) -> list[tuple]:
    """(start, end) of each time this event touches days first..last-1, minus occurrences in `skip`
    (keys of moved/cancelled ones). Dates for all-day events, aware datetimes in `zone` otherwise.
    A series repeats on wall-clock time in its own zone, so 6 PM stays 6 PM across daylight saving."""
    start, end = _parse(row["start"]), _parse(row["end"])
    if row["all_day"]:
        lo, hi = datetime.combine(first, time()), datetime.combine(last, time())
        start, end = datetime.combine(start, time()), datetime.combine(end, time())
    else:
        own = ZoneInfo(row["timezone"]) if row["timezone"] else zone
        start = start.astimezone(own) if start.tzinfo else start.replace(tzinfo=zone)  # floating = wall time
        end = end.astimezone(own) if end.tzinfo else end.replace(tzinfo=zone)
        lo = datetime.combine(first, time(), zone)
        hi = datetime.combine(last, time(), zone)
    length = max(end - start, timedelta(0))

    if row["rrule"]:
        rules = rrulestr(row["rrule"], dtstart=start, forceset=True)
        starts = rules.between(lo - length - timedelta(seconds=1), hi, inc=False)
        starts = [s for s in starts if _key(s.date() if row["all_day"] else s, zone) not in skip]
    else:
        starts = [start]
    # Overlaps the range; a zero-length event counts if it starts inside it.
    hits = [s for s in starts if s < hi and (s + length > lo or (not length and s >= lo))]
    if row["all_day"]:
        return [(s.date(), (s + length).date()) for s in hits]
    return [(s.astimezone(zone), (s + length).astimezone(zone)) for s in hits]


def events_between(conn: sqlite3.Connection, first: date, last: date, zone=None) -> list[dict]:
    """Every event occurrence touching days first..last-1, with its member; all-day first, then by start."""
    zone = zone or tz.tzlocal()
    # Cheap pre-filter with a day of slack either side for time zones; exact check below.
    # Single occurrences of a series always come along: they decide which series occurrences to hide.
    rows = conn.execute(
        """SELECT m.id AS member_id, m.name AS member, m.color, e.source_id, e.remote_uid, e.title, e.start, e."end",
                  e.all_day, e.rrule, e.location, e.timezone, e.series_uid, e.original_start, e.cancelled, s.writable
           FROM events e JOIN calendar_sources s ON s.id = e.source_id JOIN members m ON m.id = s.member_id
           WHERE e.rrule IS NOT NULL OR e.series_uid IS NOT NULL OR (e.start < ? AND e."end" >= ?)""",
        ((last + timedelta(days=1)).isoformat(), (first - timedelta(days=1)).isoformat()),
    ).fetchall()
    replaced = {}  # (source, series) -> keys of occurrences that moved or were cancelled
    for row in rows:
        if row["series_uid"] and row["original_start"]:
            replaced.setdefault((row["source_id"], row["series_uid"]), set()).add(_key(_parse(row["original_start"]), zone))

    found = []
    for row in rows:
        if row["cancelled"]:
            continue
        try:
            hits = _occurrences(row, first, last, zone, replaced.get((row["source_id"], row["remote_uid"]), frozenset()))
        except (ValueError, TypeError, KeyError) as e:  # one odd rule or zone must not blank the board
            log.warning("skipping event %r: %s", row["title"], e)
            continue
        for start, end in hits:
            found.append({
                "member_id": row["member_id"],
                "member": row["member"],
                "color": row["color"],
                "title": row["title"],
                "start": start.isoformat(),
                "end": end.isoformat(),
                "all_day": bool(row["all_day"]),
                "location": row["location"],
                # Which remote event this is, so the editor can change it (app/edit.py).
                "source_id": row["source_id"],
                "uid": row["remote_uid"],
                "recurring": bool(row["rrule"] or row["series_uid"]),
                "occurrence": start.isoformat() if row["rrule"] else row["original_start"],
                "writable": bool(row["writable"]),
            })

    def order(e):
        if e["all_day"]:
            return (0, e["start"], 0.0, e["title"])
        return (1, "", _parse(e["start"]).timestamp(), e["title"])
    return sorted(found, key=order)


def events_on(conn: sqlite3.Connection, day: date, zone=None) -> list[dict]:
    """Every member with their events on `day`: all-day first, then by start time."""
    members = {m["id"]: {"name": m["name"], "color": m["color"], "events": []}
               for m in conn.execute("SELECT id, name, color FROM members ORDER BY id")}
    for e in events_between(conn, day, day + timedelta(days=1), zone):
        members[e["member_id"]]["events"].append(
            {k: e[k] for k in ("title", "start", "end", "all_day", "location")})
    return list(members.values())
