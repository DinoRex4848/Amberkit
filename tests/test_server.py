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
    assert data["project"]["sources"] == []  # nothing open yet
    assert data["queue"] == [] and data["models"]["models"] == []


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


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="needs FFmpeg")
def test_encode_job_end_to_end(tmp_path):
    """Open a folder, check, start a job without layers, and get a verified output."""
    import shutil
    import subprocess
    import time

    videos = tmp_path / "videos"
    videos.mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=24:duration=2",
                    "-f", "lavfi", "-i", "sine=duration=2", "-c:v", "ffv1", "-c:a", "flac", "-shortest",
                    str(videos / "Clip 1.mkv")], check=True)
    c = TestClient(create_app(TOKEN, web_dir=tmp_path / "noweb"), base_url="http://127.0.0.1:1")
    proj = c.post("/api/project/open", json={"folder": str(videos)}, headers=HDR).json()["project"]
    assert [s["name"] for s in proj["sources"]] == ["Clip 1.mkv"]
    recipe = proj["groups"][0]["recipe"]
    recipe["video"]["enabled"] = False
    recipe["encode"]["simple"] = {**recipe["encode"]["simple"], "encoder": "ffv1", "depth": 8}
    body = {"sources": ["s1"], "recipe": recipe}
    check = c.post("/api/queue/check", json=body, headers=HDR).json()
    assert check["errors"] == [] and check["existing"] == [] and check["engines"] == []
    started = c.post("/api/queue/start", json=body, headers=HDR).json()
    assert started["queued"] == 1
    deadline = time.time() + 60
    while time.time() < deadline:
        job = c.get("/api/bootstrap", headers=HDR).json()["queue"][0]
        if job["state"] not in ("queued", "running"):
            break
        time.sleep(0.2)
    assert job["state"] == "done", (job, c.get(f"/api/queue/{job['id']}", headers=HDR).json()["log"])
    out = videos / "Amberkit" / "Clip 1.mkv"
    assert out.is_file() and not (videos / "Amberkit" / "Clip 1.partial.mkv").exists()
    details = c.get(f"/api/queue/{job['id']}", headers=HDR).json()
    assert "ffv1" in details["commands"]
    # Starting again finds the existing output.
    assert c.post("/api/queue/check", json=body, headers=HDR).json()["existing"] == ["Clip 1.mkv"]
    shutil.rmtree(videos)


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="needs FFmpeg")
def test_two_files_with_the_same_output_name_are_refused(tmp_path):
    import subprocess

    videos = tmp_path / "v"
    videos.mkdir()
    for n in (1, 2):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=1:duration=1",
                        "-c:v", "ffv1", str(videos / f"C{n}.mkv")], check=True)
    c = TestClient(create_app(TOKEN, web_dir=tmp_path / "noweb"), base_url="http://127.0.0.1:1")
    proj = c.post("/api/project/open", json={"folder": str(videos)}, headers=HDR).json()["project"]
    recipe = proj["groups"][0]["recipe"]
    recipe["video"]["enabled"] = False
    ids = [s["id"] for s in proj["sources"]]
    names = {ids[0]: {"name": "Same"}, ids[1]: {"name": "Same", "title": "T"}}
    check = c.post("/api/queue/check", json={"sources": ids, "recipe": recipe, "names": names}, headers=HDR).json()
    assert any("same as" in e["message"] for e in check["errors"])
