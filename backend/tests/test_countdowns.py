from fastapi.testclient import TestClient

from app.main import app


def test_countdown_flow(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "board.db"))
    with TestClient(app) as c:
        assert c.get("/api/countdown").json() is None
        assert c.put("/api/countdown", json={"title": " christmas ", "target": "2026-12-25"}).json() == \
            {"title": "Christmas", "target": "2026-12-25T00:00"}
        # A new one replaces the old.
        c.put("/api/countdown", json={"title": "Disney trip", "target": "2027-03-03T08:30:45"})
        assert c.get("/api/countdown").json() == {"title": "Disney trip", "target": "2027-03-03T08:30"}
        # Bad input is refused and leaves the countdown alone.
        assert c.put("/api/countdown", json={"title": "", "target": "2027-01-01"}).status_code == 422
        assert c.put("/api/countdown", json={"title": "X", "target": "soon"}).status_code == 422
        assert c.get("/api/countdown").json()["title"] == "Disney trip"
