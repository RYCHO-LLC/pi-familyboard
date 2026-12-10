from datetime import date

from dateutil import tz

from app import db, today

NY = tz.gettz("America/New_York")
DAY = date(2026, 12, 16)


def setup(tmp_path, *events):
    """events: (member_id, title, start, end, all_day, rrule) plus an optional dict of extra columns."""
    conn = db.connect(str(tmp_path / "board.db"))
    with conn:
        for member in (1, 2, 3):
            conn.execute("INSERT INTO calendar_sources (member_id, provider, remote_id) VALUES (?, 'google', ?)", (member, f"cal{member}"))
        for i, (member, title, start, end, all_day, rrule, *extra) in enumerate(events):
            row = {"source_id": member, "remote_uid": f"e{i}", "title": title, "start": start, "end": end,
                   "all_day": all_day, "rrule": rrule, **(extra[0] if extra else {})}
            cols = ", ".join(f'"{c}"' for c in row)
            conn.execute(f"INSERT INTO events ({cols}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
    return conn


def titles(conn, day=DAY):
    return {m["name"]: [e["title"] for e in m["events"]] for m in today.events_on(conn, day, NY)}


def test_one_off_events_and_order(tmp_path):
    conn = setup(
        tmp_path,
        (1, "Dentist", "2026-12-16T09:30:00-05:00", "2026-12-16T10:30:00-05:00", 0, None),
        (1, "Trip", "2026-12-15", "2026-12-18", 1, None),  # multi-day, covers the 16th
        (1, "Lunch", "2026-12-16T12:00:00Z", "2026-12-16T13:00:00Z", 0, None),  # 7 AM in New York
        (2, "Late", "2026-12-17T03:00:00Z", "2026-12-17T04:00:00Z", 0, None),  # 10 PM on the 16th locally
        (2, "Tomorrow", "2026-12-17", "2026-12-18", 1, None),
        (3, "Ended at midnight", "2026-12-15T23:00:00-05:00", "2026-12-16T00:00:00-05:00", 0, None),
    )
    assert titles(conn) == {"Ryan": ["Trip", "Lunch", "Dentist"], "Julie": ["Late"], "Family": []}


def test_repeating_events(tmp_path):
    conn = setup(
        tmp_path,
        (2, "Mom bday", "1990-12-16", "1990-12-17", 1, "RRULE:FREQ=YEARLY"),
        (2, "Old bday", "2020-12-16", "2020-12-17", 1, "RRULE:FREQ=YEARLY;UNTIL=20221215"),  # series ended
        (1, "Swim", "2026-12-02T18:00:00-05:00", "2026-12-02T19:00:00-05:00", 0, "RRULE:FREQ=WEEKLY"),
        (3, "Piano", "2026-12-02T16:00:00-05:00", "2026-12-02T17:00:00-05:00", 0,
         "RRULE:FREQ=WEEKLY\nEXDATE;TZID=America/New_York:20261216T160000"),  # skipped this week
    )
    got = today.events_on(conn, DAY, NY)
    assert titles(conn) == {"Ryan": ["Swim"], "Julie": ["Mom bday"], "Family": []}
    swim = got[0]["events"][0]
    assert (swim["start"], swim["end"]) == ("2026-12-16T18:00:00-05:00", "2026-12-16T19:00:00-05:00")
    assert got[1]["events"][0]["start"] == "2026-12-16"
    assert titles(conn, date(2026, 12, 23))["Family"] == ["Piano"]


def test_bad_rule_is_skipped(tmp_path):
    conn = setup(tmp_path, (1, "Broken", "2026-12-16", "2026-12-17", 1, "RRULE:FREQ=NEVER"),
                 (1, "Fine", "2026-12-16", "2026-12-17", 1, None))
    assert titles(conn)["Ryan"] == ["Fine"]


def test_range_for_a_week(tmp_path):
    conn = setup(
        tmp_path,
        (1, "Swim", "2026-12-02T18:00:00-05:00", "2026-12-02T19:00:00-05:00", 0, "RRULE:FREQ=WEEKLY"),
        (2, "Trip", "2026-12-12", "2026-12-15", 1, None),  # starts before the range, ends inside it
        (3, "After", "2026-12-20", "2026-12-21", 1, None),  # the day after the range
    )
    got = today.events_between(conn, date(2026, 12, 13), date(2026, 12, 20), NY)  # Sun..Sat
    assert [(e["member"], e["title"], e["start"][:10]) for e in got] == [
        ("Julie", "Trip", "2026-12-12"),
        ("Ryan", "Swim", "2026-12-16"),
    ]
    assert got[0]["color"] == "#1E3A8A"


def test_events_endpoint_checks_range(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "board.db"))
    with TestClient(app) as client:
        assert client.get("/api/events?start=2026-12-13&end=2026-12-20").json() == []
        assert client.get("/api/events?start=2026-12-20&end=2026-12-13").status_code == 400
        assert client.get("/api/events?start=2026-12-01&end=2027-03-01").status_code == 400
        assert [m["name"] for m in client.get("/api/today?day=2026-12-17").json()] == ["Ryan", "Julie", "Family"]
        assert client.get("/api/today").status_code == 200


def starts(conn, day):
    return [(m["name"], e["title"], e["start"]) for m in today.events_on(conn, day, NY) for e in m["events"]]


def test_series_keeps_wall_time_across_daylight_saving(tmp_path):
    conn = setup(
        tmp_path,
        # Started in daylight time (-04:00); 6 PM must stay 6 PM after the November change...
        (1, "Swim", "2026-10-28T18:00:00-04:00", "2026-10-28T19:00:00-04:00", 0, "RRULE:FREQ=WEEKLY",
         {"timezone": "America/New_York"}),
        # ...and one started in standard time must stay 6 PM after the March change.
        (2, "Yoga", "2027-01-06T18:00:00-05:00", "2027-01-06T19:00:00-05:00", 0, "RRULE:FREQ=WEEKLY",
         {"timezone": "America/New_York"}),
    )
    assert starts(conn, date(2026, 11, 4)) == [("Ryan", "Swim", "2026-11-04T18:00:00-05:00")]
    assert starts(conn, date(2027, 3, 17)) == [("Ryan", "Swim", "2027-03-17T18:00:00-04:00"),
                                               ("Julie", "Yoga", "2027-03-17T18:00:00-04:00")]


def test_series_in_another_zone_shows_in_local_time(tmp_path):
    conn = setup(tmp_path, (1, "Call", "2026-10-28T09:00:00-07:00", "2026-10-28T10:00:00-07:00", 0, "RRULE:FREQ=WEEKLY",
                            {"timezone": "America/Los_Angeles"}))
    assert starts(conn, date(2026, 12, 16)) == [("Ryan", "Call", "2026-12-16T12:00:00-05:00")]  # 9 AM Pacific


def test_moved_and_cancelled_occurrences(tmp_path):
    tzinfo = {"timezone": "America/New_York"}
    conn = setup(
        tmp_path,
        (1, "Swim", "2026-12-02T18:00:00-05:00", "2026-12-02T19:00:00-05:00", 0, "RRULE:FREQ=WEEKLY", tzinfo),  # e0
        (1, "Swim", "2026-12-10T19:00:00-05:00", "2026-12-10T20:00:00-05:00", 0, None,
         {"series_uid": "e0", "original_start": "2026-12-09T18:00:00-05:00"}),  # moved Wed -> Thu
        (1, "Swim", "2026-12-16T18:00:00-05:00", "2026-12-16T18:00:00-05:00", 0, None,
         {"series_uid": "e0", "original_start": "2026-12-16T23:00:00Z", "cancelled": 1}),  # same moment, UTC
        (2, "Mom bday", "1990-12-16", "1990-12-17", 1, "RRULE:FREQ=YEARLY"),  # e3
        (2, "Mom bday party", "2026-12-19", "2026-12-20", 1, None,
         {"series_uid": "e3", "original_start": "2026-12-16"}),  # all-day occurrence moved to Saturday
    )
    assert starts(conn, date(2026, 12, 9)) == []
    assert starts(conn, date(2026, 12, 10)) == [("Ryan", "Swim", "2026-12-10T19:00:00-05:00")]
    assert starts(conn, date(2026, 12, 16)) == []
    assert starts(conn, date(2026, 12, 19)) == [("Julie", "Mom bday party", "2026-12-19")]
    assert starts(conn, date(2026, 12, 23)) == [("Ryan", "Swim", "2026-12-23T18:00:00-05:00")]  # series carries on
