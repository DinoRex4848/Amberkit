"""Frame timing checks before an export, including files whose headers look constant."""
import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from amberkit.core import filters, probe, project, queue, tools
from amberkit.server.app import create_app


def media(path, **fields):
    stream = {"codec_type": "video", "index": 2, "width": 64, "height": 64, "duration": "60",
              "avg_frame_rate": "24000/1001", "r_frame_rate": "24000/1001", **fields}
    return probe.parse(path, {"streams": [stream]})


def test_video_length_uses_last_presentation_time_and_video_start(tmp_path, monkeypatch):
    data = {"format": {"duration": "1500", "start_time": "1"},
            "streams": [{"codec_type": "video", "index": 0, "disposition": {"attached_pic": 1}},
                        {"codec_type": "audio", "index": 1},
                        {"codec_type": "video", "index": 2, "start_time": "2", "avg_frame_rate": "25",
                         "tags": {"NUMBER_OF_FRAMES": "35001"}}]}
    seeks = []

    def packets(args, **kwargs):
        assert args[args.index("-select_streams") + 1] == "2"
        seeks.append(args[args.index("-read_intervals") + 1])
        # First seek lands in audio only. The last picture is stored before a B-frame.
        text = "" if len(seeks) == 1 else "1401.96,N/A\n1401.92,0.04\n"
        return SimpleNamespace(returncode=0, stdout=text, stderr="")

    monkeypatch.setattr(tools, "run", packets)
    info = probe.parse(tmp_path / "movie.mkv", data, ffprobe=tmp_path / "ffprobe")
    assert seeks == ["1496.000000%", "901.000000%"]
    assert info.duration == pytest.approx(1400)
    assert info.frames == 35001  # The frame tag is plausible once the audio tail is excluded.
    assert info.header_timing == (1500, 37500)


def test_video_length_keeps_header_on_timeout_and_skips_seek_for_tag(tmp_path, monkeypatch):
    video = {"codec_type": "video", "index": 0, "avg_frame_rate": "25"}
    data = {"format": {"duration": "90"}, "streams": [video, {"codec_type": "subtitle", "index": 1}]}

    def timeout(args, **kwargs):
        raise subprocess.TimeoutExpired(args, 15)

    monkeypatch.setattr(tools, "run", timeout)
    info = probe.parse(tmp_path / "movie.mkv", data, ffprobe=tmp_path / "ffprobe")
    assert info.duration == 90 and info.frames == 2250 and info.header_timing is None
    video["tags"] = {"DURATION": "00:01:00.000000000"}
    monkeypatch.setattr(tools, "run", lambda *a, **kw: pytest.fail("unexpected seek"))
    assert probe.parse(tmp_path / "movie.mkv", data, ffprobe=tmp_path / "ffprobe").duration == 60


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs FFmpeg")
def test_long_subtitle_neither_fails_a_complete_export_nor_hides_a_short_one(tmp_path, monkeypatch):
    ffprobe = tools.find("ffprobe")
    sub = tmp_path / "late.srt"
    sub.write_text("1\n00:00:01,000 --> 00:01:05,000\nLate end\n", encoding="utf-8")

    def make(name, seconds):
        path = tmp_path / name
        tools.run([tools.find("ffmpeg"), "-v", "error", "-f", "lavfi", "-i",
                   f"testsrc2=size=32x32:rate=25:duration={seconds}", "-i", sub,
                   "-c:v", "ffv1", "-c:s", "copy", path], timeout=30).check_returncode()
        return path

    source = make("日本語 source.mkv", 5)
    full = make("full.partial.mkv", 5)
    short = make("short.partial.mkv", 2)
    run = tools.run

    def without_duration(args, **kwargs):
        result = run(args, **kwargs)
        # Simulate an older muxer. Keep the actual packets and the output's own video tag.
        if "-show_streams" in args and args[-1] in (source, short):
            data = json.loads(result.stdout)
            data["streams"][0].get("tags", {}).pop("DURATION", None)
            result.stdout = json.dumps(data)
        return result

    monkeypatch.setattr(tools, "run", without_duration)
    info = probe.probe(source, ffprobe)
    assert info.header_timing == (65, 1625)
    assert info.duration == pytest.approx(5) and info.frames == 125
    q = queue.Queue(lambda: None, lambda e: None)
    try:
        assert q._verify(full, info, ffprobe) == ""
        assert "long" in q._verify(short, info, ffprobe)
        assert q._verify(short, info, ffprobe, duration=2) == ""
    finally:
        q.stop()


def test_packet_timing_handles_rounding_reordering_seeks_and_file_replacement(tmp_path, monkeypatch):
    path = tmp_path / "film.mkv"
    path.touch()
    info = media(path, has_b_frames=2)
    calls = []
    step = 1001 / 24

    def sample(args, **kwargs):
        calls.append(args)
        times = []
        for start in (0, 30000, 54000):
            row = [round(start + n * step) for n in range(256)]
            row[30:33] = reversed(row[30:33])
            row[-1] += 42  # a reference frame beyond the end of the sample
            times.extend(row)
        return SimpleNamespace(returncode=0, stdout=json.dumps({"packets": [{"pts": p} for p in times]}))

    monkeypatch.setattr(tools, "run", sample)
    assert probe.variable_frame_rate(info, path) is False
    assert probe.variable_frame_rate(info, path) is False
    assert len(calls) == 1 and calls[0][calls[0].index("-select_streams") + 1] == "2"
    path.write_bytes(b"changed")
    monkeypatch.setattr(tools, "run", lambda *a, **k: SimpleNamespace(returncode=1))
    assert probe.variable_frame_rate(info, path) is None


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs FFmpeg")
@pytest.mark.parametrize("variable", [False, True])
def test_real_frame_times_with_identical_matroska_rates(tmp_path, variable):
    path = tmp_path / "日本語.mkv"
    # A slower middle section, outside the initial sample. Both files report 24000/1001.
    select = ["-vf", "select='if(between(t,25,40),mod(n,2),1)'", "-fps_mode", "vfr"] if variable else []
    tools.run([tools.find("ffmpeg"), "-v", "error", "-f", "lavfi", "-i",
               "testsrc2=size=32x32:rate=24000/1001:duration=60", *select,
               "-c:v", "ffv1", path], timeout=30).check_returncode()
    ffprobe = tools.find("ffprobe")
    info = probe.probe(path, ffprobe)
    assert probe.variable_frame_rate(info, ffprobe) is variable


def test_timing_prompt_checks_only_affected_routes_and_reruns(tmp_path, monkeypatch):
    app = create_app("test", web_dir=tmp_path)
    session = app.state.session
    path = tmp_path / "clip.mkv"
    src = project.SourceFile("s1", path, media(path))
    session.project.sources = [src]
    monkeypatch.setattr(session, "runtime", lambda: {"problems": []})
    monkeypatch.setattr(session, "tool", lambda name: tmp_path / name)
    monkeypatch.setattr(session, "plugins", lambda: set())
    monkeypatch.setattr(session, "measure", lambda *_: {"width": 64, "height": 64, "frames": src.info.frames,
                                                       "fps": [24000, 1001]})
    calls = []
    monkeypatch.setattr(probe, "variable_frame_rate", lambda info, tool: calls.append(info.path) or True)
    recipe = project.new_recipe()
    recipe["video"]["layers"] = [{**filters.custom_layer(), "code": "clip = clip.std.Invert()"}]
    session._keep_scripts([recipe])
    client = TestClient(app, base_url="http://127.0.0.1:1", headers={"x-amberkit-token": "test"})
    body = {"sources": ["s1"], "recipe": recipe}

    def check():
        result = client.post("/api/queue/check", json=body)
        assert result.status_code == 200, result.text
        assert not result.json()["errors"], result.json()
        return result.json()["timingWarnings"]

    try:
        session.store.update({"prompts.would_lose": "continue"})
        warning, = check()
        assert "clip.mkv" in warning and "out of sync" in warning
        assert calls == [path]
        recipe["video"]["enabled"] = False
        assert not check()
        recipe["encode"]["enabled"] = False
        assert not check() and calls == [path]
        body["names"] = {"s1": {"trim": [0, 20]}}
        assert "Trim points" in check()[0]
        session.queue._jobs.append(queue.Job(id="j1", name="clip", kind="video", state="done",
                                            path=path, recipe=recipe, trim=[0, 20]))
        monkeypatch.setattr(session, "start", lambda **kw: {"queued": 1, "skipped": []})
        rerun = "/api/queue/rerun"
        assert client.post(rerun, json={"job": "j1"}).json()["timingWarning"]
        assert client.post(rerun, json={"job": "j1", "acceptTiming": True}).json()["queued"] == 1
        session.store.update({"prompts.variable_frame_rate": "continue"})
        assert client.post(rerun, json={"job": "j1"}).json()["queued"] == 1
    finally:
        session.close()
