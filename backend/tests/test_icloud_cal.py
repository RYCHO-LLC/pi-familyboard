from types import SimpleNamespace

from caldav.lib.error import ReportError

from app import db, icloud_cal

URL = "https://p01-caldav.icloud.com/123/calendars/home/"


def ics(*components):
    body = "".join(f"BEGIN:{kind}\r\nUID:{kind}1\r\n{lines}END:{kind}\r\n" for kind, lines in components)
    return f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\n{body}END:VCALENDAR\r\n"


def event(title, start="DTSTART;TZID=America/New_York:20261210T150000\r\nDTEND;TZID=America/New_York:20261210T160000", extra=""):
    return ("VEVENT", f"SUMMARY:{title}\r\n{start}\r\n{extra}")


def obj(name, data):
    return SimpleNamespace(url=URL + name, data=data)


class FakeCal:
    """`everything` answers the date-range search; `changes` answer sync-token requests in order.
    An exception among `changes` is raised, like iCloud's 403 for a token it forgot."""

    def __init__(self, everything, full_token, *changes):
        self.everything, self.full_token, self.changes = everything, full_token, list(changes)
        self.tokens, self.searches = [], []

    def get_objects_by_sync_token(self, sync_token=None, load_objects=False, disable_fallback=False):
        self.tokens.append(sync_token)
        if sync_token is None:
            return Result([], self.full_token)  # etags only
        result = self.changes.pop(0)
        if isinstance(result, Exception):
            raise result
        return Result(*result)

    def search(self, event, start):
        self.searches.append(start.date().isoformat())
        return self.everything


class Result(list):
    def __init__(self, objects, token):
        super().__init__(objects)
        self.sync_token = token


class FakeDav:
    def __init__(self, cal):
        self.cal = cal

    def principal(self):
        return SimpleNamespace(calendar_home_set=None)

    def calendar(self, url):
        assert url == URL
        return self.cal


def setup(tmp_path):
    conn = db.connect(str(tmp_path / "board.db"))
    with conn:
        conn.execute("INSERT INTO calendar_sources (member_id, provider, remote_id) VALUES (1, 'icloud', ?)", (URL,))
    return conn


def rows(conn):
    return [tuple(r) for r in conn.execute('SELECT title, start, "end", all_day, rrule FROM events ORDER BY title')]


def test_full_then_incremental(tmp_path, monkeypatch):
    monkeypatch.setenv("ICLOUD_USERNAME", "me@example.com")
    conn = setup(tmp_path)
    cal = FakeCal(
        [
            obj("a.ics", ics(event("Dentist"))),
            obj("b.ics", ics(event("Mom bday", "DTSTART;VALUE=DATE:19900316", "RRULE:FREQ=YEARLY\r\n"))),
            obj("c.ics", ics(("VTODO", "SUMMARY:Buy milk\r\n"))),  # a task, not an event
        ],
        "tok1",
        ([obj("a.ics", None), obj("d.ics", ics(event("Swim"))),  # a deleted, d added
          obj("e.ics", ics(event("Old", "DTSTART;VALUE=DATE:20251201"))),  # before July 2026: not kept
          obj("f.ics", ics(event("Gala", extra="ATTENDEE;PARTSTAT=DECLINED:mailto:Me@Example.com\r\n")))], "tok2"),
    )
    dav = FakeDav(cal)

    assert icloud_cal.sync_all(conn, dav) == 1
    assert rows(conn) == [
        ("Dentist", "2026-12-10T15:00:00-05:00", "2026-12-10T16:00:00-05:00", 0, None),
        ("Mom bday", "1990-03-16", "1990-03-17", 1, "RRULE:FREQ=YEARLY"),  # repeating: kept
    ]

    icloud_cal.sync_all(conn, dav)
    assert cal.searches == ["2026-07-01"] and cal.tokens == [None, "tok1"]
    assert [r[0] for r in rows(conn)] == ["Mom bday", "Swim"]
    assert conn.execute("SELECT sync_token FROM calendar_sources").fetchone()[0] == "tok2"


def test_forgotten_token_downloads_everything(tmp_path):
    conn = setup(tmp_path)
    with conn:
        conn.execute("UPDATE calendar_sources SET sync_token = 'old'")
        db.upsert_event(conn, {"source_id": 1, "remote_uid": URL + "gone.ics", "title": "Stale",
                               "start": "2026-12-01", "end": "2026-12-02", "all_day": 1})
    cal = FakeCal([obj("a.ics", ics(event("Dentist")))], "new", ReportError("403 valid-sync-token"))

    icloud_cal.sync_all(conn, FakeDav(cal))
    assert cal.tokens == ["old", None]
    assert [r[0] for r in rows(conn)] == ["Dentist"]
    assert conn.execute("SELECT sync_token FROM calendar_sources").fetchone()[0] == "new"


def test_no_password_means_no_sync(tmp_path, monkeypatch):
    monkeypatch.delenv("ICLOUD_APP_PASSWORD", raising=False)
    assert icloud_cal.sync_all(setup(tmp_path)) == 0


def test_zone_and_moved_occurrence_are_kept(tmp_path):
    conn = setup(tmp_path)
    series = ics(
        event("Swim", "DTSTART;TZID=America/Los_Angeles:20261202T090000\r\nDTEND;TZID=America/Los_Angeles:20261202T100000",
              "RRULE:FREQ=WEEKLY\r\n"),
        event("Swim (moved)", "DTSTART;TZID=America/Los_Angeles:20261210T110000\r\nDTEND;TZID=America/Los_Angeles:20261210T120000",
              "RECURRENCE-ID;TZID=America/Los_Angeles:20261209T090000\r\n"),
    )
    cal = FakeCal([obj("s.ics", series)], "t1", ([obj("s.ics", ics(event("Swim", extra="RRULE:FREQ=WEEKLY\r\n")))], "t2"))
    icloud_cal.sync_all(conn, FakeDav(cal))
    got = [tuple(r) for r in conn.execute("SELECT title, timezone, series_uid IS NOT NULL, original_start FROM events ORDER BY title")]
    assert got == [
        ("Swim", "America/Los_Angeles", 0, None),
        ("Swim (moved)", "America/Los_Angeles", 1, "2026-12-09T09:00:00-08:00"),
    ]
    icloud_cal.sync_all(conn, FakeDav(cal))  # the override was removed upstream: its row goes too
    assert [r[0] for r in conn.execute("SELECT title FROM events")] == ["Swim"]
