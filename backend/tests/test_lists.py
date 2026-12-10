from fastapi.testclient import TestClient

from app.main import app


def test_shopping_list_flow(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "board.db"))
    with TestClient(app) as c:
        url = "/api/lists/shopping/items"
        assert c.get(url).json() == []
        milk = c.post(url, json={"text": "  Milk   2%  "}).json()
        assert (milk["text"], milk["done"], milk["added_by"]) == ("Milk 2%", False, "screen")
        eggs = c.post(url, json={"text": "Eggs"}).json()

        # Checked items sink below open ones.
        assert c.patch(f"/api/lists/items/{milk['id']}", json={"done": True}).status_code == 200
        assert [i["text"] for i in c.get(url).json()] == ["Eggs", "Milk 2%"]

        # Unchecking brings it back up, in the order it was added.
        c.patch(f"/api/lists/items/{milk['id']}", json={"done": False})
        assert [i["text"] for i in c.get(url).json()] == ["Milk 2%", "Eggs"]

        c.patch(f"/api/lists/items/{eggs['id']}", json={"done": True})
        assert c.post("/api/lists/shopping/clear-done").json() == {"removed": 1}
        assert [i["text"] for i in c.get(url).json()] == ["Milk 2%"]

        # Swipe-to-delete removes one item, checked or not.
        assert c.delete(f"/api/lists/items/{milk['id']}").status_code == 204
        assert c.get(url).json() == []
        assert c.delete(f"/api/lists/items/{milk['id']}").status_code == 404


def test_rejects_bad_input(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "board.db"))
    with TestClient(app) as c:
        url = "/api/lists/shopping/items"
        assert c.post(url, json={"text": "   "}).status_code == 422
        assert c.post(url, json={"text": "x" * 81}).status_code == 422
        assert c.get("/api/lists/groceries/items").status_code == 404
        assert c.patch("/api/lists/items/999", json={"done": True}).status_code == 404
        assert c.get("/api/lists/todo/items").json() == []  # the other seeded lists exist
