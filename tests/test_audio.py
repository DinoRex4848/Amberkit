"""Converting audio tracks in Tracks: formats, bitrate presets, Advanced arguments, and the job's command."""
import json
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

import pytest

from amberkit.core import audio, outputs, pipeline, recipes, tracks
from amberkit.core.probe import MediaInfo, Track, probe

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")


def media(**kw):
    base = dict(path=Path("/v/E01.mkv"), width=1920, height=1080, fps=Fraction(24), frames=240, duration=10.0,
                pix_fmt="yuv420p", codec="h264", color_space="bt709", color_primaries="bt709",
                color_transfer="bt709", color_range="tv", hdr="", attachments=0, chapters=0,
                tracks=[Track(1, "Audio", 1, "Japanese", "TrueHD 5.1", "", True, codec="truehd", code="jpn",
                              channels=6, bits=24),
                        Track(2, "Audio", 2, "English", "AC-3 2.0", "", False, codec="ac3", code="eng",
                              channels=2),
                        Track(3, "Audio", 3, "Japanese", "FLAC 2.0", "", False, codec="flac", code="jpn",
                              channels=2, bits=16)])
    return MediaInfo(**{**base, **kw})


def plan(arrangement=None, recipe=None, info=None):
    recipe = recipe or recipes.load("remux-languages")
    return pipeline.plan_job(Path("/v/E01.mkv"), info or media(), recipe, {}, ffmpeg=Path("/bin/ffmpeg"),
                             find_model=lambda i: None, engine_path=lambda *a: None, arrangement=arrangement)


def after(cmd, option):
    return cmd[cmd.index(option) + 1]


def test_presets_follow_the_channels():
    opus = audio.audio_format("opus")
    assert [audio.bitrate(opus, q, 2) for q in ("medium", "high", "max")] == [192, 320, 512]
    assert audio.bitrate(opus, "max", 6) == 1536  # 256 kbit/s for each channel, the most libopus allows
    # A count the file does not list scales from the one below, within the limit for each channel.
    assert audio.bitrate(opus, "high", 3) == 480
    assert audio.bitrate(opus, "max", 4) == 1024
    assert audio.bitrate(audio.audio_format("aac"), "max", 2) == 320


def test_a_conversion_from_a_file_is_checked():
    assert audio.clean({"format": "opus", "quality": "max"}) == {"format": "opus", "quality": "max"}
    assert audio.clean({"format": "opus", "quality": "loud"})["quality"] == "high"
    assert audio.clean({"format": "mp3"}) is None and audio.clean("opus") is None
    arr = tracks.arrangement_of(media(), [{"id": "a1", "convert": {"format": "flac"}},
                                          {"id": "s9", "convert": {"format": "flac"}}])
    assert arr[0]["convert"] == {"format": "flac", "quality": "high"}
    assert "convert" not in arr[1]


def test_simple_conversions():
    t = media().tracks
    assert audio.stream_args(None, t[0], 0) == (["-c:a:0", "copy"], [])
    args, _ = audio.stream_args({"format": "opus", "quality": "high"}, t[0], 1)
    assert args[:4] == ["-c:a:1", "libopus", "-b:a:1", "640k"]
    assert after(args, "-filter:a:1") == audio.OPUS_LAYOUTS  # a 5.1(side) track becomes plain 5.1 first
    args, _ = audio.stream_args({"format": "opus", "quality": "medium"}, t[1], 0)
    assert args == ["-c:a:0", "libopus", "-b:a:0", "192k"]
    # FLAC keeps the bit depth: 24-bit TrueHD stays 24-bit, 16-bit stays 16-bit.
    args, _ = audio.stream_args({"format": "flac"}, t[0], 0)
    assert args == ["-c:a:0", "flac", "-sample_fmt:a:0", "s32", "-bits_per_raw_sample:a:0", "24"]
    assert audio.stream_args({"format": "flac"}, t[2], 0)[0] == ["-c:a:0", "flac", "-sample_fmt:a:0", "s16"]


def test_advanced_arguments_are_written_for_their_track():
    t = media().tracks[1]
    conv = {"format": "opus", "advanced": True, "args": "-c:a libopus -b:a 256k -vbr on -af volume=2"}
    args, why = audio.stream_args(conv, t, 2)
    assert why == []
    assert args == ["-c:a:2", "libopus", "-b:a:2", "256k", "-vbr:a:2", "on", "-filter:a:2", "volume=2"]
    args, _ = audio.stream_args({"format": "flac", "advanced": True, "args": "-acodec flac"}, media().tracks[0], 0)
    assert args == ["-c:a:0", "flac", "-sample_fmt:a:0", "s32", "-bits_per_raw_sample:a:0", "24"]


@pytest.mark.parametrize("text, token", [
    ("-c:a libopus -map 0:a", "-map"),
    ("-c:v libx265", "-c:v"),
    ("-c:a:1 libopus", "-c:a:1"),
    ("-c:a copy", "copy"),
    ("-c:a libopus out.opus", "out.opus"),
    ("-c:a libopus -af amovie=x.wav", "amovie=x.wav"),
    ("-c:a libopus -b:a", "-b:a"),
    ("-b:a 256k", ""),
])
def test_advanced_arguments_allow_only_audio_options(text, token):
    found = audio.check_args(text)
    assert any(p.token == token for p in found), found


def test_a_job_converts_only_the_tracks_asked():
    arr = [{"id": "a1", "convert": {"format": "flac"}}, {"id": "a2"},
           {"id": "a3", "convert": {"format": "aac", "quality": "max"}}]
    p = plan(arr)
    assert not p.errors
    cmd = p.ffmpeg
    assert "-c:a" not in cmd  # no blanket copy: each track says what it gets
    assert after(cmd, "-c:a:0") == "flac" and after(cmd, "-c:a:1") == "copy" and after(cmd, "-c:a:2") == "aac"
    assert after(cmd, "-b:a:2") == "320k"
    # Encoded audio allows encoder lookahead while staying bounded (not 0, which stalls on sparse subtitles).
    assert after(cmd, "-max_interleave_delta") == pipeline.INTERLEAVE_STRICT
    assert int(pipeline.INTERLEAVE_STRICT) > int(pipeline.INTERLEAVE_DELTA)
    # Nothing converted: one -c:a copy, as before.
    assert after(plan().ffmpeg, "-c:a") == "copy"
    assert after(plan().ffmpeg, "-max_interleave_delta") == pipeline.INTERLEAVE_DELTA


def test_bad_advanced_arguments_stop_the_job():
    p = plan([{"id": "a2", "convert": {"format": "opus", "advanced": True, "args": "-c:a libopus -map 0"}}])
    assert any("Tracks, audio 2" in e.message and "-map" in e.message for e in p.errors)


def test_a_conversion_changes_the_tracks_fingerprint():
    a = plan().fingerprint["tracks"]
    b = plan([{"id": "a1", "convert": {"format": "opus"}}]).fingerprint["tracks"]
    c = plan([{"id": "a1", "convert": {"format": "opus", "quality": "max"}}]).fingerprint["tracks"]
    assert len({a, b, c}) == 3
    assert plan().fingerprint["video"] == plan([{"id": "a1", "convert": {"format": "opus"}}]).fingerprint["video"]
    assert outputs.VERSION  # the hash is versioned, so older outputs are not mistaken for new ones


def test_mp4_keeps_a_track_converted_to_a_format_it_holds():
    recipe = recipes.load("remux-languages")
    recipe["output"]["container"] = "MP4"
    left_out = plan(recipe=recipe)
    assert left_out.keeps["Audio"] == 2 and any("TrueHD" in w.message for w in left_out.problems)
    kept = plan([{"id": "a1", "convert": {"format": "aac"}}], recipe=recipe)
    assert kept.keeps["Audio"] == 3 and not any("TrueHD" in w.message for w in kept.problems)


def test_a_conversion_cannot_be_an_edit_in_place():
    recipe = recipes.load("remux-languages")
    recipe["output"]["in_place"] = True
    p = plan([{"id": "a1", "convert": {"format": "opus"}}], recipe=recipe)
    assert any("audio is converted" in e.message for e in p.errors)


def test_a_conversion_in_tracks_switched_off_is_not_used():
    recipe = recipes.load("remux-languages")
    recipe["tracks"]["enabled"] = False
    p = plan([{"id": "a1", "convert": {"format": "opus"}}], recipe=recipe)
    assert after(p.ffmpeg, "-c:a") == "copy"
    assert any(w.message.startswith("Tracks is off") for w in p.problems)


@needs_ffmpeg
def test_a_conversion_for_real(tmp_path):
    src = tmp_path / "E01.mkv"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=12:duration=1",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=1:sample_rate=48000", "-map", "0", "-map", "1",
                    "-map", "1", "-filter:a:0", "aformat=channel_layouts=5.1(side)", "-c:v", "ffv1",
                    "-c:a:0", "pcm_s24le", "-c:a:1", "flac", str(src)], check=True)
    info = probe(src, Path(shutil.which("ffprobe")))
    assert [t.bits for t in info.tracks] == [24, 16]
    arr = [{"id": "a1", "convert": {"format": "flac"}}, {"id": "a2", "convert": {"format": "opus", "quality": "max"}},
           {"id": "a1", "convert": {"format": "opus"}}]
    recipe = recipes.load("remux-languages")
    p = pipeline.plan_job(src, info, recipe, {}, ffmpeg=Path(shutil.which("ffmpeg")), find_model=lambda i: None,
                          engine_path=lambda *a: None, arrangement=arr[:2])
    assert not p.errors, p.problems
    p.partial.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(p.ffmpeg, check=True, capture_output=True)
    out = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                                     "stream=codec_name,channels,bits_per_raw_sample", "-of", "json",
                                     str(p.partial)], capture_output=True, text=True).stdout)["streams"]
    assert [(s["codec_name"], s["channels"]) for s in out] == [("flac", 6), ("opus", 1)]
    assert out[0]["bits_per_raw_sample"] == "24"
    # Opus from a 5.1(side) track: libopus takes it once it is plain 5.1.
    p = pipeline.plan_job(src, info, recipe, {}, ffmpeg=Path(shutil.which("ffmpeg")), find_model=lambda i: None,
                          engine_path=lambda *a: None, arrangement=arr[2:])
    subprocess.run(p.ffmpeg, check=True, capture_output=True)
    out = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                                     "stream=codec_name,channels", "-of", "json", str(p.partial)],
                                    capture_output=True, text=True).stdout)["streams"]
    assert (out[0]["codec_name"], out[0]["channels"]) == ("opus", 6)


def test_the_window_gets_the_formats_and_can_check_arguments(tmp_path):
    from fastapi.testclient import TestClient

    from amberkit.server.app import create_app

    hdr = {"x-amberkit-token": "t"}
    c = TestClient(create_app("t", web_dir=tmp_path / "noweb"), base_url="http://127.0.0.1:1")
    boot = c.get("/api/bootstrap", headers=hdr).json()
    assert [f["id"] for f in boot["audio"]["formats"]] == ["opus", "aac", "flac"]
    assert boot["audio"]["formats"][0]["bitrates"]["2"]["max"] == 512
    ok = c.post("/api/audio/check", json={"args": "-c:a libopus -b:a 256k"}, headers=hdr).json()
    bad = c.post("/api/audio/check", json={"args": "-c:a libopus -map 0"}, headers=hdr).json()
    assert ok["ok"] and not bad["ok"]


def test_settings_can_start_audio_converted():
    rules = tracks.rules_from({"defaults.audio_convert": "opus", "defaults.audio_bitrate": "max"})
    arr = {c["id"]: c for c in tracks.default_arrangement(media(), rules)}
    assert arr["a1"]["convert"] == {"format": "opus", "quality": "max"}
    assert arr["a2"]["convert"] == {"format": "opus", "quality": "max"}
    # FLAC converts only lossless audio, and a track already in the format is copied.
    flac = {c["id"]: c for c in tracks.default_arrangement(media(), tracks.rules_from({"defaults.audio_convert": "flac"}))}
    assert flac["a1"]["convert"]["format"] == "flac" and "convert" not in flac["a2"] and "convert" not in flac["a3"]
    dts = Track(1, "Audio", 1, "English", "DTS 5.1", "", True, codec="dts", code="eng", channels=6, profile="DTS-HD MA")
    assert tracks.start_convert(dts, tracks.rules_from({"defaults.audio_convert": "flac"}))
    # As they come, the rules copy everything; nonsense falls back to Copy.
    assert "convert" not in tracks.default_arrangement(media())[0]
    assert tracks.rules_from({"defaults.audio_convert": "mp3"}).audio_convert == "copy"
    # A track chosen as Copy in the list stays copied.
    kept = tracks.arrangement_of(media(), [{"id": "a1"}], rules=rules)
    assert "convert" not in kept[0] and kept[1]["convert"]["format"] == "opus"
    p = pipeline.plan_job(Path("/v/E01.mkv"), media(), recipes.load("remux-languages"),
                          {"defaults.audio_convert": "aac"}, ffmpeg=Path("/bin/ffmpeg"), find_model=lambda i: None,
                          engine_path=lambda *a: None)
    assert after(p.ffmpeg, "-c:a:0") == "aac" and after(p.ffmpeg, "-b:a:0") == "512k"
