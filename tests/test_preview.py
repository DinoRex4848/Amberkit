"""The preview (frames from the preview worker), background indexing, and trims."""
import json
import shutil
import subprocess
import time
from fractions import Fraction
from pathlib import Path

import pytest

from amberkit.core import filters, indexer, pipeline, project, recipes
from amberkit.core.preview import FrameCache

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")


def media(**kw):
    from amberkit.core.probe import MediaInfo

    base = dict(path=Path("/v/E01.mkv"), width=1920, height=1080, fps=Fraction(24), frames=240, duration=10.0,
                pix_fmt="yuv420p", codec="h264", color_space="bt709", color_primaries="bt709",
                color_transfer="bt709", color_range="tv", hdr="", chapters=2)
    return MediaInfo(**{**base, **kw})


def plan(recipe, info=None, **kw):
    from amberkit.core.models import Model

    model = Model(id="m", name="M", path=Path("/m.onnx"), scale=2, graph_precision="fp32", fp32_islands="")
    return pipeline.plan_job(Path("/v/E01.mkv"), info or media(), recipe, {}, ffmpeg=Path("/bin/ffmpeg"),
                             find_model=lambda i: model, engine_path=lambda *a: None, **kw)


# ---------------------------------------------------------------- trims in job plans


def test_a_trim_cuts_every_input_at_the_same_place():
    r = recipes.load("shrink-av1")
    p = plan(r, trim=(48, 95))
    cmd = p.ffmpeg
    assert cmd.count("-ss") == 3 and cmd.count("-to") == 3  # video, audio, subtitles and chapters
    assert cmd[cmd.index("-ss") + 1] == "2.000000" and cmd[cmd.index("-to") + 1] == "4.000000"
    assert (p.frames, p.duration) == (48, 2.0) and p.keeps["chapters"] == -1


def test_a_trim_in_a_vapoursynth_job_slices_the_clip():
    r = recipes.load("light-denoise")
    p = plan(r, trim=(10, 19), plugins={"knlm"})
    assert "clip = clip[10:20]" in p.script and p.frames == 10
    assert "-itsoffset" not in p.ffmpeg and p.ffmpeg.count("-ss") == 2  # the two source inputs


def test_a_whole_file_trim_is_no_trim():
    p = plan(recipes.load("shrink-av1"), trim=(0, 239))
    assert "-ss" not in p.ffmpeg and p.duration is None


def test_a_copied_video_trim_warns_about_keyframes():
    p = plan(recipes.load("remux-languages"), trim=(30, 60))
    assert any("keyframe" in w.message for w in p.problems)


def test_trims_are_kept_in_the_project_file():
    src = project.SourceFile("s1", Path("/v/E01.mkv"), media(), trim=[5, 50])
    p = project.Project(name="v", folder=Path("/v"), sources=[src])
    state = project.state_of(p, recipes.compact)
    assert state["files"]["E01.mkv"]["trim"] == [5, 50]
    src.trim = None
    project.apply_state(p, state, recipes.normalize)
    assert src.trim == [5, 50]
    assert project.trim_of([9, 3]) is None and project.trim_of("x") is None and project.trim_of([0, 0]) == [0, 0]


# ---------------------------------------------------------------- preview pieces


def test_the_preview_plan_stands_in_for_a_missing_engine():
    r = recipes.load("upscale-finish")
    r["video"]["layers"][0]["model"] = "m"
    p = plan(r, preview=True)
    assert p.stand_ins == ["M at 1920×1080"] and not p.engines and not p.errors
    body = "\n".join(p.script_layers)
    assert "model(" not in body and "width=rgb.width * 2" in body
    assert p.display_lines[-1].startswith("clip = core.resize.Bicubic(clip, format=vs.RGB24")


def test_the_frame_cache_keeps_to_its_size():
    cache = FrameCache(limit=10)
    for n in range(4):
        cache.put((n,), {"frames": {"source": {"data": b"1234"}}})
    assert cache.get((0,)) is None and cache.get((3,)) is not None


def test_index_file_is_found_where_bestsource_puts_it(tmp_path):
    video = tmp_path / "Show" / "E01.mkv"
    video.parent.mkdir()
    video.write_bytes(b"x")
    cache = tmp_path / "index"
    assert indexer.index_file(video, 0, cache) is None
    expected = cache.joinpath(*[p.replace(":", "") for p in video.absolute().parts[1:-1]], "E01.mkv.0.bsindex")
    expected.parent.mkdir(parents=True)
    expected.write_bytes(b"i")
    assert indexer.index_file(video, 0, cache) == expected
    assert indexer.index_file(video, 1, cache) is None  # another stream


# ---------------------------------------------------------------- for real


def _clip(path: Path, seconds: int = 4, rate: int = 12) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc=size=320x240:rate={rate}:duration={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:v", "ffv1", "-c:a", "flac",
                    str(path)], check=True)


@needs_ffmpeg
def test_preview_frames_and_indexing(tmp_path):
    pytest.importorskip("vapoursynth")
    from amberkit.core.session import Session
    from amberkit.core.settings import SettingsStore

    _clip(tmp_path / "v" / "A.mkv")
    session = Session(SettingsStore())
    session.queue._stopping = True
    try:
        proj = session.open_folder(tmp_path / "v")
        sid = proj["sources"][0]["id"]
        recipe = recipes.load("light-denoise")
        recipe["video"]["layers"] = [{**filters.custom_layer(), "id": "x", "code": "clip = clip.std.Invert()"}]
        got = session.preview_frame(sid, 20, recipe)
        assert set(got["frames"]) == {"source", "result"} and got["total"] == 48
        src, res = got["frames"]["source"], got["frames"]["result"]
        assert (src["width"], src["height"], len(src["data"])) == (320, 240, 320 * 240 * 3)
        assert src["data"] != res["data"]  # inverted
        # A mistake in a layer: the source is still shown, with the problem.
        broken = {**recipe, "video": {**recipe["video"], "layers": [{**filters.custom_layer(), "id": "x",
                                                                      "title": "Mine", "code": "clip = nope"}]}}
        bad = session.preview_frame(sid, 20, broken)
        assert "Mine" in bad["message"] and "nope" in bad["message"] and "source" in bad["frames"]
        # Indexing finishes in the background, and then frames are exact.
        deadline = time.time() + 60
        while not session.indexer.ready(sid) and time.time() < deadline:
            time.sleep(0.2)
        assert session.indexer.ready(sid)
        exact = session.preview_frame(sid, 20, recipe)
        assert not exact["approx"]
        assert session.project_dict()["sources"][0]["index"] == 100
    finally:
        session.close()


@needs_ffmpeg
def test_a_trimmed_job_for_real(tmp_path):
    pytest.importorskip("vapoursynth")
    from fastapi.testclient import TestClient

    from amberkit.server.app import create_app

    _clip(tmp_path / "v" / "Clip.mkv", seconds=4)
    hdr = {"x-amberkit-token": "t"}
    c = TestClient(create_app("t", web_dir=tmp_path / "noweb"), base_url="http://127.0.0.1:1")
    proj = c.post("/api/project/open", json={"folder": str(tmp_path / "v")}, headers=hdr).json()["project"]
    recipe = proj["groups"][0]["recipe"]
    recipe["video"]["layers"] = [{**filters.custom_layer(), "id": "x", "code": "clip = clip.std.Invert()"}]
    recipe["encode"]["simple"] = {**recipe["encode"]["simple"], "encoder": "ffv1", "depth": 8}
    body = {"sources": ["s1"], "recipe": recipe, "names": {"s1": {"trim": [12, 35]}}}
    assert c.post("/api/queue/check", json=body, headers=hdr).json()["errors"] == []
    # The preview endpoint sends the pictures and says what they are.
    frame = c.post("/api/preview/frame", json={"source": "s1", "frame": 5, "recipe": recipe}, headers=hdr)
    meta = json.loads(frame.headers["x-amberkit-preview"])
    assert [p["name"] for p in meta["pictures"]] == ["source", "result"]
    assert len(frame.content) == sum(p["length"] for p in meta["pictures"]) == 2 * 320 * 240 * 3
    assert c.post("/api/queue/start", json=body, headers=hdr).json()["queued"] == 1
    deadline = time.time() + 90
    while time.time() < deadline:
        job = c.get("/api/bootstrap", headers=hdr).json()["queue"][0]
        if job["state"] not in ("queued", "running"):
            break
        time.sleep(0.3)
    assert job["state"] == "done", c.get(f"/api/queue/{job['id']}", headers=hdr).json()["log"]
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration:format=duration",
                          "-of", "json", job["output"]], capture_output=True, text=True).stdout
    data = json.loads(out)
    assert abs(float(data["format"]["duration"]) - 2.0) < 0.15  # frames 12–35 at 12 fps
    assert [s["codec_type"] for s in data["streams"]] == ["video", "audio"]


@needs_ffmpeg
def test_a_copied_video_trim_passes_its_check(tmp_path):
    """Copying the video starts at the keyframe before the trim, so the output is longer than the trim;
    the check after the job allows for exactly that."""
    from fastapi.testclient import TestClient

    from amberkit.server.app import create_app

    src = tmp_path / "v" / "Long.mkv"
    src.parent.mkdir(parents=True)
    # A keyframe every 5 seconds (12 fps): the trim from 6.7 s starts copying at 5 s.
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=12:duration=12",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=12", "-c:v", "mpeg4", "-g", "60",
                    "-c:a", "flac", str(src)], check=True)
    hdr = {"x-amberkit-token": "t"}
    c = TestClient(create_app("t", web_dir=tmp_path / "noweb"), base_url="http://127.0.0.1:1")
    proj = c.post("/api/project/open", json={"folder": str(src.parent)}, headers=hdr).json()["project"]
    recipe = proj["groups"][0]["recipe"]
    recipe["video"]["layers"] = []
    recipe["encode"]["enabled"] = False
    body = {"sources": ["s1"], "recipe": recipe, "names": {"s1": {"trim": [80, 119]}}}
    check = c.post("/api/queue/check", json=body, headers=hdr).json()
    assert check["errors"] == [] and any("keyframe" in w for w in check["warnings"])
    assert c.post("/api/queue/start", json=body, headers=hdr).json()["queued"] == 1
    deadline = time.time() + 60
    while time.time() < deadline:
        job = c.get("/api/bootstrap", headers=hdr).json()["queue"][0]
        if job["state"] not in ("queued", "running"):
            break
        time.sleep(0.3)
    assert job["state"] == "done", c.get(f"/api/queue/{job['id']}", headers=hdr).json()["log"]


def test_the_preview_uses_one_model_session():
    r = recipes.load("upscale-finish")
    r["video"]["layers"][0]["model"] = "m"
    from amberkit.core.models import Model

    model = Model(id="m", name="M", path=Path("/m.onnx"), scale=2, graph_precision="fp32", fp32_islands="")
    p = pipeline.plan_job(Path("/v/E01.mkv"), media(), r, {}, ffmpeg=Path("/bin/ffmpeg"), find_model=lambda i: model,
                          engine_path=lambda *a: Path("/e.engine"), preview=True)
    assert "model(rgb, '/e.engine', sessions=1)" in p.script


def test_a_gpu_job_frees_the_preview_first(tmp_path):
    from amberkit.core.session import Session
    from amberkit.core.settings import SettingsStore

    session = Session(SettingsStore())
    try:
        assert session.queue.before_gpu == session.preview_worker.stop
        freed = []
        session.queue.before_gpu = lambda: freed.append(True)
        session.queue._stopping = True
        job = session.queue._jobs  # an engine job that fails at once still asks first
        from amberkit.core.queue import Job

        engine = Job(id="j1", kind="engine", name="x", state="running")
        job.append(engine)
        assert session.queue.running_gpu()
        try:
            session.queue._run_job(engine)
        except Exception:
            pass
        assert freed == [True]
    finally:
        session.close()


@needs_ffmpeg
def test_preview_encode_shows_the_encoded_frame(tmp_path):
    pytest.importorskip("vapoursynth")
    from amberkit.core.session import Session
    from amberkit.core.settings import SettingsStore

    _clip(tmp_path / "v" / "A.mkv")
    session = Session(SettingsStore())
    session.queue._stopping = True
    try:
        proj = session.open_folder(tmp_path / "v")
        sid = proj["sources"][0]["id"]
        recipe = recipes.load("shrink-av1")
        recipe["encode"]["simple"] = {**recipe["encode"]["simple"], "encoder": "ffv1", "depth": 8}
        got = session.preview_frame(sid, 20, recipe, encode=True)
        assert set(got["frames"]) == {"result", "encoded"}, got["message"]
        enc = got["frames"]["encoded"]
        assert (enc["width"], enc["height"], len(enc["data"])) == (320, 240, 320 * 240 * 3)
        assert got["encodeStats"]["kbps"] > 0 and got["encodeStats"]["estimate"] > 0
        # Encode off: nothing to encode, so nothing extra is sent.
        recipe["encode"]["enabled"] = False
        off = session.preview_frame(sid, 20, recipe, encode=True)
        assert "encoded" not in off["frames"] and off["encodeStats"] is None
    finally:
        session.close()


def test_names_typed_in_a_part_that_is_off_are_mentioned():
    r = recipes.load("shrink-av1")
    r["tracks"]["enabled"] = False
    p = plan(r, name="My name", title="My title", drop={"a1"})
    warnings = [w.message for w in p.problems if w.level == "warn"]
    assert any("names and titles typed there are not used" in w for w in warnings)
    assert any("unticked there are kept" in w for w in warnings)
    assert p.output.name == "E01.mkv"
    r["tracks"]["enabled"] = True
    r["tracks"]["items"][1]["enabled"] = False
    p = plan(r, name="My name")
    assert any(w.message.startswith("The Episode names card") for w in p.problems)
    r["tracks"]["items"][1]["enabled"] = True
    assert plan(r, name="My name").output.name == "My name.mkv"
