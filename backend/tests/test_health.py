from fastapi.testclient import TestClient

from app import db
from app.main import app


def test_health_and_seed(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "board.db"))
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok", "members": 3}
        rows = db.here().execute("SELECT name, color FROM members ORDER BY id").fetchall()
        assert [tuple(r) for r in rows] == [
            ("Ryan", "#34C759"),
            ("Julie", "#1E3A8A"),
            ("Family", "#E6A800"),
        ]


def test_migrations_run_once(tmp_path):
    path = str(tmp_path / "board.db")
    db.connect(path).close()
    conn = db.connect(path)  # second start must not re-run 001 (would fail on UNIQUE name)
    assert conn.execute("SELECT count(*) FROM members").fetchone()[0] == 3
    assert conn.execute("PRAGMA user_version").fetchone()[0] == len(list(db.MIGRATIONS.glob("*.sql")))


def test_each_thread_gets_its_own_connection(tmp_path, monkeypatch):
    # The wake-from-sleep bug: requests on several threads shared one connection and mixed up results.
    import threading
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "board.db"))
    seen = []
    threads = [threading.Thread(target=lambda: seen.append(db.here())) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert seen[0] is not seen[1] and db.here() is db.here()


def test_pages_are_rechecked_after_a_deploy(tmp_path, monkeypatch):
    from app import main
    (tmp_path / "index.html").write_text("<!doctype html><title>board</title>")
    monkeypatch.setattr(main.app.routes[-1].app, "directory", str(tmp_path))
    monkeypatch.setattr(main.app.routes[-1].app, "all_directories", [str(tmp_path)])
    r = TestClient(app).get("/")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
    assert "cache-control" not in TestClient(app).get("/health").headers
