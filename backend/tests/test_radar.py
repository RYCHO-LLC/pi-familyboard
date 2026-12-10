from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app import main, radar

UTC = timezone.utc


def test_home_tile_position(monkeypatch):
    monkeypatch.setenv("LATITUDE", "38.83")
    monkeypatch.setenv("LONGITUDE", "-97.21")
    x, y = radar.center()
    assert abs(x - 29.44) < 0.01 and abs(y - 49.0) < 0.01  # zoom 7, made-up home


def test_frames_now_then_quarter_hours_for_four_hours():
    now = datetime(2026, 12, 6, 0, 58, tzinfo=UTC)
    init = datetime(2026, 12, 5, 23, 0, tzinfo=UTC)  # the run is ~2 h old, as usual
    f = radar.frames(now, init)
    assert f[0] == {"id": "now", "time": now.isoformat(), "forecast": False}
    assert [x["time"][11:16] for x in f[1:3]] == ["01:00", "01:15"]
    assert f[1]["id"] == "hrrr-202612052300-0120"  # 01:00 is 120 minutes into the 23:00 run
    assert f[-1]["time"][11:16] == "04:45" and len(f) == 1 + 16
    assert radar.frames(now, None) == f[:1]  # forecast unavailable: still show now


def test_only_our_tiles_are_fetched():
    assert radar.source("base", 7, 36, 49) == "https://tile.openstreetmap.org/7/36/49.png"
    assert radar.source("now", 7, 36, 49).endswith("/nexrad-n0q-900913/7/36/49.png")
    assert "hrrr::REFD-F0120-202612052300/7/36/49.png" in radar.source("hrrr-202612052300-0120", 7, 36, 49)
    for bad in [("../etc", 7, 1, 1), ("base", 9, 1, 1), ("now", 7, 128, 1), ("now", 7, -1, 1), ("hrrr-x-0120", 7, 1, 1)]:
        assert radar.source(*bad) is None


def test_tile_endpoint_caches_and_rejects(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(radar, "_get", lambda url: calls.append(url) or b"PNG")
    monkeypatch.setattr(radar, "BASE_DIR", tmp_path)
    monkeypatch.setattr(radar, "_tiles", {})
    client = TestClient(main.app)
    for _ in range(2):
        r = client.get("/api/radar/base/7/36/49.png")
        assert r.status_code == 200 and r.content == b"PNG"
        client.get("/api/radar/hrrr-202612052300-0120/7/36/49.png")
    assert len(calls) == 2  # each fetched once: base from disk, forecast from memory
    assert client.get("/api/radar/evil/7/36/49.png").status_code == 404


def test_traffic_map_tiles_only_near_home(monkeypatch):
    monkeypatch.setenv("LATITUDE", "38.83")
    monkeypatch.setenv("LONGITUDE", "-97.2")
    x, y = (int(v) for v in radar.to_tile(38.83, -97.2, 10))
    assert radar.source("base", 10, x, y) == f"https://tile.openstreetmap.org/10/{x}/{y}.png"
    assert radar.source("base", 10, x + 20, y) is None  # ~200 miles away
    assert radar.source("now", 10, x, y) is None  # radar stays at its own zoom
    assert radar.source("base", 13, x * 8, y * 8) is None  # closer than the map uses
