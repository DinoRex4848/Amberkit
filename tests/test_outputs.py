"""Existing outputs: the fingerprint, and keeping what can be kept (rule 4, decision 20)."""
import json
import shutil
import subprocess
import time
from fractions import Fraction
from pathlib import Path

import pytest

from amberkit.core import outputs, pipeline, recipes
from amberkit.core.probe import MediaInfo, Track

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")


def media(**kw):
    base = dict(path=Path("/v/E01.mkv"), width=1920, height=1080, fps=Fraction(24), frames=240, duration=10.0,
                pix_fmt="yuv420p", codec="h264", color_space="bt709", color_primaries="bt709",
                color_transfer="bt709", color_range="tv", hdr="", title="Episode 1",
                tracks=[Track(1, "Audio", 1, "Japanese", "FLAC 2.0", "JP", True, codec="flac", code="jpn"),
                        Track(2, "Audio", 2, "English", "AAC 2.0", "EN", False, codec="aac", code="eng")])
    return MediaInfo(**{**base, **kw})


def recipe():
    r = recipes.load("shrink-av1")
    r["tracks"]["enabled"] = True
    r["metadata"]["enabled"] = True
    return r


def plan(r=None, **kw):
    return pipeline.plan_job(Path("/v/E01.mkv"), media(), r or recipe(), {},
                             ffmpeg=Path("/bin/ffmpeg"), find_model=lambda i: None, engine_path=lambda *a: None, **kw)


def test_the_fingerprint_follows_the_picture_not_the_names():
    a, b = plan(), plan(name="Other", title="Another")
    assert a.fingerprint == b.fingerprint
    assert f"{outputs.TAG_VIDEO}={a.fingerprint['video']}" in a.ffmpeg
    r = recipe()
    r["encode"]["simple"]["quality"] = 31
    assert plan(r).fingerprint["video"] != a.fingerprint["video"]
    assert plan(trim=(10, 100)).fingerprint["video"] != a.fingerprint["video"]
    dropped = plan(arrangement=[{"id": "a2", "keep": False}])
    assert dropped.fingerprint["video"] == a.fingerprint["video"]
    assert dropped.fingerprint["tracks"] != a.fingerprint["tracks"]


def test_packet_timing_preserves_existing_output_fingerprints(monkeypatch):
    monkeypatch.setattr(outputs, "source_key", lambda path, ffmpeg, duration: str(duration))
    original = plan()
    info = media(duration=8.0, frames=192, header_timing=(10.0, 240))
    measured = pipeline.plan_job(info.path, info, recipe(), {}, ffmpeg=Path("/bin/ffmpeg"),
                                 find_model=lambda i: None, engine_path=lambda *a: None)
    assert measured.frames == 192
    assert measured.fingerprint == original.fingerprint


def test_classifying_an_existing_output():
    p = plan()
    made = media(tags={outputs.TAG_VIDEO: p.fingerprint["video"], outputs.TAG_TRACKS: p.fingerprint["tracks"]},
                 tracks=[Track(1, "Audio", 1, "Japanese", "FLAC 2.0", "JP", True, codec="flac", code="jpn"),
                         Track(2, "Audio", 2, "English", "AAC 2.0", "EN", False, codec="aac", code="eng")])
    assert outputs.classify(p.fingerprint, p.expected, made, True)[0] == outputs.DONE
    assert outputs.classify(p.fingerprint, p.expected, made, False)[0] == outputs.RENAME
    titled = plan(title="New title")
    assert outputs.classify(titled.fingerprint, titled.expected, made, True)[0] == outputs.NAMES
    fewer = plan(arrangement=[{"id": "a2", "keep": False}])
    assert outputs.classify(fewer.fingerprint, fewer.expected, made, True)[0] == outputs.REUSE
    assert outputs.classify(p.fingerprint, p.expected, media(), True)[0] == outputs.FULL
    other = media(tags={outputs.TAG_VIDEO: "something else", outputs.TAG_TRACKS: p.fingerprint["tracks"]})
    assert outputs.classify(p.fingerprint, p.expected, other, True)[0] == outputs.FULL


def test_editing_names_in_place_sets_only_what_differs():
    p = plan(title="", arrangement=[{"id": "a1", "name": "", "lang": "und", "default": False},
                                    {"id": "a2", "default": True}])
    args = outputs.propedit_args(Path("/o/E01.mkv"), p.expected, media())
    assert args[:5] == ["/o/E01.mkv", "--edit", "info", "--delete", "title"]
    a1 = args[args.index("track:a1") + 1:args.index("track:a2") - 1]
    assert a1 == ["--delete", "name", "--set", "language=und", "--set", "flag-default=0"]
    assert args[args.index("track:a2") + 1:] == ["--set", "flag-default=1"]
    # Nothing that is already right is set again: a language keeps its own region or script tags.
    same = plan(title="Episode 1")
    assert outputs.propedit_args(Path("/o/E01.mkv"), same.expected, media()) == ["/o/E01.mkv"]


@needs_ffmpeg
def test_the_fingerprint_knows_the_source_video(tmp_path):
    """Two episodes of the same length differ; a metadata edit of a source (in place) changes nothing."""
    ffmpeg = Path(shutil.which("ffmpeg"))
    a, b = tmp_path / "E01.mkv", tmp_path / "E02.mkv"
    for path, pattern in ((a, "testsrc"), (b, "smptebars")):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"{pattern}=size=160x120:rate=12:duration=6",
                        "-c:v", "ffv1", "-metadata", "title=Before", str(path)], check=True)
    key = outputs.source_key(a, ffmpeg, 6.0)
    assert key and key != outputs.source_key(b, ffmpeg, 6.0)
    assert outputs.source_key(tmp_path / "gone.mkv", ffmpeg, 6.0) == ""
    if shutil.which("mkvpropedit"):
        subprocess.run(["mkvpropedit", str(a), "--edit", "info", "--set", "title=" + "A much longer title " * 20],
                       check=True, capture_output=True)
        assert outputs.source_key(a, ffmpeg, 6.0) == key


def test_a_kept_output_stays_put_when_its_new_name_is_another_file(tmp_path):
    """An output kept beside another with Keep both (E01 (2).mkv) is up to date where it is: it is not
    renamed onto E01.mkv, which is another file."""
    p = plan()
    old, target = tmp_path / "E01 (2).mkv", tmp_path / "E01.mkv"
    old.write_bytes(b"new")
    target.write_bytes(b"older picture")
    made = media(tags={outputs.TAG_VIDEO: p.fingerprint["video"], outputs.TAG_TRACKS: p.fingerprint["tracks"]})
    route, why, final = outputs.decide(p.fingerprint, p.expected, made, old, target, remux=False, can_edit=True)
    assert route == outputs.DONE and final == old and "keeps its own name" in why
    titled = plan(title="Another")
    route, _, final = outputs.decide(titled.fingerprint, titled.expected, made, old, target, remux=False, can_edit=True)
    assert route == outputs.NAMES and final == old  # edited where it is
    route, _, final = outputs.decide(p.fingerprint, p.expected, made, old, tmp_path / "Free.mkv", remux=False,
                                     can_edit=True)
    assert route == outputs.RENAME and final == tmp_path / "Free.mkv"


@needs_ffmpeg
def test_keeping_the_picture_for_real(tmp_path):
    """One encode, then: up to date, a rename, a title change (in place with MKVToolNix, else a remux), and a
    track left out (a remux taking the video from the output). The picture is made once."""
    from fastapi.testclient import TestClient

    from amberkit.server.app import create_app

    src = tmp_path / "v" / "E01.mkv"
    src.parent.mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=12:duration=2",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-f", "lavfi", "-i",
                    "sine=frequency=880:duration=2", "-map", "0", "-map", "1", "-map", "2", "-c:v", "ffv1",
                    "-c:a", "flac", "-metadata:s:a:0", "language=jpn", "-metadata:s:a:1", "language=eng",
                    str(src)], check=True)
    hdr = {"x-amberkit-token": "t"}
    c = TestClient(create_app("t", web_dir=tmp_path / "noweb"), base_url="http://127.0.0.1:1")
    proj = c.post("/api/project/open", json={"folder": str(src.parent)}, headers=hdr).json()["project"]
    recipe = proj["groups"][0]["recipe"]
    recipe["video"]["layers"] = []
    recipe["encode"]["simple"] = {**recipe["encode"]["simple"], "encoder": "ffv1", "depth": 8}

    def run(names):
        body = {"sources": ["s1"], "recipe": recipe, "names": {"s1": names}}
        check = c.post("/api/queue/check", json=body, headers=hdr).json()
        assert check["errors"] == [], check
        c.post("/api/queue/start", json=body, headers=hdr)
        deadline = time.time() + 30
        while time.time() < deadline:
            jobs = c.get("/api/bootstrap", headers=hdr).json()["queue"]
            if jobs and jobs[-1]["state"] not in ("queued", "running"):
                break
            time.sleep(0.2)
        return check, (jobs[-1] if jobs else None)

    _, job = run({})
    out = src.parent / "Amberkit" / "E01.mkv"
    assert job["state"] == "done" and out.is_file()
    made = out.stat().st_mtime_ns

    check, _ = run({})
    assert [k["route"] for k in check["kept"]] == ["done"]  # skipped: nothing to do
    started = c.post("/api/queue/start", json={"sources": ["s1"], "recipe": recipe, "names": {"s1": {}}},
                     headers=hdr).json()
    assert started["queued"] == 0 and started["skipped"][0]["file"] == "E01.mkv"
    assert "Nothing changed" in started["skipped"][0]["why"]

    check, job = run({"name": "Renamed"})
    assert [k["route"] for k in check["kept"]] == ["rename"] and job["state"] == "done"
    renamed = src.parent / "Amberkit" / "Renamed.mkv"
    assert renamed.is_file() and not out.exists()

    check, job = run({"name": "Renamed", "title": "A new title"})
    route = check["kept"][0]["route"]
    assert route in ("names", "reuse") and job["state"] == "done", job
    if shutil.which("mkvpropedit"):
        assert route == "names"
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json",
                                      str(renamed)], capture_output=True, text=True).stdout)
    assert info["format"]["tags"]["title"] == "A new title"

    arr = [{"id": "a1"}, {"id": "a2", "keep": False}]
    check, job = run({"name": "Renamed", "title": "A new title", "tracks": arr})
    assert [k["route"] for k in check["kept"]] == ["reuse"] and job["state"] == "done", job
    streams = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "json",
                                         str(renamed)], capture_output=True, text=True).stdout)["streams"]
    assert [s["codec_type"] for s in streams] == ["video", "audio"]
    # The project remembers the file's last output, under its new name.
    state = json.loads((src.parent / "amberkit-project.json").read_text(encoding="utf-8"))
    assert state["files"]["E01.mkv"]["output"] == "Amberkit/Renamed.mkv"
    assert made  # (the first encode's time; every later run kept its picture)


def in_place_recipe():
    r = recipes.load("remux-languages")
    r["tracks"]["enabled"] = True
    r["output"]["in_place"] = True
    return r


def test_editing_in_place_is_only_for_names_and_flags():
    p = plan(in_place_recipe(), title="New", arrangement=[{"id": "a1", "name": "Japanese"}, {"id": "a2", "default": True}])
    assert p.route == pipeline.ROUTE_IN_PLACE and not p.errors and p.output == Path("/v/E01.mkv") and p.ffmpeg == []
    assert p.expected["title"] == "New" and p.expected["tracks"][0]["name"] == "Japanese"
    for kw, why in ((dict(arrangement=[{"id": "a2"}, {"id": "a1"}]), "moved"),
                    (dict(arrangement=[{"id": "a2", "keep": False}]), "left out"),
                    (dict(name="Other"), "output name"), (dict(trim=(10, 20)), "trim")):
        errors = [e.message for e in plan(in_place_recipe(), **kw).errors]
        assert any(why in e for e in errors), (kw, errors)
    r = in_place_recipe()
    r["encode"]["enabled"] = True
    assert any("Encode is on" in e.message for e in plan(r).errors)
    assert recipes.compact(in_place_recipe())["output"]["in_place"] is True
    assert "in_place" not in recipes.compact(recipes.load("remux-languages"))["output"]


@needs_ffmpeg
@pytest.mark.skipif(not shutil.which("mkvpropedit"), reason="needs MKVToolNix")
def test_editing_in_place_for_real(tmp_path):
    from fastapi.testclient import TestClient

    from amberkit.server.app import create_app

    src = tmp_path / "v" / "E01.mkv"
    src.parent.mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=12:duration=1",
                    "-f", "lavfi", "-i", "sine=duration=1", "-map", "0", "-map", "1", "-c:v", "ffv1", "-c:a", "flac",
                    "-metadata", "title=Old", "-metadata:s:a:0", "language=jpn", str(src)], check=True)
    size = src.stat().st_size
    hdr = {"x-amberkit-token": "t"}
    c = TestClient(create_app("t", web_dir=tmp_path / "noweb"), base_url="http://127.0.0.1:1")
    proj = c.post("/api/project/open", json={"folder": str(src.parent)}, headers=hdr).json()["project"]
    recipe = proj["groups"][0]["recipe"]
    recipe["video"]["layers"] = []
    recipe["encode"]["enabled"] = False
    recipe["output"]["in_place"] = True
    body = {"sources": ["s1"], "recipe": recipe,
            "names": {"s1": {"title": "Fixed title", "tracks": [{"id": "a1", "name": "Japanese", "lang": "jpn"}]}}}
    check = c.post("/api/queue/check", json=body, headers=hdr).json()
    assert check["errors"] == [] and check["inPlace"] == ["E01.mkv"] and check["existing"] == []
    c.post("/api/queue/start", json=body, headers=hdr)
    deadline = time.time() + 20
    while time.time() < deadline:
        job = c.get("/api/bootstrap", headers=hdr).json()["queue"][0]
        if job["state"] not in ("queued", "running"):
            break
        time.sleep(0.2)
    assert job["state"] == "done", c.get(f"/api/queue/{job['id']}", headers=hdr).json()["log"]
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags:stream_tags", "-of",
                                      "json", str(src)], capture_output=True, text=True).stdout)
    assert info["format"]["tags"]["title"] == "Fixed title"
    assert info["streams"][1]["tags"]["title"] == "Japanese"
    assert abs(src.stat().st_size - size) < 4096 and not list(src.parent.glob("*.partial*"))
    assert not (src.parent / "Amberkit").exists()  # no new file was written


def test_show_command_says_what_an_in_place_edit_runs(tmp_path):
    from amberkit.core.project import SourceFile
    from amberkit.core.session import Session
    from amberkit.core.settings import SettingsStore

    session = Session(SettingsStore())
    session.queue._stopping = True
    try:
        session.project.sources = [SourceFile("s1", tmp_path / "E01.mkv", media())]
        got = session.preview("s1", in_place_recipe(), {"s1": {"title": "New"}})
        assert got["route"] == pipeline.ROUTE_IN_PLACE and got["commands"].startswith("mkvpropedit ")
        assert "title=New" in got["commands"]
    finally:
        session.close()


def test_a_change_of_case_is_a_rename(tmp_path):
    a = tmp_path / "episode 1.mkv"
    a.write_bytes(b"x")
    assert outputs.same_place(a, tmp_path / "episode 1.mkv")
    assert not outputs.same_place(a, tmp_path / "Episode 1.mkv")


def test_unknown_language_audio_is_always_kept():
    from amberkit.core import tracks

    info = media(tracks=[Track(1, "Audio", 1, "Unknown", "FLAC 2.0", "", True, codec="flac", code="und", channels=2),
                         Track(2, "Audio", 2, "Unknown", "AAC 2.0", "", False, codec="aac", code="und", channels=2)])
    start = tracks.default_arrangement(info, tracks.rules_from({"tracks.audio_per_language": "best-language"}))
    assert all(c["keep"] for c in start if c["id"].startswith("a"))
    assert tracks.rules_from({"tracks.audio_languages": "ja, en"}).audio_languages == ["jpn", "eng"]


def test_a_queued_job_keeps_the_arrangement_start_showed(tmp_path):
    p = plan()
    assert [c["id"] for c in p.arrangement][:2] == ["a1", "a2"] and all("keep" in c for c in p.arrangement)


def test_dispositions_change_only_default_and_forced():
    cmd = plan().ffmpeg
    flags = [cmd[i + 1] for i, a in enumerate(cmd) if a.startswith("-disposition:")]
    assert flags and all(f.startswith(("+default", "-default")) and "forced" in f for f in flags)
