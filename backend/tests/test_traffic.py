import json
import urllib.error

import pytest

from app import traffic


def encode(points):
    """Google's polyline encoding, to build fake answers."""
    out, plat, plon = "", 0, 0
    for lat, lon in points:
        for v, prev in ((round(lat * 1e5), plat), (round(lon * 1e5), plon)):
            d = v - prev
            d = ~(d << 1) if d < 0 else d << 1
            while d >= 0x20:
                out += chr((0x20 | (d & 0x1F)) + 63)
                d >>= 5
            out += chr(d + 63)
        plat, plon = round(lat * 1e5), round(lon * 1e5)
    return out


ROUTE = [(38.83, -97.2), (38.83, -97.15), (38.83, -97.1), (38.84, -97.05)]  # home, then east


def reply(data):
    return type("R", (), {"__enter__": lambda s: s, "__exit__": lambda *a: None, "read": lambda s: json.dumps(data).encode()})()


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "test-key")
    monkeypatch.setenv("LATITUDE", "38.83")
    monkeypatch.setenv("LONGITUDE", "-97.2")
    monkeypatch.setenv("TRAFFIC_TRIPS", " Work = 1 Main St ;School=2 Oak Ave;bad;=3 Elm;Gym=4 Pine;Extra=5 Ash")
    monkeypatch.delenv("TOMTOM_API_KEY", raising=False)
    monkeypatch.setattr(traffic, "_cache", {"at": 0.0, "data": None})
    monkeypatch.setattr(traffic, "_today", {"date": None, "count": 0, "lines": 0, "incidents": 0})
    monkeypatch.setattr(traffic, "_lines", {"at": 0.0, "by": {}})
    monkeypatch.setattr(traffic, "_incidents", {"at": 0.0, "raw": None})
    sent = []

    def fake_urlopen(req, timeout):
        sent.append(req)
        if isinstance(req, str):  # TomTom
            return reply({"incidents": [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [-97.12, 38.8302]},
                                         "properties": {"iconCategory": 1, "delay": 300, "roadNumbers": ["I-80"], "from": "Exit 5"}}]})
        body = json.loads(req.data)
        if body["destination"]["address"] == "2 Oak Ave":
            raise urllib.error.URLError("offline")
        route = {"duration": "1500s", "staticDuration": "960s", "description": "I-90 N"}
        if "extraComputations" in body:
            route["polyline"] = {"encodedPolyline": encode(ROUTE)}
            route["travelAdvisory"] = {"speedReadingIntervals": [{"endPolylinePointIndex": 2, "speed": "NORMAL"},
                                                                 {"startPolylinePointIndex": 2, "endPolylinePointIndex": 3, "speed": "TRAFFIC_JAM"}]}
        return reply({"routes": [route]})
    monkeypatch.setattr(traffic.urllib.request, "urlopen", fake_urlopen)
    return sent


def test_trips_parse_and_cap_at_three(setup):
    assert traffic.trips() == [("Work", "1 Main St"), ("School", "2 Oak Ave"), ("Gym", "4 Pine")]


def test_drive_times_with_traffic_and_the_request_google_gets(setup):
    data = traffic.get_traffic()
    work = data["trips"][0]
    assert {k: work[k] for k in ("name", "minutes", "usual", "via", "level")} == {"name": "Work", "minutes": 25, "usual": 16, "via": "I-90 N", "level": "red"}
    assert [line["speed"] for line in work["lines"]] == ["NORMAL", "TRAFFIC_JAM"]
    assert data["trips"][1] == {"name": "School", "error": True}  # failed, nothing earlier to fall back on
    req = setup[0]
    assert req.get_header("X-goog-api-key") == "test-key" and "key" not in req.full_url
    assert "speedReadingIntervals" in req.get_header("X-goog-fieldmask")  # first round: lines too
    body = json.loads(req.data)
    assert body["routingPreference"] == "TRAFFIC_AWARE" and body["extraComputations"] == ["TRAFFIC_ON_POLYLINE"]
    # Cached: a second look within 5 minutes asks Google nothing.
    n = len(setup)
    traffic.get_traffic()
    assert len(setup) == n
    # After 5 minutes: times only (the cheaper request); the lines from before stay on the map.
    traffic._cache["at"] = 0.0
    data = traffic.get_traffic()
    assert setup[n].get_header("X-goog-fieldmask") == traffic.FIELDS and "extraComputations" not in json.loads(setup[n].data)
    assert data["trips"][0]["lines"] == work["lines"]


def test_a_failed_trip_keeps_its_last_answer(setup):
    traffic._cache["data"] = {"updated": "x", "trips": [{"name": "School", "minutes": 11, "usual": 10, "via": "", "level": "green"}]}
    assert traffic.get_traffic()["trips"][1] == {"name": "School", "minutes": 11, "usual": 10, "via": "", "level": "green", "stale": True}


def test_levels():
    assert traffic.level(12, 10) == "green"  # 2 min late
    assert traffic.level(23, 20) == "green"  # 15%
    assert traffic.level(26, 20) == "amber"
    assert traffic.level(29, 20) == "red"


def test_not_set_up(monkeypatch):
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)
    assert traffic.get_traffic() is None


def test_daily_limit_stops_asking_google(setup, monkeypatch):
    monkeypatch.setattr(traffic, "MAX_PER_DAY", 4)  # 3 trips a round: the first times-only round fits, the next doesn't
    traffic.get_traffic()  # lines round: its own budget
    traffic._cache["at"] = 0.0
    second = traffic.get_traffic()
    n = len(setup)
    traffic._cache["at"] = 0.0
    assert traffic.get_traffic() == second and len(setup) == n


def test_lines_budget_falls_back_to_times_only(setup, monkeypatch):
    monkeypatch.setattr(traffic, "LINES_PER_DAY", 2)  # less than one round of 3 trips
    traffic.get_traffic()
    assert "extraComputations" not in json.loads(setup[0].data)
    assert traffic.get_traffic()["map"] is None


def test_decode_googles_example():
    assert traffic.decode("_p~iF~ps|U_ulLnnqC_mqNvxq`@") == [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]


def test_map_fits_home_and_routes_in_the_card(setup):
    data = traffic.get_traffic()
    m = data["map"]
    assert 8 <= m["zoom"] <= 12
    for x, y in [m["home"], data["trips"][0]["end"]]:
        assert traffic.PAD["left"] - 1 <= x <= traffic.W - traffic.PAD["right"] + 1
        assert traffic.PAD["top"] - 1 <= y <= traffic.H - traffic.PAD["bottom"] + 1
    assert data["trips"][0]["lines"][0]["d"].startswith(f"M{m['home'][0]} {m['home'][1]}")
    assert data["incidents"] is None  # no TomTom key


def test_incidents_on_our_route_in_our_direction():
    routes = {"Work": [("NORMAL", ROUTE)]}
    def inc(coords, cat=1, kind="LineString"):
        return {"geometry": {"type": kind, "coordinates": coords}, "properties": {"iconCategory": cat, "delay": 120}}
    east = [[-97.13, 38.8301], [-97.12, 38.8301]]
    found = traffic.match([
        inc(east),  # on it, same way
        inc(east[::-1], cat=8),  # on it, the other way (other side of the highway)
        inc([[-97.13, 38.84], [-97.12, 38.84]], cat=9),  # 1 km north: another road
        inc(east, cat=6),  # a jam: the lines show it
        inc([-97.16, 38.8299], cat=8, kind="Point"),  # a closure point on it
    ], routes, 38.83)
    assert [(i["kind"], i["trips"]) for i in found] == [("accident", ["Work"]), ("closed", ["Work"])]
    assert found[0]["delay"] == 2


def test_incidents_from_tomtom_every_10_minutes(setup, monkeypatch):
    monkeypatch.setenv("TOMTOM_API_KEY", "tt-key")
    data = traffic.get_traffic()
    tomtom = [r for r in setup if isinstance(r, str)]
    assert len(tomtom) == 1 and "categoryFilter=1%2C7%2C8%2C9%2C14" in tomtom[0]
    assert [(i["kind"], i["text"], i["trips"]) for i in data["incidents"]] == [("accident", "Accident on I-80 near Exit 5", ["Work", "Gym"])]
    traffic._cache["at"] = 0.0
    traffic.get_traffic()
    assert len([r for r in setup if isinstance(r, str)]) == 1  # within 10 minutes: not asked again
