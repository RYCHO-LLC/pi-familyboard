from datetime import date, datetime
from zoneinfo import ZoneInfo

import icalendar
import pytest

from app import db, edit

NY = ZoneInfo("America/New_York")
SERIES = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//test//EN
BEGIN:VEVENT
UID:class-1
SUMMARY:Swim class
DTSTART;TZID=America/New_York:20260708T180000
DTEND;TZID=America/New_York:20260708T190000
RRULE:FREQ=WEEKLY
END:VEVENT
BEGIN:VEVENT
UID:class-1
RECURRENCE-ID;TZID=America/New_York:20261216T180000
SUMMARY:Swim class (moved)
DTSTART;TZID=America/New_York:20261216T190000
DTEND;TZID=America/New_York:20261216T200000
END:VEVENT
END:VCALENDAR
"""


@pytest.fixture(autouse=True)
def new_york(monkeypatch):
    monkeypatch.setenv("TZ", "America/New_York")


def vevents(cal):
    return list(cal.walk("VEVENT"))


# --- Editor input ---------------------------------------------------------------------------------

def test_fields_local_times_and_checks():
    title, start, end, all_day = edit.fields({"title": "  Dentist   visit ", "start": "2026-12-05T18:00", "end": "2026-12-05T19:00"})
    assert (title, start, end, all_day) == ("Dentist visit", datetime(2026, 12, 5, 18, tzinfo=NY), datetime(2026, 12, 5, 19, tzinfo=NY), False)
    assert edit.fields({"title": "Trip", "start": "2026-12-05", "end": "2026-12-07", "all_day": True})[1:3] == (date(2026, 12, 5), date(2026, 12, 7))
    for bad in ({"title": " ", "start": "2026-12-05T18:00", "end": "2026-12-05T19:00"},
                {"title": "x", "start": "2026-12-05T19:00", "end": "2026-12-05T18:00"},
                {"title": "x", "start": "2026-12-05", "end": "2026-12-05T18:00"},
                {"title": "x", "start": "soon", "end": "later"}):
        with pytest.raises(edit.EditError):
            edit.fields(bad)


# --- iCloud: iCalendar changes ----------------------------------------------------------------------

def test_ical_new_has_its_time_zone():
    cal = icalendar.Calendar.from_ical(edit.ical_new("Dinner", datetime(2026, 12, 5, 18, tzinfo=NY), datetime(2026, 12, 5, 19, tzinfo=NY)))
    ev = vevents(cal)[0]
    assert str(ev["SUMMARY"]) == "Dinner" and ev.start == datetime(2026, 12, 5, 18, tzinfo=NY)
    assert [str(t["TZID"]) for t in cal.walk("VTIMEZONE")] == ["America/New_York"]


def test_ical_one_date_of_a_series_becomes_an_override():
    cal = icalendar.Calendar.from_ical(SERIES)
    occ = datetime(2026, 12, 9, 18, tzinfo=NY).isoformat()  # an untouched date
    edit.ical_update(cal, occ, "one", "Swim (pool closed)", datetime(2026, 12, 9, 17, tzinfo=NY), datetime(2026, 12, 9, 18, tzinfo=NY))
    override = [e for e in vevents(cal) if "RECURRENCE-ID" in e and e["RECURRENCE-ID"].dt == datetime(2026, 12, 9, 18, tzinfo=NY)]
    assert len(override) == 1 and str(override[0]["SUMMARY"]) == "Swim (pool closed)"
    assert str(override[0]["UID"]) == "class-1"
    assert edit._i_master(cal).start == datetime(2026, 7, 8, 18, tzinfo=NY)  # series untouched


def test_ical_whole_series_moves_by_the_same_wall_clock_shift():
    cal = icalendar.Calendar.from_ical(SERIES)
    # December date moved from 6 PM to 6:30 PM, "all": the July start moves to 6:30 PM too (not shifted by DST).
    occ = datetime(2026, 12, 9, 18, tzinfo=NY).isoformat()
    edit.ical_update(cal, occ, "all", "Swim", datetime(2026, 12, 9, 18, 30, tzinfo=NY), datetime(2026, 12, 9, 19, 45, tzinfo=NY))
    master = edit._i_master(cal)
    assert (master.start, master.end) == (datetime(2026, 7, 8, 18, 30, tzinfo=NY), datetime(2026, 7, 8, 19, 45, tzinfo=NY))
    assert "RRULE" in master


def test_ical_delete_one_date_or_all():
    cal = icalendar.Calendar.from_ical(SERIES)
    moved = datetime(2026, 12, 16, 18, tzinfo=NY).isoformat()
    assert edit.ical_delete(cal, moved, "one") is False
    assert not [e for e in vevents(cal) if "RECURRENCE-ID" in e]  # the override for that date is gone
    assert edit._i_master(cal)["EXDATE"].dts[0].dt == datetime(2026, 12, 16, 18, tzinfo=NY)
    assert edit.ical_delete(cal, moved, "all") is True
    assert edit.ical_delete(cal, None, "one") is True  # a one-off is deleted whole


# --- Google, and choosing the calendar --------------------------------------------------------------

class FakeHttp:
    def __init__(self, instances=()):
        self.calls, self.instances = [], list(instances)

    def _ok(self, body=None):
        class R:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return body or {}
        return R()

    def get(self, url, params=None):
        self.calls.append(("GET", url, params))
        return self._ok({"items": self.instances})

    def post(self, url, json=None):
        self.calls.append(("POST", url, json))
        return self._ok()

    def patch(self, url, json=None):
        self.calls.append(("PATCH", url, json))
        return self._ok()

    def delete(self, url):
        self.calls.append(("DELETE", url, None))
        return self._ok()


@pytest.fixture
def board(tmp_path, monkeypatch):
    conn = db.connect(str(tmp_path / "board.db"))
    with conn:
        conn.executemany(
            "INSERT INTO calendar_sources (id, member_id, provider, remote_id, writable, is_default) VALUES (?, ?, 'google', ?, ?, ?)",
            [(1, 2, "cake", 1, 0), (2, 2, "rendezvous", 1, 1), (3, 3, "holidays", 0, 0)],
        )
        conn.execute("""INSERT INTO events (source_id, remote_uid, title, start, "end", all_day, rrule, timezone)
                        VALUES (2, 'yoga', 'Yoga', '2026-07-06T07:00:00-04:00', '2026-07-06T08:00:00-04:00', 0,
                                'RRULE:FREQ=WEEKLY', 'America/New_York')""")
        conn.execute("""INSERT INTO events (source_id, remote_uid, title, start, "end", all_day)
                        VALUES (2, 'lunch', 'Lunch', '2026-12-05T12:00:00-05:00', '2026-12-05T13:00:00-05:00', 0)""")
    http = FakeHttp()
    synced = []
    monkeypatch.setattr(edit, "_remote", lambda source: http)
    monkeypatch.setattr(edit, "_resync", lambda conn, source_id, remote: synced.append(source_id))
    return conn, http, synced


def test_create_goes_to_the_default_calendar(board):
    conn, http, synced = board
    edit.create(conn, 2, {"title": "Dinner", "start": "2026-12-05T18:00", "end": "2026-12-05T19:00"})
    method, url, body = http.calls[0]
    assert method == "POST" and "/calendars/rendezvous/events" in url
    assert body["start"] == {"dateTime": "2026-12-05T18:00:00-05:00", "timeZone": "America/New_York"}
    assert synced == [2]
    with pytest.raises(edit.EditError):  # Family has only a read-only calendar here
        edit.create(conn, 3, {"title": "x", "start": "2026-12-05", "end": "2026-12-06", "all_day": True})


def test_google_one_date_of_series_is_cancelled_not_deleted(board):
    conn, http, synced = board
    http.instances = [{"id": "yoga_20261207T120000Z", "originalStartTime": {"dateTime": "2026-12-07T07:00:00-05:00"}}]
    edit.delete(conn, 2, "yoga", "2026-12-07T07:00:00-05:00", "one")
    assert http.calls[-1] == ("PATCH", http.calls[-1][1], {"status": "cancelled"})
    assert http.calls[-1][1].endswith("/events/yoga_20261207T120000Z")


def test_google_whole_series_patch_keeps_the_series_start_date(board):
    conn, http, synced = board
    edit.update(conn, 2, "yoga", "2026-12-07T07:00:00-05:00", "all", 2,
                {"title": "Yoga!", "start": "2026-12-07T07:30", "end": "2026-12-07T08:30"})
    method, url, body = http.calls[-1]
    assert method == "PATCH" and url.endswith("/events/yoga")
    assert body["start"]["dateTime"].startswith("2026-07-06T07:30") and body["summary"] == "Yoga!"


def test_moving_a_one_off_to_someone_else_and_read_only_calendars(board):
    conn, http, synced = board
    with conn:
        conn.execute("INSERT INTO calendar_sources (id, member_id, provider, remote_id, writable, is_default) VALUES (4, 1, 'google', 'rc', 1, 1)")
    edit.update(conn, 2, "lunch", None, "all", 1, {"title": "Lunch", "start": "2026-12-05T12:00", "end": "2026-12-05T13:00"})
    assert [(m, u.rsplit("/calendars/", 1)[1]) for m, u, _ in http.calls] == [("POST", "rc/events"), ("DELETE", "rendezvous/events/lunch")]
    with pytest.raises(edit.EditError):
        edit.delete(conn, 3, "anything", None, "all")
