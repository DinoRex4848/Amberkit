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
    assert cmd[cmd.index("-ss") + 1] == "2.000000" and cmd[cmd.index("-to") + 1] == f"{4 - 0.5 / 24:.6f}"
    assert (p.frames, p.duration) == (48, 2.0) and p.keeps["chapters"] == -1


def test_a_trim_in_a_vapoursynth_job_slices_the_clip():
    r = recipes.load("light-denoise")
    p = plan(r, trim=(10, 19), plugins={"knlm"})
    assert "clip = clip[10:20]" in p.script and p.frames == 10
    assert "-itsoffset" not in p.ffmpeg and p.ffmpeg.count("-ss") == 2  # the two source inputs


def test_a_whole_file_trim_is_no_trim():
    p = plan(recipes.load("shrink-av1"), trim=(0, 239))
    assert "-ss" not in p.ffmpeg and p.duration is None


def test_a_copied_video_trim_starts_at_a_keyframe():
    asked = []

    def keyframe(path, stream, at):
        asked.append(at)
        return 0.5

    # Frames 30-59 at 24 fps: 1.25 s to 2.5 s; the copy starts at the keyframe at 0.5 s.
    p = plan(recipes.load("remux-languages"), media(b_frames=True), trim=(30, 59), keyframe=keyframe)
    assert asked == [1.25]
    # FFmpeg seeks a little before -ss with B-frames: from a keyframe that would be the one before it.
    assert p.ffmpeg[p.ffmpeg.index("-ss") + 1] == "1.250000"
    p2 = plan(recipes.load("remux-languages"), media(b_frames=True), trim=(13, 59), keyframe=lambda *a: 0.5)
    assert p2.ffmpeg[p2.ffmpeg.index("-ss") + 1] == f"{0.5 + 3 / 23 + 0.001:.6f}"  # 13/24 is just after 0.5
    assert any("0.8 seconds before" in w.message for w in p.problems)
    assert p.duration == pytest.approx(2.0)
    cmd = p.ffmpeg
    # Chapters come from a fourth input moved back by the keyframe's time, and stop at the end.
    assert cmd[cmd.index("-itsoffset") + 1] == "-0.500000" and cmd[cmd.index("-map_chapters") + 1] == "3"
    assert cmd[cmd.index("-t") + 1] == "2.000000" and "-copypriorss" not in cmd
    # A trim of the end only, or one starting on a keyframe, says nothing.
    p = plan(recipes.load("remux-languages"), trim=(0, 59), keyframe=lambda *a: 0.0)
    assert not any("keyframe" in w.message for w in p.problems)


def test_an_encoded_trim_cuts_the_copied_tracks_at_the_frame():
    p = plan(recipes.load("shrink-av1"), trim=(48, 95))
    cmd = p.ffmpeg
    assert cmd[cmd.index("-copypriorss") + 1] == "0"
    assert cmd[cmd.index("-t") + 1] == "2.000000" and "-frames:v" not in cmd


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


def test_preview_composes_actual_crop_offsets_across_resize_and_model():
    vs = pytest.importorskip("vapoursynth")
    from amberkit.core.worker import _about, _source_rect

    def measure(script):
        ns = {}
        exec(script, ns)
        return _about(ns["clip"])

    def layer(name, **values):
        return filters.layer_from(filters.store.find(name), values)

    r = recipes.load("light-denoise")
    r["video"]["layers"] = [
        {**layer("crop", top=32), "enabled": False},
        layer("crop", left=11, right=3, top=5, bottom=1),  # 4:2:0 rounds to 10, 2, 4, 0
        layer("resize", width=104, height=80),
        {"type": "model", "model": "m", "enabled": True},
        layer("crop", left=3, right=5, top=2, bottom=6),  # float 4:4:4, no rounding
    ]
    info = media(width=64, height=44)
    p = plan(r, info, preview=True, measure=measure)
    assert not p.errors and p.size == (200, 152)
    clip = vs.core.std.BlankClip(width=64, height=44, format=vs.YUV420P8)
    ns = {"vs": vs, "core": vs.core, "clip": clip, "original": clip}
    exec("\n".join(p.script_layers), ns)
    assert _source_rect(ns["_preview_crops"]) == pytest.approx((10.75 / 64, 4.5 / 44, 50 / 64, 38 / 44))
    assert "_preview_crops" not in plan(r, info, measure=measure).script
    assert _source_rect([(64, 44, 0, 0, 64, 44)]) is None


def test_the_frame_cache_keeps_to_its_size():
    cache = FrameCache(limit=10)
    for n in range(4):
        cache.put((n,), {"frames": {"source": {"data": b"1234"}}})
    assert cache.get((0,)) is None and cache.get((3,)) is not None


def test_save_clipboard_png_validates_cleans_and_prunes(tmp_path):
    from amberkit.core.preview import PNG_MAGIC, save_clipboard_png

    png = PNG_MAGIC + b"body"
    with pytest.raises(ValueError, match="PNG"):
        save_clipboard_png(b"not a png", "frame", folder=tmp_path)

    # Unsafe / reserved names stay inside the folder as safe .png files.
    saved = save_clipboard_png(png, "../../CON:bad?.png", folder=tmp_path)
    assert saved.parent == tmp_path and saved.suffix == ".png" and saved.read_bytes() == png
    assert ".." not in saved.name and ":" not in saved.name

    # Repeated copies in the same second never collide, and older files beyond ``keep`` are pruned.
    rapid = [save_clipboard_png(png, "Episode 01 - frame 5 - result", folder=tmp_path, keep=10) for _ in range(4)]
    assert len({p.name for p in rapid}) == 4
    save_clipboard_png(png, "Episode 01 - frame 5 - result", folder=tmp_path, keep=3)
    assert len(list(tmp_path.glob("*.png"))) == 3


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
    # A file of the same name in another folder of the same name is not this one.
    other = tmp_path / "WEB" / "Show" / "E01.mkv"
    other.parent.mkdir(parents=True)
    other.write_bytes(b"x")
    assert indexer.index_file(other, 0, cache) is None
    # The same path under another start (a drive letter kept another way) is.
    moved = cache / "C" / expected.relative_to(cache)
    moved.parent.mkdir(parents=True)
    moved.write_bytes(b"i")
    expected.unlink()
    assert indexer.index_file(video, 0, cache) == moved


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
def test_source_preview_uses_dcp_correction_once_before_crop(monkeypatch):
    pytest.importorskip("vapoursynth")
    from amberkit.core.session import Session
    from amberkit.core.settings import SettingsStore

    info = media(width=64, height=48, pix_fmt="xyz12le", color_space="unknown")
    session = Session(SettingsStore())
    try:
        session.project.sources = [project.SourceFile("s1", info.path, info)]
        monkeypatch.setattr(session.indexer, "ready", lambda sid: True)
        monkeypatch.setattr(pipeline, "source_line", lambda *args:
                            "clip = core.std.BlankClip(width=64, height=48, format=vs.RGB36, color=[1897, 1980, 1945])")
        recipe = recipes.load("light-denoise")
        crop = filters.layer_from(filters.store.find("crop"), {"left": 4, "right": 2})
        color = filters.store.find("preserve-colors")

        def render(correct, strength=100, color_only=False, enabled=True):
            layer = filters.layer_from(color, {"mode": "dcp", "correct_source": correct,
                                               "strength": strength, "color_only": color_only})
            recipe["video"]["layers"] = [{**layer, "enabled": enabled}, crop]
            got = session.preview_frame("s1", 0, recipe)
            assert not got["message"] and got["sourceRect"] == pytest.approx((4 / 64, 0, 58 / 64, 1))
            assert got["sourceCorrected"] is (correct and enabled and strength > 0)
            assert got["frames"]["source"]["width"] == 64 and got["frames"]["result"]["width"] == 58
            return got["frames"]["source"]["data"], got["frames"]["result"]["data"]

        base, result = render(False)
        corrected, same = render(True)
        assert result == same and base != corrected
        assert max(corrected[:3]) - min(corrected[:3]) <= 1
        assert list(corrected[:3]) == pytest.approx(list(result[:3]), abs=2)
        for strength, color_only in ((35, False), (100, True)):
            source, after = render(True, strength, color_only)
            assert source != corrected and source != base
            assert list(source[:3]) == pytest.approx(list(after[:3]), abs=2)
        assert render(True, strength=0)[0] == render(True, enabled=False)[0] == base
        assert render(False) == (base, result)
    finally:
        session.close()


@needs_ffmpeg
def test_preview_keeps_the_full_source_and_caches_the_crop_with_the_result(tmp_path):
    pytest.importorskip("vapoursynth")
    from amberkit.core.session import Session
    from amberkit.core.settings import SettingsStore

    _clip(tmp_path / "v" / "A.mkv")
    session = Session(SettingsStore())
    try:
        sid = session.open_folder(tmp_path / "v")["sources"][0]["id"]
        recipe = recipes.load("light-denoise")
        crop = filters.layer_from(filters.store.find("crop"), {"left": 18, "right": 4, "top": 4, "bottom": 12})
        recipe["video"]["layers"] = [crop]
        expected = (18 / 320, 4 / 240, 298 / 320, 224 / 240)
        for resolution, scale in (("full", 1), ("half", 2), ("quarter", 4)):
            session.store.update({"preview.resolution": resolution})
            for frame in (20, 21, 20):
                got = session.preview_frame(sid, frame, recipe)
                assert not got["message"] and got["sourceRect"] == pytest.approx(expected)
                src, result = got["frames"]["source"], got["frames"]["result"]
                assert (src["width"], src["height"]) == (320 // scale, 240 // scale)
                assert (result["width"], result["height"]) == (298 // scale, 224 // scale)
                assert got["resultSize"] == (298, 224)
        crop["enabled"] = False
        off = session.preview_frame(sid, 20, recipe)
        assert off["sourceRect"] is None and off["frames"]["source"] == off["frames"]["result"]
        crop["enabled"] = True
        recipe["video"]["layers"].append({**filters.custom_layer(), "code": "clip = nope"})
        bad = session.preview_frame(sid, 20, recipe)
        assert bad["message"] and bad["sourceRect"] is None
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


def _has_encoder(name: str) -> bool:
    out = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    return f" {name} " in out


def _run_job(c, hdr, body):
    assert c.post("/api/queue/start", json=body, headers=hdr).json()["queued"] == 1
    deadline = time.time() + 60
    while time.time() < deadline:
        jobs = c.get("/api/bootstrap", headers=hdr).json()["queue"]
        job = jobs[-1]
        if job["state"] not in ("queued", "running"):
            break
        time.sleep(0.3)
    assert job["state"] == "done", c.get(f"/api/queue/{job['id']}", headers=hdr).json()["log"]
    return job["output"]


def _streams(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,start_time:chapter=start_time",
                          "-count_packets", "-show_entries", "stream=nb_read_packets", "-of", "json", path],
                         capture_output=True, text=True).stdout
    return json.loads(out)


@needs_ffmpeg
def test_trims_of_a_file_with_b_frames_for_real(tmp_path):
    """Keyframes every 10 s and B-frames, like most H.264 and HEVC: the cases where FFmpeg's seeking is
    least obvious."""
    if not _has_encoder("libx264"):
        pytest.skip("needs FFmpeg with libx264")
    from fastapi.testclient import TestClient

    from amberkit.server.app import create_app

    src = tmp_path / "v" / "Long.mkv"
    src.parent.mkdir(parents=True)
    meta = tmp_path / "chapters.txt"
    meta.write_text(";FFMETADATA1\n" + "".join(f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={a}\nEND={b}\ntitle=C\n"
                                                for a, b in ((0, 8000), (8000, 16000), (16000, 30000))),
                    encoding="utf-8")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=24:duration=30",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=30", "-i", str(meta), "-map", "0", "-map", "1",
                    "-map_chapters", "2", "-c:v", "libx264", "-g", "240", "-keyint_min", "240", "-sc_threshold", "0",
                    "-bf", "3", "-c:a", "aac", str(src)], check=True)
    hdr = {"x-amberkit-token": "t"}
    c = TestClient(create_app("t", web_dir=tmp_path / "noweb"), base_url="http://127.0.0.1:1")
    proj = c.post("/api/project/open", json={"folder": str(src.parent)}, headers=hdr).json()["project"]
    recipe = proj["groups"][0]["recipe"]
    recipe["video"]["layers"] = []

    # Copied, with In on the keyframe at 10 s: it starts there, not at 0 s, and passes its check.
    recipe["encode"]["enabled"] = False
    body = {"sources": ["s1"], "recipe": recipe, "names": {"s1": {"trim": [240, 359]}}, "existing": "overwrite"}
    check = c.post("/api/queue/check", json=body, headers=hdr).json()
    assert check["errors"] == [] and not any("keyframe" in w for w in check["warnings"])
    data = _streams(_run_job(c, hdr, body))
    assert [round(float(ch["start_time"]), 2) for ch in data["chapters"]] == [0.0]  # 16 s is after the end

    # Copied, from 12.5 s: starts at the keyframe at 10 s, says so, and the chapter at 16 s is 6 s in.
    body["names"]["s1"]["trim"] = [300, 419]
    check = c.post("/api/queue/check", json=body, headers=hdr).json()
    assert any("2.5 seconds before" in w for w in check["warnings"])
    data = _streams(_run_job(c, hdr, body))
    assert [round(float(ch["start_time"]), 2) for ch in data["chapters"]] == [0.0, 6.0]

    # Encoded, from 12.5 s to 17.5 s: exactly 120 frames, audio from the same moment, the chapter at 3.5 s.
    recipe["encode"]["enabled"] = True
    recipe["encode"]["simple"] = {**recipe["encode"]["simple"], "encoder": "ffv1", "depth": 8}
    data = _streams(_run_job(c, hdr, body))
    video, audio = (next(s for s in data["streams"] if s["codec_type"] == k) for k in ("video", "audio"))
    assert int(video["nb_read_packets"]) == 120
    assert float(video["start_time"]) < 0.01 and float(audio["start_time"]) < 0.1
    assert [round(float(ch["start_time"]), 2) for ch in data["chapters"]] == [0.0, 3.5]

    # The same through VapourSynth.
    pytest.importorskip("vapoursynth")
    recipe["video"]["layers"] = [{**filters.custom_layer(), "id": "x", "code": "clip = clip.std.Invert()"}]
    data = _streams(_run_job(c, hdr, body))
    video, audio = (next(s for s in data["streams"] if s["codec_type"] == k) for k in ("video", "audio"))
    assert int(video["nb_read_packets"]) == 120
    assert float(video["start_time"]) < 0.01 and float(audio["start_time"]) < 0.1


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
    r["metadata"]["enabled"] = False
    from amberkit.core.probe import Track

    with_audio = media(tracks=[Track(1, "Audio", 1, "Japanese", "FLAC", "", True, codec="flac", code="jpn")])
    p = plan(r, with_audio, name="My name", title="My title", drop={"a1"})
    warnings = [w.message for w in p.problems if w.level == "warn"]
    assert any("names and titles typed there are not used" in w for w in warnings)
    assert any("the source's tracks are copied as they are" in w for w in warnings)
    assert p.output.name == "E01.mkv"
    r["tracks"]["enabled"] = True
    p = plan(r, name="My name")
    assert any(w.message.startswith("Metadata is off") for w in p.problems)
    assert not any(w.message.startswith("Tracks is off") for w in p.problems)
    r["metadata"]["enabled"] = True
    assert plan(r, name="My name").output.name == "My name.mkv"


def test_the_preview_loads_no_model_while_a_job_has_the_gpu(tmp_path, monkeypatch):
    from amberkit.core import preview

    worker = preview.PreviewWorker()
    worker.gate = lambda script: "= model(" not in script
    monkeypatch.setattr(worker, "_start", lambda: pytest.fail("no worker should start"))
    with pytest.raises(preview.PreviewBusy):
        worker.render("up = model(rgb, 'e.engine')\n", 0, ["result"], 1)


def test_preview_releases_callback_graph_before_loading_another_model(tmp_path):
    """A VS callback holds its script globals, which can point back to the model through result."""
    pytest.importorskip("vapoursynth")
    from amberkit.core import preview

    worker = preview.PreviewWorker()
    worker.folder = tmp_path
    # Use a CPU callback with a weakly tracked stand-in for the TensorRT runner.
    script = """
import sys, weakref
import vapoursynth as vs
live = vars(sys).setdefault('_test_preview_runners', weakref.WeakSet())
class Runner:
    pass
def model(clip):
    assert not live, f'{len(live)} previous runners still alive'
    runner = Runner()
    live.add(runner)
    def render(n, f):
        assert runner in live
        return f
    return clip.std.ModifyFrame(clips=clip, selector=render)
source = vs.core.std.BlankClip(width=32, height=32, format=vs.RGB24, length=3)
result = model(source)
"""
    try:
        process = worker._start()
        for i in range(3):
            changed = script + f"setting = {i}\n"
            for n in (0, 1):
                assert worker.render(changed, n, ["result"], 1)["frames"]["result"]["width"] == 32
        with pytest.raises(preview.PreviewError, match="broken filter"):
            worker.render(script + "raise ValueError('broken filter')", 0, ["result"], 1)
        assert worker.render(script, 2, ["result"], 1)["frames"]["result"]["width"] == 32
        assert worker._proc is process  # A crash and automatic restart would also empty the weak set.
    finally:
        worker.stop()


def test_stopping_the_preview_does_not_wait_for_the_frame(tmp_path):
    pytest.importorskip("vapoursynth")
    import threading

    from amberkit.core import preview

    worker = preview.PreviewWorker()
    worker.folder = tmp_path
    script = ("import time\ntime.sleep(30)\nimport vapoursynth as vs\n"
              "source = result = vs.core.std.BlankClip(format=vs.RGB24)\n")
    got = []

    def render():
        try:
            worker.render(script, 0, ["source"], 1)
        except preview.PreviewError as exc:
            got.append(exc)

    t = threading.Thread(target=render)
    t.start()
    time.sleep(1.5)
    began = time.time()
    worker.stop()
    t.join(10)
    assert time.time() - began < 6 and isinstance(got[0], preview.PreviewBusy)


@needs_ffmpeg
def test_preview_encode_of_a_fast_source_works_twice(tmp_path):
    """At 120 fps the encoded second is long enough for BestSource to write an index beside it."""
    pytest.importorskip("vapoursynth")
    from amberkit.core.session import Session
    from amberkit.core.settings import SettingsStore

    _clip(tmp_path / "v" / "Fast.mkv", seconds=3, rate=120)
    session = Session(SettingsStore())
    session.queue._stopping = True
    try:
        sid = session.open_folder(tmp_path / "v")["sources"][0]["id"]
        recipe = recipes.load("shrink-av1")
        recipe["encode"]["simple"] = {**recipe["encode"]["simple"], "encoder": "ffv1", "depth": 8}
        for frame in (100, 200):
            got = session.preview_frame(sid, frame, recipe, encode=True)
            assert "encoded" in got["frames"], got["message"]
    finally:
        session.close()


@needs_ffmpeg
def test_a_newer_frame_gives_up_a_preview_encode(tmp_path):
    pytest.importorskip("vapoursynth")
    if not _has_encoder("libx264"):
        pytest.skip("needs FFmpeg with libx264")
    import threading

    from amberkit.core import preview

    worker = preview.PreviewWorker()
    worker.folder = tmp_path
    script = ("import vapoursynth as vs\n"
              "result = vs.core.std.BlankClip(format=vs.RGB24, width=1920, height=1080, length=600)\n"
              "encoder_input = vs.core.resize.Bicubic(result, format=vs.YUV420P8, matrix_s='709')\n")
    encode = {"start": 0, "end": 600, "target": 300, "scale": 1, "matrix": "709", "range": "limited",
              "cmd": ["ffmpeg", "-v", "error", "-y", "-f", "yuv4mpegpipe", "-i", "-", "-c:v", "libx264",
                      "-preset", "placebo", "-f", "matroska", "{out}"]}
    got = []
    t = threading.Thread(target=lambda: got.append(worker.render(script, 300, ["result"], 1, encode=encode)))
    try:
        t.start()
        time.sleep(1.5)
        began = time.time()
        worker.cancel_encode()
        t.join(15)
        assert got == [None] and time.time() - began < 3
        # The worker is still there for the next frame.
        assert worker.render(script, 5, ["result"], 1)["frames"]["result"]["width"] == 1920
    finally:
        worker.stop()
