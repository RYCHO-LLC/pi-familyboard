import subprocess

from fastapi.testclient import TestClient

from app import main, screen


def test_screen_levels(monkeypatch):
    sent = []

    def fake_run(cmd, **kw):
        sent.append(int(cmd[3]))
        return subprocess.CompletedProcess(cmd, 0, stdout="")

    monkeypatch.setattr(screen.subprocess, "run", fake_run)
    client = TestClient(main.app)
    for body in ({"on": False}, {"on": True, "dim": True}, {"on": True}):
        assert client.post("/api/screen", json=body).json() == {"ok": True}
    assert sent == [0, screen.NIGHT, screen.DAY]


def test_missing_ddcutil_is_not_an_error(monkeypatch):
    def missing(cmd, **kw):
        raise FileNotFoundError("ddcutil")

    monkeypatch.setattr(screen.subprocess, "run", missing)
    assert screen.set_level(0) is False


def test_photos_lists_only_images(tmp_path, monkeypatch):
    for name in ("b.JPG", "a.png", "notes.txt", ".hidden.jpg"):
        (tmp_path / name).write_bytes(b"x")
    monkeypatch.setattr(main, "PHOTOS", tmp_path)
    assert TestClient(main.app).get("/api/photos").json() == ["a.png", "b.JPG"]
    monkeypatch.setattr(main, "PHOTOS", tmp_path / "missing")
    assert TestClient(main.app).get("/api/photos").json() == []
