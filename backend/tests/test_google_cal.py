from app import db, google_cal


class FakeResponse:
    def __init__(self, status, body=None):
        self.status_code, self._body = status, body or {}

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class FakeGoogle:
    """Replays canned pages; records the params of each request."""

    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def get(self, url, params=None):
        self.calls.append((url, dict(params or {})))
        return self.responses.pop(0)


def ev(id, title="Dentist", start="2026-12-10T15:00:00-05:00", **extra):
    return {"id": id, "summary": title, "start": {"dateTime": start}, "end": {"dateTime": start}, **extra}


def setup(tmp_path):
    conn = db.connect(str(tmp_path / "board.db"))
    with conn:
        conn.execute("INSERT INTO calendar_sources (member_id, provider, remote_id) VALUES (2, 'google', 'julie@x#home')")
    return conn


def titles(conn):
    return [r[0] for r in conn.execute("SELECT title FROM events ORDER BY title")]


def test_full_then_incremental_sync(tmp_path):
    conn = setup(tmp_path)
    allday = {"id": "b", "summary": "Trip", "start": {"date": "2026-12-20"}, "end": {"date": "2026-12-22"}}
    weekly = ev("c", "Soccer", recurrence=["RRULE:FREQ=WEEKLY;BYDAY=SA"])
    full = FakeGoogle(
        FakeResponse(200, {"items": [ev("a"), allday], "nextPageToken": "p2"}),
        FakeResponse(200, {"items": [weekly], "nextSyncToken": "t1"}),
    )
    assert google_cal.sync_all(conn, full) == 1
    assert titles(conn) == ["Dentist", "Soccer", "Trip"]
    assert "%40" in full.calls[0][0] and "%23" in full.calls[0][0]  # calendar id escaped
    assert full.calls[1][1]["pageToken"] == "p2"
    row = conn.execute("SELECT all_day, start, rrule FROM events WHERE remote_uid='b'").fetchone()
    assert tuple(row) == (1, "2026-12-20", None)
    assert conn.execute("SELECT rrule FROM events WHERE remote_uid='c'").fetchone()[0] == "RRULE:FREQ=WEEKLY;BYDAY=SA"

    # Next round: only changes, using the saved token. Dentist renamed, Trip cancelled, Soccer declined.
    declined = ev("c", "Soccer", attendees=[{"email": "x@y", "self": True, "responseStatus": "declined"}])
    inc = FakeGoogle(FakeResponse(200, {"items": [ev("a", "Orthodontist"), {"id": "b", "status": "cancelled"}, declined], "nextSyncToken": "t2"}))
    google_cal.sync_all(conn, inc)
    assert inc.calls[0][1]["syncToken"] == "t1"
    assert titles(conn) == ["Orthodontist"]
    assert conn.execute("SELECT sync_token FROM calendar_sources").fetchone()[0] == "t2"


def test_expired_token_resyncs_from_scratch(tmp_path):
    conn = setup(tmp_path)
    google_cal.sync_all(conn, FakeGoogle(FakeResponse(200, {"items": [ev("a"), ev("old", "Stale")], "nextSyncToken": "t1"})))
    g = FakeGoogle(FakeResponse(410), FakeResponse(200, {"items": [ev("a")], "nextSyncToken": "t9"}))
    google_cal.sync_all(conn, g)
    assert "syncToken" not in g.calls[1][1]
    assert titles(conn) == ["Dentist"]  # stale event gone
    assert conn.execute("SELECT sync_token FROM calendar_sources").fetchone()[0] == "t9"


def test_failure_keeps_old_cache(tmp_path):
    conn = setup(tmp_path)
    google_cal.sync_all(conn, FakeGoogle(FakeResponse(200, {"items": [ev("a")], "nextSyncToken": "t1"})))
    broken = FakeGoogle(FakeResponse(200, {"items": [{"id": "a", "status": "cancelled"}], "nextPageToken": "p2"}), FakeResponse(500))
    try:
        google_cal.sync_all(conn, broken)
    except RuntimeError:
        pass
    assert titles(conn) == ["Dentist"]  # half-applied page rolled back
    assert conn.execute("SELECT sync_token FROM calendar_sources").fetchone()[0] == "t1"


def test_no_sources_means_no_google_calls(tmp_path):
    conn = db.connect(str(tmp_path / "board.db"))
    assert google_cal.sync_all(conn, FakeGoogle()) == 0


def test_moved_and_cancelled_occurrences(tmp_path):
    conn = setup(tmp_path)
    series = ev("s", "Swim", start="2026-12-02T18:00:00-05:00", recurrence=["RRULE:FREQ=WEEKLY"])
    series["start"]["timeZone"] = "America/New_York"
    moved = ev("s_20261209T230000Z", "Swim", start="2026-12-10T19:00:00-05:00", recurringEventId="s",
               originalStartTime={"dateTime": "2026-12-09T18:00:00-05:00"})
    cancelled = {"id": "s_20261216T230000Z", "status": "cancelled", "recurringEventId": "s",
                 "originalStartTime": {"dateTime": "2026-12-16T18:00:00-05:00"}}
    google_cal.sync_all(conn, FakeGoogle(FakeResponse(200, {"items": [series, moved, cancelled], "nextSyncToken": "t1"})))
    got = [tuple(r) for r in conn.execute(
        "SELECT remote_uid, timezone, series_uid, original_start, cancelled FROM events ORDER BY remote_uid")]
    assert got == [
        ("s", "America/New_York", None, None, 0),
        ("s_20261209T230000Z", None, "s", "2026-12-09T18:00:00-05:00", 0),
        ("s_20261216T230000Z", None, "s", "2026-12-16T18:00:00-05:00", 1),
    ]
    # The whole series is deleted: its single occurrences go with it.
    google_cal.sync_all(conn, FakeGoogle(FakeResponse(200, {"items": [{"id": "s", "status": "cancelled"}], "nextSyncToken": "t2"})))
    assert conn.execute("SELECT count(*) FROM events").fetchone()[0] == 0
