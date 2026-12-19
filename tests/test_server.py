import pytest
from fastapi.testclient import TestClient

from amberkit.server.app import create_app

TOKEN = "test-token"
HDR = {"x-amberkit-token": TOKEN}


class FakeShell:
    def __init__(self):
        self.revealed = []
        self.copied_images = []
        self.notifications = []

    def pick_folder(self, title, start):
        return "/picked/folder"

    def reveal(self, path):
        self.revealed.append(path)

    def copy_image(self, data, path):
        self.copied_images.append((data, path))

    def notify(self, title, text):
        self.notifications.append((title, text))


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
    c.app.state.session._queue_finished({"done": 1})
    assert shell.notifications == [("Amberkit: the queue has finished", "1 done.")]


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
    stats = details["performance"]
    assert stats["final"] and stats["history"] and stats["average"] > 0
    assert stats["overall"] == job["fps"] and "vsFps" not in stats and "limit" not in stats
    # Starting again finds the existing output, and that it is up to date (its fingerprint matches).
    again = c.post("/api/queue/check", json=body, headers=HDR).json()
    assert again["existing"] == [] and [k["route"] for k in again["kept"]] == ["done"]
    # With other encoder settings, it has to be made again: that is asked about.
    body["recipe"]["encode"]["simple"]["depth"] = 10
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


def _clips(folder, names, audio=False, seconds=1):
    import subprocess

    folder.mkdir()
    for name in names:
        extra = ["-f", "lavfi", "-i", f"sine=duration={seconds}", "-c:a", "flac"] if audio else []
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc=size=64x64:rate=4:duration={seconds}",
                        *extra, "-c:v", "ffv1", str(folder / name)], check=True)


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="needs FFmpeg")
def test_queued_outputs_and_sources_are_not_queued_twice(tmp_path):
    """Found in review: a second Start could write the same output, or queue a file again after a rescan."""
    from amberkit.core.session import Session
    from amberkit.core.settings import SettingsStore

    _clips(tmp_path / "v", ["A.mkv", "B.mkv"])
    session = Session(SettingsStore())
    session.queue._thread = None  # inspect the queue without running it
    with session.queue._lock:
        session.queue._stopping = True
        session.queue._wake.notify_all()
    proj = session.open_folder(tmp_path / "v")
    recipe = proj["groups"][0]["recipe"]
    recipe["video"]["enabled"] = False
    a, b = (s["id"] for s in proj["sources"])
    assert session.start([a], recipe, names={a: {"name": "Same"}})["queued"] == 1
    check = session.check([b], recipe, names={b: {"name": "Same"}})
    assert any("already writes Same.mkv" in e["message"] for e in check["errors"])
    assert session.start([b], recipe, names={b: {"name": "Same"}})["queued"] == 0
    # Rescanning gives the files new ids; A is still recognized as queued.
    again = session.open_folder(tmp_path / "v")
    new_a = next(s["id"] for s in again["sources"] if s["name"] == "A.mkv")
    assert new_a != a
    assert session.check([new_a], recipe)["errors"][0]["message"] == "Already in the queue."
    # Malformed names are ignored rather than failing.
    assert session.check([new_a], recipe, names={new_a: "oops"})["jobs"] == 1


@pytest.mark.skipif(not __import__("shutil").which("ffprobe"), reason="needs FFmpeg")
def test_audio_running_past_the_video_is_not_stored_ahead(tmp_path):
    import shutil
    import subprocess

    from pathlib import Path

    from amberkit.core.probe import audio_lead

    out = tmp_path / "long audio.mkv"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=24:duration=2",
                    "-f", "lavfi", "-i", "sine=duration=8", "-c:v", "ffv1", "-c:a", "flac", str(out)], check=True)
    assert audio_lead(out, Path(shutil.which("ffprobe"))) < 1.0


def test_failed_engine_build_reports_the_jobs_behind_it():
    from amberkit.core.queue import Job, Queue

    events = []
    q = Queue.__new__(Queue)
    q._emit, q._jobs = events.append, []
    import threading
    from collections import deque

    q._lock, q._log, q.paused, q._ended = threading.RLock(), deque(), False, []
    q._jobs = [Job(id="j1", kind="engine", name="E", state="failed"),
               Job(id="j2", kind="video", name="V", depends=["j1"])]
    assert q._next() is None
    assert q._jobs[1].state == "failed"
    assert any(e["type"] == "queue" and e["queue"][1]["state"] == "failed" for e in events)


def test_unknown_job_is_404(client):
    assert client.post("/api/queue/cancel", json={"job": "j99"}, headers=HDR).status_code == 404


def test_websocket_sends_the_queue_on_connect(client):
    with client.websocket_connect(f"/ws?token={TOKEN}", headers={"host": "127.0.0.1:8765"}) as ws:
        assert ws.receive_json()["type"] == "hello"
        assert ws.receive_json() == {"type": "queue", "queue": [], "paused": False}


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="needs FFmpeg")
def test_unchecked_subtitles_are_left_out_end_to_end(tmp_path):
    import subprocess
    import time

    videos = tmp_path / "v"
    videos.mkdir()
    srt = tmp_path / "s.srt"
    srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nHello\n", encoding="utf-8")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=8:duration=2",
                    "-f", "lavfi", "-i", "sine=duration=2", "-i", str(srt), "-map", "0", "-map", "1", "-map", "2",
                    "-c:v", "ffv1", "-c:a", "flac", "-c:s", "ass", str(videos / "E.mkv")], check=True)
    c = TestClient(create_app(TOKEN, web_dir=tmp_path / "noweb"), base_url="http://127.0.0.1:1")
    proj = c.post("/api/project/open", json={"folder": str(videos)}, headers=HDR).json()["project"]
    assert [t["id"] for t in proj["layouts"][0]["tracks"]] == ["a1", "s1"]
    recipe = proj["groups"][0]["recipe"]
    recipe["video"]["enabled"] = False
    recipe["encode"]["enabled"] = False
    body = {"sources": ["s1"], "recipe": recipe, "names": {"s1": {"drop": ["s1"]}}}
    assert c.post("/api/queue/start", json=body, headers=HDR).json()["queued"] == 1
    deadline = time.time() + 60
    while time.time() < deadline:
        job = c.get("/api/bootstrap", headers=HDR).json()["queue"][0]
        if job["state"] not in ("queued", "running"):
            break
        time.sleep(0.2)
    assert job["state"] == "done", c.get(f"/api/queue/{job['id']}", headers=HDR).json()["log"]
    kinds = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0",
                            job["output"]], capture_output=True, text=True).stdout.split()
    assert kinds == ["video", "audio"]


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="needs FFmpeg")
def test_keep_hdr_into_mp4_end_to_end(tmp_path):
    """An HDR10 source with ASS subtitles, encoded to AV1 in MP4: the mastering metadata arrives, the
    subtitles become MP4 text, the output passes its check."""
    import json
    import subprocess
    import time

    videos = tmp_path / "v"
    videos.mkdir()
    ass = tmp_path / "s.ass"
    ass.write_text("[Script Info]\nScriptType: v4.00+\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize\n"
                   "Style: Default,Arial,20\n\n[Events]\nFormat: Layer, Start, End, Style, Text\n"
                   "Dialogue: 0,0:00:00.00,0:00:01.00,Default,Hello\n", encoding="utf-8")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=12:duration=1",
                    "-i", str(ass), "-map", "0", "-map", "1",
                    "-vf", "format=yuv420p10le,setparams=color_primaries=bt2020:color_trc=smpte2084:colorspace=bt2020nc",
                    "-c:v", "libx265", "-x265-params", "log-level=error:hdr10=1:repeat-headers=1:"
                    "master-display=G(13250,34500)B(7500,3000)R(34000,16000)WP(15635,16450)L(10000000,50):max-cll=1000,400",
                    "-c:s", "ass", str(videos / "HDR.mkv")], check=True)
    c = TestClient(create_app(TOKEN, web_dir=tmp_path / "noweb"), base_url="http://127.0.0.1:1")
    proj = c.post("/api/project/open", json={"folder": str(videos)}, headers=HDR).json()["project"]
    assert proj["sources"][0]["badges"] == ["HDR10"]
    recipe = proj["groups"][0]["recipe"]
    recipe["video"]["enabled"] = False
    recipe["encode"]["simple"] = {**recipe["encode"]["simple"], "encoder": "av1", "preset": "12", "quality": 50,
                                  "depth": 10, "keep_hdr": True}
    recipe["output"]["container"] = "MP4"
    body = {"sources": ["s1"], "recipe": recipe}
    check = c.post("/api/queue/check", json=body, headers=HDR).json()
    assert check["errors"] == [] and any("styling" in w for w in check["warnings"])
    assert not any("mastering" in w for w in check["warnings"])
    assert c.post("/api/queue/start", json=body, headers=HDR).json()["queued"] == 1
    deadline = time.time() + 90
    while time.time() < deadline:
        job = c.get("/api/bootstrap", headers=HDR).json()["queue"][0]
        if job["state"] not in ("queued", "running"):
            break
        time.sleep(0.3)
    assert job["state"] == "done", c.get(f"/api/queue/{job['id']}", headers=HDR).json()["log"]
    assert job["output"].endswith("HDR.mp4")
    streams = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", job["output"]],
                                        capture_output=True, text=True).stdout)["streams"]
    assert [(s["codec_type"], s["codec_name"]) for s in streams] == [("video", "av1"), ("subtitle", "mov_text")]
    assert streams[0]["color_transfer"] == "smpte2084"
    frame = json.loads(subprocess.run(["ffprobe", "-v", "error", "-read_intervals", "%+#1", "-select_streams", "v",
                                       "-show_frames", "-of", "json", job["output"]],
                                      capture_output=True, text=True).stdout)["frames"][0]
    kinds = {d["side_data_type"]: d for d in frame.get("side_data_list", [])}
    from fractions import Fraction

    assert Fraction(kinds["Mastering display metadata"]["max_luminance"]) == 1000
    assert kinds["Content light level metadata"]["max_content"] == 1000


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="needs FFmpeg")
def test_command_preview(tmp_path):
    import subprocess

    videos = tmp_path / "v"
    videos.mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=4:duration=1",
                    "-c:v", "ffv1", str(videos / "A.mkv")], check=True)
    c = TestClient(create_app(TOKEN, web_dir=tmp_path / "noweb"), base_url="http://127.0.0.1:1")
    proj = c.post("/api/project/open", json={"folder": str(videos)}, headers=HDR).json()["project"]
    recipe = proj["groups"][0]["recipe"]
    recipe["video"]["enabled"] = False
    r = c.post("/api/queue/preview", json={"source": "s1", "recipe": recipe, "names": {"s1": {"name": "Pilot"}}},
               headers=HDR).json()
    assert r["route"] == "Encode → mux" and "libsvtav1" in r["commands"] and "Pilot.partial.mkv" in r["commands"]
    assert r["script"] == "" and c.get("/api/bootstrap", headers=HDR).json()["queue"] == []


def test_show_file_opens_a_models_folder_and_nothing_else(tmp_path):
    pytest.importorskip("onnx")
    from amberkit.core import paths
    from test_engines import tiny_model

    folder = paths.data_dir() / "models"
    folder.mkdir(parents=True, exist_ok=True)
    tiny_model(folder / "tiny.onnx")
    shell = FakeShell()
    c = TestClient(create_app(TOKEN, web_dir=tmp_path, shell=shell), base_url="http://127.0.0.1:1")
    r = c.post("/api/shell/show-file", json={"path": str(folder / "tiny.onnx")}, headers=HDR)
    assert r.json()["opened"] is True and shell.revealed[-1] == folder
    assert c.post("/api/shell/show-file", json={"path": str(tmp_path / "other.txt")}, headers=HDR).status_code == 400


def test_copy_image_endpoint(tmp_path):
    from pathlib import Path
    from amberkit.core.preview import PNG_MAGIC

    png = PNG_MAGIC + b"fake-png-payload"
    # Browser mode (no shell) returns 501.
    browser = TestClient(create_app(TOKEN, web_dir=tmp_path / "noweb"), base_url="http://127.0.0.1:1")
    r = browser.post("/api/shell/copy-image?name=test", content=png,
                     headers={**HDR, "content-type": "image/png"})
    assert r.status_code == 501

    shell = FakeShell()
    c = TestClient(create_app(TOKEN, web_dir=tmp_path, shell=shell), base_url="http://127.0.0.1:1")
    # Non-PNG body is refused with 400.
    bad = c.post("/api/shell/copy-image?name=test", content=b"jpeg?",
                 headers={**HDR, "content-type": "image/png"})
    assert bad.status_code == 400

    # Valid PNG with non-ASCII name saves to cache and calls the shell hook.
    ok = c.post("/api/shell/copy-image", params={"name": "日本語 - frame 42 - result"}, content=png,
                headers={**HDR, "content-type": "image/png"})
    assert ok.status_code == 200 and ok.json()["copied"] is True
    saved = Path(ok.json()["path"])
    assert saved.is_file() and saved.read_bytes() == png and "日本語" in saved.name
    assert shell.copied_images == [(png, saved)]


def test_the_countdown_to_sleep_can_be_canceled_from_the_window(client, monkeypatch):
    session = client.app.state.session
    monkeypatch.setattr(session.when_done, "_perform", lambda action: pytest.fail("Unexpected power action"))
    session.when_done.start("sleep", seconds=30)
    try:
        r = client.post("/api/queue/when-done/cancel", headers=HDR)
        assert r.status_code == 200 and r.json() == {"type": "when_done", "action": "", "at": 0}
        assert session.when_done.cancel() is False  # it is stopped already
    finally:
        session.when_done.cancel()


def test_close_after_large_project_save_rechecks_running_jobs(tmp_path, monkeypatch):
    from amberkit.core import project

    shell = FakeShell()
    closed = []
    shell.quit = lambda: closed.append(True)
    app = create_app(TOKEN, web_dir=tmp_path, shell=shell)
    session = app.state.session
    session.project = project.Project("Large", tmp_path, [
        project.SourceFile(f"s{i}", tmp_path / f"Episode {i}.mkv", None) for i in range(500)
    ])
    client = TestClient(app, base_url="http://127.0.0.1:1", headers=HDR)
    files = {s.id: {"name": "A" * 150, "ticked": False} for s in session.project.sources}
    files["s499"]["name"] = "Final change"
    try:
        result = client.post("/api/project/save", json={"groups": [], "files": files})
        assert result.json()["saved"]
        state = project.read_state(tmp_path / project.PROJECT_FILE)
        assert state["files"]["Episode 499.mkv"]["name"] == "Final change"
        assert len(state["files"]) == 500
        monkeypatch.setattr(session.queue, "snapshot", lambda: [{"state": "running"}])
        assert client.post("/api/shell/quit", json={"stopRunning": False}).json() == {"closing": False}
        assert not closed
        assert client.post("/api/shell/quit", json={"stopRunning": True}).json() == {"closing": True}
        assert closed == [True]
    finally:
        session.close()


def test_shortcut_preview_and_export(client):
    url = "/api/shortcuts/preview"
    client.put("/api/settings", json={"changes": {"keyboard.rescan": "Ctrl+R"}}, headers=HDR)
    exported = client.post("/api/shortcuts/export", headers=HDR).json()
    assert "Ctrl+R" in exported["text"]
    client.post("/api/settings/reset", json={"category": "keyboard"}, headers=HDR)
    changes = client.post(url, json=exported, headers=HDR).json()["changes"]
    assert changes["keyboard.rescan"] == "Ctrl+R"
    assert client.get("/api/bootstrap", headers=HDR).json()["settings"]["values"]["keyboard.rescan"] == "F5"
    conflict = client.post(url, json={"text": '[keyboard]\nrescan = "Ctrl+O"'}, headers=HDR)
    assert conflict.status_code == 400 and "Open folder" in conflict.json()["detail"]
    assert client.put("/api/settings", json={"changes": changes}, headers=HDR).status_code == 200


def test_shortcut_export_uses_native_picker(tmp_path):
    shell = FakeShell()
    saved = []
    shell.save_shortcuts = saved.append  # Canceled picker returns None.
    c = TestClient(create_app(TOKEN, web_dir=tmp_path, shell=shell), base_url="http://127.0.0.1:1")
    assert c.post("/api/shortcuts/export", headers=HDR).json() == {"path": None}
    assert saved[0].startswith("[keyboard]") and "Ctrl+O" in saved[0]


def test_move_waiting_job_by_id(client):
    from amberkit.core.queue import Job

    queue = client.app.state.session.queue
    queue.pause(True)
    with queue._lock:
        queue._jobs = [Job("a", "engine", "Build"), Job("b", "video", "Video", depends=["a"]),
                       Job("c", "encode_benchmark", "Benchmark")]

    def move(job, anchor, after=False):
        return client.post("/api/queue/move", json={"job": job, "anchor": anchor, "after": after}, headers=HDR)

    assert move("b", "a").status_code == 400
    assert move("gone", "a").status_code == 404
    assert [j["id"] for j in move("c", "a").json()["queue"]] == ["c", "a", "b"]
    assert [j["id"] for j in move("c", "b", True).json()["queue"]] == ["a", "b", "c"]
    queue.cancel("b")
    assert move("c", "b").status_code == 400
    assert queue.paused
