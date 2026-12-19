"""Track arrangements: order, names, languages, default and forced flags (Tracks & names, milestone 4)."""
import json
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

import pytest

from amberkit.core import pipeline, project, recipes, tracks
from amberkit.core.probe import MediaInfo, Track, language_code, language_list, language_name

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")


def media(**kw):
    base = dict(path=Path("/v/E01.mkv"), width=1920, height=1080, fps=Fraction(24), frames=240, duration=10.0,
                pix_fmt="yuv420p", codec="h264", color_space="bt709", color_primaries="bt709",
                color_transfer="bt709", color_range="tv", hdr="", attachments=2, chapters=3,
                tracks=[Track(1, "Audio", 1, "Japanese", "FLAC 2.0", "Japanese", True, codec="flac", code="jpn"),
                        Track(2, "Audio", 2, "English", "AAC 5.1", "English", False, codec="aac", code="eng"),
                        Track(3, "Subtitles", 1, "English", "ASS", "Signs", False, codec="ass", code="eng",
                              forced=True),
                        Track(4, "Subtitles", 2, "English", "ASS", "Full", True, codec="ass", code="eng")])
    return MediaInfo(**{**base, **kw})


def plan(arrangement=None, recipe=None, info=None):
    return pipeline.plan_job(Path("/v/E01.mkv"), info or media(), recipe or recipes.load("remux-languages"), {},
                             ffmpeg=Path("/bin/ffmpeg"), find_model=lambda i: None, engine_path=lambda *a: None,
                             arrangement=arrangement)


def test_the_source_arrangement_is_the_file_as_it_is():
    arr = tracks.source_arrangement(media())
    assert [c["id"] for c in arr] == ["a1", "a2", "s1", "s2", "f", "c"]
    assert arr[2] == {"id": "s1", "keep": True, "name": "Signs", "lang": "eng", "default": False, "forced": True}


def test_a_file_starts_with_the_first_audio_and_subtitle_default_and_nothing_forced():
    start = tracks.default_arrangement(media())
    flags = [(c["id"], c.get("default"), c.get("forced")) for c in start]
    # s1 is named "Signs": the first full subtitle track is the default one.
    assert flags == [("a1", True, False), ("a2", False, False), ("s1", False, False), ("s2", True, False),
                     ("f", None, None), ("c", None, None)]
    assert not tracks.is_changed(media(), start)
    # Default and Forced alone do not count as a change (files of a layout start from its first file's flags).
    assert not tracks.is_changed(media(), tracks.source_arrangement(media()))
    assert tracks.is_changed(media(), [{**start[0], "keep": False}, *start[1:]])
    # Tracks a saved arrangement does not mention start the same way.
    assert tracks.arrangement_of(media(), [{"id": "a2"}])[0]["default"] is False


def test_an_arrangement_from_a_file_is_checked():
    saved = [{"id": "s2"}, {"id": "a2", "name": "  Dub\nline ", "lang": "SPA", "default": True},
             {"id": "zz"}, "junk", {"id": "a1", "lang": "not a code", "keep": False}, {"id": "a2"}]
    arr = tracks.arrangement_of(media(), saved, drop=["c"])
    # Audio stays before subtitles; unknown tracks and repeats are ignored; missing ones keep the source's.
    assert [c["id"] for c in arr] == ["a2", "a1", "s2", "s1", "f", "c"]
    assert arr[0]["name"] == "  Dub line " and arr[0]["lang"] == "spa"  # as typed; the line break became a space and arr[0]["default"] is True
    assert arr[1]["lang"] == "jpn" and arr[1]["keep"] is False
    assert arr[-1] == {"id": "c", "keep": False}


def test_a_plan_follows_the_arrangement():
    arr = tracks.source_arrangement(media())
    a1, a2, s1, s2, f, c = arr
    a2 = {**a2, "default": True, "name": "English 5.1"}
    a1 = {**a1, "default": False, "lang": "und"}
    s1 = {**s1, "keep": False}
    p = plan([a2, a1, s2, s1, f, {**c, "keep": False}])
    cmd = p.ffmpeg
    maps = [cmd[i + 1] for i, x in enumerate(cmd) if x == "-map"]
    assert maps == ["0:0", "1:a:1", "1:a:0", "2:s:1", "2:t?"]
    pairs = list(zip(cmd, cmd[1:]))
    assert ("-metadata:s:a:0", "title=English 5.1") in pairs
    assert ("-metadata:s:a:1", "language=und") in pairs
    # Only Default and Forced change; the source's other flags (commentary...) are kept.
    assert ("-disposition:a:0", "+default-forced") in pairs and ("-disposition:a:1", "-default-forced") in pairs
    assert ("-disposition:s:0", "+default-forced") in pairs
    assert cmd[cmd.index("-map_chapters") + 1] == "-1"
    assert p.keeps == {"Audio": 2, "Subtitles": 1, "attachments": 2, "covers": 0, "chapters": 0}


def test_an_arrangement_in_a_part_that_is_off_is_not_used():
    r = recipes.load("remux-languages")
    r["tracks"]["enabled"] = False
    arr = [{"id": "a2"}, {"id": "a1", "keep": False}]
    p = plan(arr, r)
    maps = [p.ffmpeg[i + 1] for i, x in enumerate(p.ffmpeg) if x == "-map"]
    assert maps[1:3] == ["1:a:0", "1:a:1"]
    assert any("the source's tracks are copied as they are" in w.message for w in p.problems)


def test_languages_come_from_their_data_file():
    assert language_name("jpn") == "Japanese" and language_name("fra") == "French"
    assert language_code("FRA") == "fre" and language_code("") == "und"
    names = language_list()
    assert names[0]["code"] == "und" and {"code": "eng", "name": "English"} in names


def test_arrangements_are_kept_in_the_project_file(tmp_path):
    src = project.SourceFile("s1", tmp_path / "E01.mkv", media(), tracks=[{"id": "a2"}, {"id": "a1", "keep": False}])
    proj = project.Project(name="x", folder=tmp_path, sources=[src])
    state = project.state_of(proj, recipes.compact)
    assert state["files"]["E01.mkv"]["tracks"] == [{"id": "a2"}, {"id": "a1", "keep": False}]
    fresh = project.Project(name="x", folder=tmp_path, sources=[project.SourceFile("s1", tmp_path / "E01.mkv", media())])
    project.apply_state(fresh, json.loads(json.dumps(state)), recipes.normalize)
    shown = fresh.to_dict()["sources"][0]["tracks"]
    assert [c["id"] for c in shown] == ["a2", "a1", "s1", "s2", "f", "c"] and shown[1]["keep"] is False
    # A project file from before milestone 4 kept unchecked tracks as "drop".
    old = {"amberkit_project": 1, "files": {"E01.mkv": {"drop": ["s1"]}}}
    fresh = project.Project(name="x", folder=tmp_path, sources=[project.SourceFile("s1", tmp_path / "E01.mkv", media())])
    project.apply_state(fresh, old, recipes.normalize)
    assert [c["keep"] for c in fresh.to_dict()["sources"][0]["tracks"]] == [True, True, False, True, True, True]


@needs_ffmpeg
def test_an_arranged_remux_for_real(tmp_path):
    from fastapi.testclient import TestClient

    from amberkit.server.app import create_app

    src = tmp_path / "v" / "E01.mkv"
    src.parent.mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=12:duration=2",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-f", "lavfi", "-i",
                    "sine=frequency=880:duration=2", "-map", "0", "-map", "1", "-map", "2", "-c:v", "ffv1",
                    "-c:a", "flac", "-metadata:s:a:0", "language=jpn", "-metadata:s:a:0", "title=Japanese",
                    "-metadata:s:a:1", "language=eng", "-metadata:s:a:1", "title=English",
                    "-disposition:a:0", "default", "-disposition:a:1", "0", str(src)], check=True)
    hdr = {"x-amberkit-token": "t"}
    c = TestClient(create_app("t", web_dir=tmp_path / "noweb"), base_url="http://127.0.0.1:1")
    proj = c.post("/api/project/open", json={"folder": str(src.parent)}, headers=hdr).json()["project"]
    assert [t["code"] for t in proj["layouts"][0]["tracks"]] == ["jpn", "eng"]
    recipe = proj["groups"][0]["recipe"]
    recipe["video"]["layers"] = []
    recipe["encode"]["enabled"] = False
    arr = [{"id": "a2", "default": True, "name": "English dub"}, {"id": "a1", "default": False, "lang": "und"}]
    body = {"sources": ["s1"], "recipe": recipe, "names": {"s1": {"tracks": arr}}}
    assert c.post("/api/queue/check", json=body, headers=hdr).json()["errors"] == []
    assert c.post("/api/queue/start", json=body, headers=hdr).json()["queued"] == 1
    import time

    deadline = time.time() + 30
    while time.time() < deadline:
        job = c.get("/api/bootstrap", headers=hdr).json()["queue"][0]
        if job["state"] not in ("queued", "running"):
            break
        time.sleep(0.2)
    assert job["state"] == "done", c.get(f"/api/queue/{job['id']}", headers=hdr).json()["log"]
    out = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                                     "stream_tags=language,title:stream_disposition=default", "-of", "json",
                                     job["output"]], capture_output=True, text=True).stdout)
    # Matroska leaves the language out when it is "und" (unknown).
    got = [(s["tags"].get("title"), s["tags"].get("language", "und"), s["disposition"]["default"])
           for s in out["streams"]]
    assert got == [("English dub", "eng", 1), ("Japanese", "und", 0)]


def season_media():
    """A typical release: two Japanese copies, an English dub, commentary, full and signs subtitles."""
    return media(tracks=[
        Track(1, "Audio", 1, "Japanese", "AAC 2.0", "", True, codec="aac", code="jpn", channels=2),
        Track(2, "Audio", 2, "Japanese", "FLAC 2.0", "", True, codec="flac", code="jpn", channels=2),
        Track(3, "Audio", 3, "English", "AC-3 5.1", "", True, codec="ac3", code="eng", channels=6),
        Track(4, "Audio", 4, "English", "AAC 2.0", "Director's Commentary", False, codec="aac", code="eng",
              channels=2),
        Track(5, "Audio", 5, "German", "AAC 2.0", "", False, codec="aac", code="ger", channels=2),
        Track(6, "Subtitles", 1, "English", "ASS", "", True, codec="ass", code="eng", events=40),
        Track(7, "Subtitles", 2, "English", "ASS", "", False, codec="ass", code="eng", events=400),
        Track(8, "Subtitles", 3, "German", "ASS", "", True, codec="ass", code="ger", events=380),
    ])


def test_the_default_rules_keep_everything_in_its_order():
    start = tracks.default_arrangement(season_media(), tracks.rules_from({}))
    assert [c["id"] for c in start] == ["a1", "a2", "a3", "a4", "a5", "s1", "s2", "s3", "f", "c"]
    assert all(c["keep"] for c in start)
    # s1 has a tenth of s2's lines: signs and songs, so the full track s2 is the default one.
    assert [c["id"] for c in start if c.get("default")] == ["a1", "s2"]


def test_preferred_languages_order_and_leave_out_tracks():
    rules = tracks.rules_from({"tracks.audio_languages": "eng, jpn", "tracks.subtitle_languages": "eng",
                               "tracks.drop_commentary": True, "tracks.signs_forced": True,
                               "tracks.audio_per_language": "best-layout", "tracks.track_naming": "language-channels"})
    start = tracks.default_arrangement(season_media(), rules)
    kept = [(c["id"], c["name"]) for c in start if c["keep"] and c["id"][0] in "as"]
    # English first; of the two Japanese stereo copies the lossless one; commentary and German left out;
    # full English subtitles before the signs.
    assert kept == [("a3", "English 5.1"), ("a2", "Japanese 2.0"), ("s2", "English"), ("s1", "English (Signs & Songs)")]
    left = [c["id"] for c in start if not c["keep"]]
    assert left == ["a1", "a4", "a5", "s3"]
    assert [c["id"] for c in start if c.get("default")] == ["a3", "s2"]
    assert [c["id"] for c in start if c.get("forced")] == ["s1"]


def test_best_one_per_language_and_no_default_subtitle():
    rules = tracks.rules_from({"tracks.audio_per_language": "best-language", "tracks.default_subtitle": "none"})
    start = tracks.default_arrangement(season_media(), rules)
    assert [c["id"] for c in start if c["id"].startswith("a") and c["keep"]] == ["a2", "a3", "a5"]
    assert not any(c.get("default") for c in start if c["id"].startswith("s"))


def test_rules_from_settings_ignore_nonsense():
    rules = tracks.rules_from({"tracks.audio_languages": "JPN; fra, nope, 12, jpn", "tracks.track_naming": "x",
                               "tracks.audio_per_language": "most"})
    assert rules.audio_languages == ["jpn", "fre"] and rules.naming == "keep" and rules.audio_choice == "all"


def test_a_plan_starts_files_with_the_rules():
    p = pipeline.plan_job(Path("/v/E01.mkv"), season_media(), recipes.load("remux-languages"),
                          {"tracks.audio_languages": "jpn"}, ffmpeg=Path("/bin/ffmpeg"), find_model=lambda i: None,
                          engine_path=lambda *a: None)
    maps = [p.ffmpeg[i + 1] for i, x in enumerate(p.ffmpeg) if x == "-map"]
    assert maps[1:3] == ["1:a:0", "1:a:1"] and "1:a:2" not in maps


def test_the_window_gets_the_preferred_languages_as_clean_codes():
    """For folding other languages away in the track list (Settings > Tracks)."""
    from amberkit.core import project

    rules = tracks.rules_from({"tracks.audio_languages": "ja, eng", "tracks.subtitle_languages": "en"})
    assert project.preferred_languages(rules) == {"audio": ["jpn", "eng"], "subtitles": ["eng"]}
    assert project.preferred_languages(None) == {"audio": [], "subtitles": []}


def test_preferred_languages_ignore_brackets_and_punctuation():
    for typed in ("(jpn, eng)", "jpn/eng", "jpn; eng", " [ja] , en "):
        assert tracks._codes(typed) == ["jpn", "eng"], typed


@needs_ffmpeg
def test_cover_art_through_encode_and_reuse(tmp_path):
    import time

    from fastapi.testclient import TestClient

    from amberkit.core.probe import probe
    from amberkit.server.app import create_app

    src = tmp_path / "Clips" / "Épisode 1.mkv"
    src.parent.mkdir()
    font = tmp_path / "font.ttf"
    font.write_bytes(b"font")
    jpg, png = tmp_path / "cover.jpg", tmp_path / "small_cover.png"
    for image in (jpg, png):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=64x64", "-frames:v", "1",
                        str(image)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=12:duration=3",
                    "-c:v", "ffv1", "-attach", str(font), "-metadata:s:t:0", "mimetype=application/x-truetype-font",
                    "-attach", str(jpg), "-metadata:s:t:1", "mimetype=image/jpeg",
                    "-attach", str(png), "-metadata:s:t:2", "mimetype=image/png", str(src)], check=True)
    c = TestClient(create_app("t", web_dir=tmp_path / "noweb"), base_url="http://127.0.0.1:1",
                   headers={"x-amberkit-token": "t"})
    proj = c.post("/api/project/open", json={"folder": str(src.parent)}).json()["project"]
    assert [t["kind"] for t in proj["layouts"][0]["tracks"]] == ["Fonts", "Cover art"]
    assert proj["sources"][0]["tracks"][-1] == {"id": "p", "keep": True}
    recipe = proj["groups"][0]["recipe"]
    recipe["video"]["layers"] = []
    recipe["encode"]["simple"] = {**recipe["encode"]["simple"], "encoder": "ffv1", "depth": 8}

    def run(drop):
        choices = [{"id": key, "keep": False} for key in drop]
        body = {"sources": ["s1"], "recipe": recipe, "names": {"s1": {"tracks": choices, "trim": [6, 29]}}}
        check = c.post("/api/queue/check", json=body).json()
        assert check["errors"] == [], check
        assert c.post("/api/queue/start", json=body).json()["queued"] == 1
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            job = c.get("/api/bootstrap").json()["queue"][-1]
            if job["state"] not in ("queued", "running"):
                break
            time.sleep(0.1)
        details = c.get(f"/api/queue/{job['id']}").json()
        assert job["state"] == "done", details
        assert ("-attach" in details["commands"]) == ("p" not in drop)
        assert not list((tmp_path / "home").rglob("artwork-*"))
        out = probe(Path(job["output"]), Path(shutil.which("ffprobe")))
        assert out.extra_video == 0 and out.frames == 24
        return check, out

    _, first = run([])
    assert (first.attachments, first.covers) == (1, 2)
    check, stripped = run(["p"])
    assert check["kept"][0]["route"] == "reuse" and (stripped.attachments, stripped.covers) == (1, 0)
    check, restored = run(["f"])
    assert check["kept"][0]["route"] == "reuse" and (restored.attachments, restored.covers) == (0, 2)
    for pic, original in zip(restored.artwork, (jpg, png), strict=True):
        assert pic.filename == original.name
        packet = subprocess.run(["ffmpeg", "-v", "error", "-i", str(restored.path), "-map", f"0:{pic.index}",
                                 "-c", "copy", "-frames:v", "1", "-f", "data", "-"], capture_output=True, check=True)
        assert packet.stdout == original.read_bytes()
