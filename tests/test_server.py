import pytest
from fastapi.testclient import TestClient

from amberkit.server.app import create_app

TOKEN = "test-token"
HDR = {"x-amberkit-token": TOKEN}


class FakeShell:
    def __init__(self):
        self.revealed = []

    def pick_folder(self, title, start):
        return "/picked/folder"

    def reveal(self, path):
        self.revealed.append(path)


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(TOKEN, web_dir=tmp_path / "noweb"), base_url="http://127.0.0.1:8765")


def test_api_needs_token(client):
    assert client.get("/api/bootstrap").status_code == 401
    assert client.get("/api/bootstrap", headers={"x-amberkit-token": "wrong"}).status_code == 401


def test_foreign_host_refused(client):
    r = client.get("/api/bootstrap", headers={**HDR, "host": "evil.example:8765"})
    assert r.status_code == 403


def test_bootstrap(client):
    data = client.get("/api/bootstrap", headers=HDR).json()
    assert data["themes"]["themes"][0]["id"] == "amber"
    assert data["settings"]["values"]["appearance.theme"] == "amber"
    assert data["shell"]["native"] is False
    assert len(data["project"]["sources"]) == 8
    assert {s["layout"] for s in data["project"]["sources"]} == {l["id"] for l in data["project"]["layouts"]}


def test_settings_roundtrip(client):
    r = client.put("/api/settings", json={"changes": {"appearance.theme": "dino"}}, headers=HDR)
    assert r.status_code == 200 and r.json()["values"]["appearance.theme"] == "dino"
    r = client.put("/api/settings", json={"changes": {"appearance.theme": "nope"}}, headers=HDR)
    assert r.status_code == 400 and "nope" in r.json()["detail"]
    r = client.post("/api/settings/reset", json={"category": "appearance"}, headers=HDR)
    assert r.json()["values"]["appearance.theme"] == "amber"


def test_pick_folder_needs_window(client):
    assert client.post("/api/shell/pick-folder", json={}, headers=HDR).status_code == 501


def test_shell_hooks(tmp_path):
    shell = FakeShell()
    c = TestClient(create_app(TOKEN, web_dir=tmp_path, shell=shell), base_url="http://127.0.0.1:1")
    assert c.post("/api/shell/pick-folder", json={}, headers=HDR).json() == {"path": "/picked/folder"}
    assert c.post("/api/shell/reveal", json={"target": "themes"}, headers=HDR).json()["opened"] is True
    assert shell.revealed and shell.revealed[0].is_dir()


def test_websocket(client):
    with client.websocket_connect(f"/ws?token={TOKEN}", headers={"host": "127.0.0.1:8765"}) as ws:
        assert ws.receive_json()["type"] == "hello"


def test_websocket_wrong_token(client):
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws?token=wrong", headers={"host": "127.0.0.1:8765"}) as ws:
            ws.receive_json()


def test_not_built_page(client):
    r = client.get("/")
    assert r.status_code == 200 and "npm run build" in r.text


def test_window_request_filter():
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    from amberkit.shell.window import same_origin

    origin = "http://127.0.0.1:5000"
    assert same_origin("http://127.0.0.1:5000/assets/x.js", origin)
    assert same_origin("ws://127.0.0.1:5000/ws?token=x", origin)  # progress channel
    assert not same_origin("http://127.0.0.1:5001/", origin)
    assert not same_origin("https://example.com/", origin)
    assert not same_origin("http://user@127.0.0.1:5000/", origin)


def test_new_theme_endpoint(client):
    r = client.post("/api/themes/new", json={"base": "dino"}, headers=HDR)
    assert r.status_code == 200
    data = r.json()
    assert data["created"]["id"] == "dino-copy"
    assert "dino-copy" in [t["id"] for t in data["themes"]]
    # The new theme can be chosen straight away.
    r = client.put("/api/settings", json={"changes": {"appearance.theme": "dino-copy"}}, headers=HDR)
    assert r.status_code == 200


def test_encode_endpoints(client):
    r = client.post("/api/encode/simple", json={"settings": {"encoder": "av1", "rate": "quality", "quality": 18,
                                                             "preset": "6", "depth": 10, "keep_hdr": True}}, headers=HDR)
    data = r.json()
    assert data["ok"] and data["text"].startswith("-c:v libsvtav1 -crf 18")
    assert data["title"] == "AV1 · 10-bit"
    r = client.post("/api/encode/simple", json={"settings": {"encoder": "av1", "quality": 500}}, headers=HDR)
    assert r.json()["ok"] is False
    r = client.post("/api/encode/check", json={"args": "-c:v libx265 -c:a aac"}, headers=HDR)
    assert r.json()["ok"] is False and r.json()["problems"][0]["token"] == "-c:a"
    assert client.get("/api/bootstrap", headers=HDR).json()["encoders"][0]["id"] == "av1"
