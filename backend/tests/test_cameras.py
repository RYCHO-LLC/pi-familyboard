from app import cameras


def test_camera_list_from_env(monkeypatch):
    monkeypatch.setenv("WYZE_CAMERAS", " Front Door ,Backyard,, Garage  Side,E,F")
    assert cameras.cameras() == [{"name": "Front Door", "id": "front_door"}, {"name": "Backyard", "id": "backyard"},
                                 {"name": "Garage  Side", "id": "garage_side"}, {"name": "E", "id": "e"}]


def test_only_our_cameras_reach_the_bridge(monkeypatch):
    monkeypatch.setenv("WYZE_CAMERAS", "Front Door")
    sent = []

    def fake_urlopen(req, timeout):
        sent.append(req)
        return type("R", (), {"__enter__": lambda s: s, "__exit__": lambda *a: None, "read": lambda s: b"v=0 answer"})()
    monkeypatch.setattr(cameras.urllib.request, "urlopen", fake_urlopen)
    assert cameras.answer("front_door", "v=0 offer") == "v=0 answer"
    assert sent[0].full_url == "http://127.0.0.1:1984/api/webrtc?src=front_door" and sent[0].data == b"v=0 offer"
    assert cameras.answer("../api/config", "x") is None and len(sent) == 1
