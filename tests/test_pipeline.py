from fractions import Fraction
from pathlib import Path

import pytest

from amberkit.core import pipeline, project
from amberkit.core.models import Model
from amberkit.core.probe import MediaInfo

MODEL = Model(id="m", name="Test Model", path=Path("/models/m.onnx"), scale=2, graph_precision="fp32",
              fp32_islands="softplus")


def info(**kw):
    base = dict(path=Path("/videos/E01.mkv"), width=1920, height=1080, fps=Fraction(24000, 1001), frames=100,
                duration=4.2, pix_fmt="yuv420p", codec="h264", color_space="bt709", color_primaries="bt709",
                color_transfer="bt709", color_range="tv", hdr="")
    base.update(kw)
    return MediaInfo(**base)


def plan(recipe, media=None, engine=Path("/cache/e.engine"), settings=None, **kw):
    return pipeline.plan_job(Path("/videos/E01.mkv"), media or info(), recipe, settings or {},
                             ffmpeg=Path("/bin/ffmpeg"), find_model=lambda i: MODEL,
                             engine_path=lambda m, w, h, p: engine, plugins={"knlm", "cas", "bwdif", "akarin"}, **kw)


def test_model_route_script_and_command():
    p = plan(project.new_recipe(model="m"))
    assert p.route == pipeline.ROUTE_VS and not p.problems and not p.engines
    assert "model(rgb, '/cache/e.engine')" in p.script
    assert "recover_detail(clip, before, 20.0)" in p.script
    assert "matrix_in_s='709'" in p.script and "YUV420P10" in p.script
    cmd = p.ffmpeg
    assert cmd[cmd.index("-f") + 1] == "yuv4mpegpipe"
    assert "-c:a" in cmd and cmd[cmd.index("-c:a") + 1] == "copy"
    assert cmd[-1] == "/videos/Amberkit/E01.partial.mkv" and p.output == Path("/videos/Amberkit/E01.mkv")


def test_missing_engine_is_queued_not_an_error():
    p = plan(project.new_recipe(model="m"), engine=None)
    assert [(e.width, e.height, e.precision) for e in p.engines] == [(1920, 1080, "fp16")]
    assert not p.errors


def test_zero_and_off_layers_are_left_out():
    recipe = project.new_recipe(model="m")
    recipe["video"]["layers"][1]["settings"][0]["value"] = 0
    assert "recover_detail(clip" not in plan(recipe).script
    recipe["video"]["layers"][0]["enabled"] = False
    p = plan(recipe)
    assert p.route == pipeline.ROUTE_FFMPEG and not p.script and "-progress" in p.ffmpeg


def test_remux_route_copies_video():
    recipe = project.new_recipe(model="m")
    recipe["video"]["enabled"] = False
    recipe["encode"]["enabled"] = False
    p = plan(recipe)
    assert p.route == pipeline.ROUTE_REMUX
    assert p.ffmpeg[p.ffmpeg.index("-c:v") + 1] == "copy"


@pytest.mark.parametrize("change,message", [
    (lambda r: r["video"]["layers"][0].update(model=""), "no model chosen"),
    (lambda r: r["encode"].update(enabled=False), "Encode must be on"),
    (lambda r: r["video"]["layers"].pop(0), "needs a Model layer"),
    (lambda r: r["video"]["layers"].append({"type": "filter", "title": "Denoise", "enabled": True,
                                            "code": "clip = (", "settings": []}), "script has a mistake"),
    (lambda r: r["video"]["layers"].append({"type": "filter", "title": "Denoise", "enabled": True,
                                            "code": "clip = clip", "requires": ["nope"], "settings": []}),
     "plugin nope"),
])
def test_problems(change, message):
    recipe = project.new_recipe(model="m")
    change(recipe)
    assert any(message in e.message for e in plan(recipe).errors)


MASTERING = {"red_x": 0.68, "red_y": 0.32, "green_x": 0.265, "green_y": 0.69, "blue_x": 0.15, "blue_y": 0.06,
             "white_point_x": 0.3127, "white_point_y": 0.329, "min_luminance": 0.005, "max_luminance": 1000.0}


def hdr_info(**kw):
    return info(hdr="HDR10", color_transfer="smpte2084", color_primaries="bt2020", color_space="bt2020nc",
                mastering=MASTERING, light_level=(1000, 400), **kw)


def test_hdr_warns_before_start():
    p = plan(project.new_recipe(model="m"), media=hdr_info(dynamic_hdr=["Dolby Vision"]))
    warnings = [w.message for w in p.problems if w.level == "warn"]
    assert not any("mastering" in w for w in warnings) and any("Dolby Vision" in w for w in warnings)
    assert any("experimental" in w for w in warnings)
    assert p.ffmpeg[p.ffmpeg.index("-color_trc") + 1] == "smpte2084"


def test_keep_hdr_writes_mastering_metadata():
    recipe = project.new_recipe(model="m")  # AV1 (SVT-AV1), Keep HDR on
    params = plan(recipe, hdr_info()).ffmpeg
    svt = params[params.index("-svtav1-params") + 1]
    assert svt == ("enable-hdr=1:mastering-display=G(0.2650,0.6900)B(0.1500,0.0600)R(0.6800,0.3200)"
                   "WP(0.3127,0.3290)L(1000.0000,0.0050):content-light=1000,400")
    recipe["encode"]["simple"] = {**recipe["encode"]["simple"], "encoder": "hevc", "preset": "slow"}
    cmd = plan(recipe, hdr_info()).ffmpeg
    assert cmd[cmd.index("-x265-params") + 1] == ("hdr10=1:repeat-headers=1:master-display=G(13250,34500)"
                                                   "B(7500,3000)R(34000,16000)WP(15635,16450)L(10000000,50):"
                                                   "max-cll=1000,400")


@pytest.mark.parametrize("simple,says", [
    ({"keep_hdr": False}, "Keep HDR is off"),
    ({"encoder": "h264", "preset": "slow", "depth": 10}, "cannot encode HDR"),
    ({"encoder": "hevc_nvenc", "preset": "p5"}, "cannot write HDR10 mastering metadata"),
    ({"depth": 8}, "banding"),
])
def test_hdr_loss_is_said(simple, says):
    recipe = project.new_recipe(model="m")
    recipe["encode"]["simple"] = {**recipe["encode"]["simple"], **simple}
    assert any(says in w.message for w in plan(recipe, hdr_info()).problems)


def test_mp4_output():
    from amberkit.core.probe import Track

    tracks = [Track(1, "Audio", 1, "Japanese", "FLAC 2.0", "", True, codec="flac"),
              Track(2, "Audio", 2, "English", "TrueHD 7.1", "", False, codec="truehd"),
              Track(3, "Subtitles", 1, "English", "ASS", "", True, codec="ass"),
              Track(4, "Subtitles", 2, "English", "PGS", "", False, codec="hdmv_pgs_subtitle")]
    recipe = project.new_recipe(model="m")
    recipe["output"]["container"] = "MP4"
    p = plan(recipe, info(tracks=tracks, attachments=5, chapters=3))
    assert p.output.suffix == ".mp4" and p.partial.name == "E01.partial.mp4"
    cmd = p.ffmpeg
    assert cmd[cmd.index("-f", cmd.index("-max_interleave_delta")) + 1] == "mp4"
    assert "+faststart+use_metadata_tags" in cmd  # MP4 keeps the fingerprint tags too
    maps = [cmd[i + 1] for i, a in enumerate(cmd) if a == "-map"]
    assert maps == ["0:v:0", "1:a:0", "2:s:0"] and cmd[cmd.index("-c:s") + 1] == "mov_text"
    warnings = " ".join(w.message for w in p.problems)
    assert "TrueHD" in warnings and "PGS" in warnings and "5 fonts" in warnings and "styling" in warnings
    assert p.keeps == {"Audio": 1, "Subtitles": 1, "attachments": 0, "covers": 0, "chapters": 1}


def test_video_only_output():
    from amberkit.core.probe import Track

    recipe = project.new_recipe(model="m")
    recipe["output"]["video_only"] = True
    p = plan(recipe, info(tracks=[Track(1, "Audio", 1, "Japanese", "FLAC", "", True, codec="flac")], chapters=2))
    maps = [p.ffmpeg[i + 1] for i, a in enumerate(p.ffmpeg) if a == "-map"]
    assert maps == ["0:v:0"] and p.ffmpeg[p.ffmpeg.index("-map_chapters") + 1] == "-1"
    assert p.keeps == {"Audio": 0, "Subtitles": 0, "attachments": 0, "covers": 0, "chapters": 0} and not p.problems


def test_output_folder_and_name_settings():
    p = plan(project.new_recipe(model="m"), settings={"general.output_folder": "/out", "defaults.output_name": "{name} 4K"})
    assert p.output == Path("/out/E01 4K.mkv")


def test_output_never_replaces_source():
    recipe = project.new_recipe(model="m")
    recipe["output"]["folder"] = "/videos"
    p = pipeline.plan_job(Path("/videos/E01.mkv"), info(), recipe, {"defaults.output_name": "{name}"},
                          ffmpeg=Path("/bin/ffmpeg"), find_model=lambda i: MODEL, engine_path=lambda *a: None)
    assert any("replace the source" in e.message for e in p.errors)


def test_untagged_sd_uses_bt601():
    assert pipeline.matrix_of(info(color_space="unknown", height=480)) == "170m"
    assert pipeline.matrix_of(info(color_space="unknown", height=1080)) == "709"


def test_rgb_source_becomes_bt709_yuv():
    p = plan(project.new_recipe(model="m"), media=info(color_space="gbr", pix_fmt="gbrp", color_range="pc"))
    assert "matrix_in_s" not in p.script.split("# Model")[1].split("\n")[2]
    assert p.ffmpeg[p.ffmpeg.index("-colorspace") + 1] == "bt709"
    assert p.ffmpeg[p.ffmpeg.index("-color_range") + 1] == "tv"


@pytest.mark.parametrize("fmt", ["xyz12le", "xyz12be"])
def test_cinema_xyz_is_converted_before_layers_and_tagged_as_bt709(fmt):
    media = info(pix_fmt=fmt, color_space="unknown", color_primaries="smpte428", color_transfer="smpte428")
    p = plan(project.new_recipe(model="m"), media)
    assert not p.errors and p.encode_preview["rgb"]
    assert "transfer_in_s='st428'" in p.script.split("original = clip")[0]
    assert "before = core.resize.Bicubic(clip, format=vs.YUV444PS, matrix_s='709')" in p.script
    assert "matrix_in_s" not in pipeline.display_source_line(media)
    for args in (p.ffmpeg[:p.ffmpeg.index("-i")], p.ffmpeg[p.ffmpeg.index("-map"):]):
        for flag in ("-color_primaries", "-color_trc", "-colorspace"):
            assert args[args.index(flag) + 1] == "bt709"
        assert args[args.index("-color_range") + 1] == "tv"


def test_cinema_xyz_crop_model_and_recover_render_a_neutral_frame(monkeypatch):
    vs = pytest.importorskip("vapoursynth")
    import struct
    import subprocess

    from amberkit.core import filters, vs_layers

    # D65 gray in ST 428. FFmpeg packs the three values in the high bits of 16-bit words.
    xyz = (2000, 2040, 2108)
    packed = struct.pack("<3H", *(v << 4 for v in xyz)) * (64 * 48)
    media = info(width=64, height=48, pix_fmt="xyz12le", color_space="unknown")
    recipe = project.new_recipe(model="m")
    recipe["video"]["layers"].insert(0, filters.layer_from(filters.store.find("crop"), {"left": 2}))

    def measure(script):
        ns = {}
        exec(script, ns)
        clip = ns["clip"]
        return dict(width=clip.width, height=clip.height, frames=clip.num_frames,
                    fps=[clip.fps.numerator, clip.fps.denominator])

    p = plan(recipe, media, engine=None, preview=True, measure=measure)
    assert not p.errors and p.size == (124, 96)
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess([], 0, stdout=packed))
    quick = vs_layers.ffmpeg_frames("ffmpeg", "movie.mkv", 0, 1, 0, 64, 48, "XYZ12", 24, 1)
    indexed = vs.core.std.BlankClip(format=vs.RGB36, width=64, height=48, length=1, color=list(xyz))
    for raw in (quick, indexed):
        ns = {"raw": raw}
        script = p.script.replace(pipeline.source_line(media.path), "clip = raw")
        exec(script.split("clip.set_output()")[0], ns)
        rgb = ns["original"].get_frame(0)
        assert [rgb[i][0, 0] for i in range(3)] == pytest.approx([31950] * 3, abs=100)
        assert ns["clip"].get_frame(0).format.id == vs.YUV420P10


def test_audio_and_subtitles_come_from_their_own_inputs():
    """Seeking keeps working only if audio is muxed close to its video (see pipeline._source_inputs)."""
    from amberkit.core.probe import Track

    media = info(tracks=[Track(1, "Audio", 1, "Japanese", "FLAC", "", True, codec="flac"),
                         Track(2, "Subtitles", 1, "English", "ASS", "", True, codec="ass")], attachments=2)
    for recipe in (project.new_recipe(model="m"), {**project.new_recipe(model="m"), "video": {"enabled": False}}):
        cmd = plan(recipe, media).ffmpeg
        assert cmd.count("/videos/E01.mkv") == (2 if "yuv4mpegpipe" in cmd else 3)
        assert cmd.count("-progress") == 1 and cmd[cmd.index("-progress") + 1] == "pipe:1"
        assert cmd[cmd.index("-max_interleave_delta") + 1] == "1000000"
        assert "1:a:0" in cmd and "2:s:0" in cmd and "2:t?" in cmd
        assert cmd[cmd.index("-fflags") + 1] == "+genpts"


def test_own_output_name_and_title():
    p = pipeline.plan_job(Path("/videos/E01.mkv"), info(), project.new_recipe(model="m"), {},
                          ffmpeg=Path("/bin/ffmpeg"), find_model=lambda i: MODEL, engine_path=lambda *a: None,
                          name='Show: S01E01 / "Pilot".mkv', title="Show - S01E01 - Pilot")
    assert p.output == Path("/videos/Amberkit/Show S01E01  Pilot.mkv")
    assert p.ffmpeg[p.ffmpeg.index("-metadata") + 1] == "title=Show - S01E01 - Pilot"
    # No title given: the source's is kept (no -metadata title).
    assert not any(a.startswith("title=") for a in plan(project.new_recipe(model="m")).ffmpeg)


# ---------------------------------------------------------------- found in the milestone 1 review

def test_late_video_start_is_kept_on_the_model_route():
    p = plan(project.new_recipe(model="m"), info(video_start=1.0))
    cmd = p.ffmpeg
    assert cmd[cmd.index("-itsoffset") + 1] == "1.000000" and cmd.index("-itsoffset") < cmd.index("yuv4mpegpipe")
    assert "-itsoffset" not in plan(project.new_recipe(model="m")).ffmpeg


def test_non_square_pixels_keep_their_shape_on_the_model_route():
    p = plan(project.new_recipe(model="m"), info(width=720, height=480, sar=Fraction(32, 27)))
    assert p.ffmpeg[p.ffmpeg.index("-aspect") + 1] == "16:9"
    assert "-aspect" not in plan(project.new_recipe(model="m")).ffmpeg


def test_mp4_text_subtitles_become_srt():
    from amberkit.core.probe import Track

    tracks = [Track(2, "Subtitles", 1, "English", "ASS", "", True, codec="ass"),
              Track(3, "Subtitles", 2, "English", "Text", "", False, codec="mov_text")]
    p = plan(project.new_recipe(model="m"), info(tracks=tracks))
    assert p.ffmpeg[p.ffmpeg.index("-c:s:1") + 1] == "srt" and "-c:s:0" not in p.ffmpeg


def test_sd_output_is_tagged_with_the_matrix_it_was_converted_with():
    p = plan(project.new_recipe(model="m"), info(width=720, height=480, color_space="unknown",
                                                 color_primaries="unknown", color_transfer="unknown"))
    assert "matrix_in_s='170m'" in p.script
    assert p.ffmpeg[p.ffmpeg.index("-colorspace") + 1] == "smpte170m"
    rgb = plan(project.new_recipe(model="m"), info(width=640, height=480, color_space="gbr", pix_fmt="gbrp"))
    assert rgb.ffmpeg[rgb.ffmpeg.index("-colorspace") + 1] == "smpte170m"


def test_odd_result_size_is_an_error_before_starting():
    one = Model(id="m1", name="One", path=Path("/models/one.onnx"), scale=1, graph_precision="fp32",
                fp32_islands="")
    p = pipeline.plan_job(Path("/videos/E01.mkv"), info(width=721, height=480), project.new_recipe(model="m1"), {},
                          ffmpeg=Path("/bin/ffmpeg"), find_model=lambda i: one, engine_path=lambda *a: Path("/e"))
    assert any("even width" in e.message for e in p.errors)


def test_remux_does_not_warn_about_dropping_hdr_and_covers_are_mentioned():
    recipe = project.new_recipe(model="m")
    recipe["video"]["enabled"] = False
    recipe["encode"]["enabled"] = False
    assert not plan(recipe, info(hdr="HDR10", dynamic_hdr=["Dolby Vision"])).problems
    p = plan(recipe, info(covers=1, video_index=1))
    assert any("cover picture" in w.message for w in p.problems)
    assert p.ffmpeg[p.ffmpeg.index("-map") + 1] == "0:1"


def test_planned_size_is_recorded_for_the_check():
    assert plan(project.new_recipe(model="m")).size == (3840, 2160)


def test_unchecked_tracks_are_left_out():
    from amberkit.core.probe import Track

    tracks = [Track(1, "Audio", 1, "Japanese", "FLAC 2.0", "", True), Track(2, "Audio", 2, "English", "AAC 2.0", "", False),
              Track(3, "Subtitles", 1, "English", "ASS", "", True, codec="ass"),
              Track(4, "Subtitles", 2, "English", "Text", "", False, codec="mov_text")]
    media = info(tracks=tracks, attachments=3, chapters=6)
    p = plan(project.new_recipe(model="m"), media)
    maps = [p.ffmpeg[i + 1] for i, a in enumerate(p.ffmpeg) if a == "-map"]
    assert maps == ["0:v:0", "1:a:0", "1:a:1", "2:s:0", "2:s:1", "2:t?"]
    p = pipeline.plan_job(Path("/videos/E01.mkv"), media, project.new_recipe(model="m"), {}, ffmpeg=Path("/bin/ffmpeg"),
                          find_model=lambda i: MODEL, engine_path=lambda *a: Path("/e"), drop=["a2", "s1", "f", "c"])
    cmd = p.ffmpeg
    maps = [cmd[i + 1] for i, a in enumerate(cmd) if a == "-map"]
    assert maps == ["0:v:0", "1:a:0", "2:s:1"]
    assert cmd[cmd.index("-map_chapters") + 1] == "-1"
    # The text subtitle is now the first kept one.
    assert cmd[cmd.index("-c:s:0") + 1] == "srt"
    assert p.keeps == {"Audio": 1, "Subtitles": 1, "attachments": 0, "covers": 0, "chapters": 0}


def test_tracks_and_names_switched_off_are_not_used():
    from amberkit.core.probe import Track

    media = info(tracks=[Track(1, "Audio", 1, "Japanese", "FLAC", "", True, codec="flac"),
                         Track(2, "Subtitles", 1, "English", "ASS", "", True, codec="ass")])
    recipe = project.new_recipe(model="m")

    def run(r):
        return pipeline.plan_job(Path("/videos/E01.mkv"), media, r, {}, ffmpeg=Path("/bin/ffmpeg"),
                                 find_model=lambda i: MODEL, engine_path=lambda *a: Path("/e"),
                                 name="Pilot", title="The pilot", drop=["s1"])

    on = run(recipe)
    assert on.output.name == "Pilot.mkv" and on.keeps["Subtitles"] == 0 and "title=The pilot" in on.ffmpeg
    recipe["tracks"]["enabled"] = False  # Tracks off: every track kept, names still used
    p = run(recipe)
    assert p.keeps["Subtitles"] == 1 and p.output.name == "Pilot.mkv" and "title=The pilot" in p.ffmpeg
    recipe["tracks"]["enabled"] = True
    recipe["metadata"]["enabled"] = False  # Metadata off: the source's name and title, tracks still arranged
    p = run(recipe)
    assert p.output.name == "E01.mkv" and not any(a.startswith("title=") for a in p.ffmpeg)
    assert p.keeps["Subtitles"] == 0


def test_last_model_skips_yuv444ps_intermediate():
    # When Recover Detail (or another layer) follows a model, the script converts to YUV444PS between them.
    with_recover = plan(project.new_recipe(model="m"))
    assert "format=vs.YUV444PS, matrix_s='709'" in with_recover.script
    # When the model is the last active layer, skip the extra 4K YUV444PS pass and convert directly to the encoder format.
    recipe = project.new_recipe(model="m")
    recipe["video"]["layers"][1]["settings"][0]["value"] = 0  # Recover Detail off (bypass)
    last_model = plan(recipe)
    assert "format=vs.YUV444PS, matrix_s='709'" not in last_model.script
    assert "clip = up" in last_model.script
    assert "format=vs.YUV420P10, range_s='limited', matrix_s='709'" in last_model.script
    # encode_preview["to_encoder"] converts RGB, while encode_preview["rgb"] still reflects the YUV source for encode_bench.
    assert last_model.encode_preview is not None
    assert "matrix_s='709'" in last_model.encode_preview["to_encoder"]
    assert last_model.encode_preview["rgb"] is False


def test_memory_limit_sets_vapoursynth_cache_size():
    recipe = project.new_recipe(model="m")
    limited = pipeline.plan_job(Path("/videos/E01.mkv"), info(), recipe, {"queue.memory_limit": 8},
                                ffmpeg=Path("/bin/ffmpeg"), find_model=lambda i: MODEL,
                                engine_path=lambda *a: Path("/e"))
    assert "core.max_cache_size = min(core.max_cache_size, 8192)" in limited.script
    unlimited = pipeline.plan_job(Path("/videos/E01.mkv"), info(), recipe, {"queue.memory_limit": 0},
                                  ffmpeg=Path("/bin/ffmpeg"), find_model=lambda i: MODEL,
                                  engine_path=lambda *a: Path("/e"))
    assert "max_cache_size" not in unlimited.script


def test_cover_picture_is_an_attachment_on_the_vs_route_and_independent_of_fonts():
    from amberkit.core.probe import Cover

    recipe = project.new_recipe(model="m")
    media = info(covers=1, artwork=[Cover(0, "image/jpeg", "../outside.jpg")], video_index=1, attachments=2)
    p = plan(recipe, media, trim=(20, 50))
    assert p.script and not p.problems and p.keeps["covers"] == 1
    assert p.cover_files == [Path("artwork-1.jpg")]
    assert "-ss" not in p.cover_command and "0:0" in p.cover_command
    assert "filename=cover.jpg" in p.ffmpeg and "-metadata:s:t:2" in p.ffmpeg
    assert "outside" not in p.commands_text()
    assert len(p.commands_text().splitlines()) == 2
    assert "-metadata:s:t:0" in plan(recipe, media, drop=["f"]).ffmpeg
    recipe["output"]["container"] = "MP4"
    mp4 = plan(recipe, media)
    assert any("cover art" in w.message for w in mp4.problems)
    assert not mp4.cover_command and mp4.keeps["covers"] == 0
    assert not plan(recipe, media, drop=["p", "f"]).problems
    recipe["output"]["container"] = "MKV"
    recipe["output"]["video_only"] = True
    video = plan(recipe, media)
    assert not video.cover_command and not video.problems and video.keeps["covers"] == 0


def test_images_already_classed_as_attachments_are_separate_from_fonts():
    from amberkit.core.probe import parse

    data = {"streams": [{"index": 0, "codec_type": "video"}, {"index": 1, "codec_type": "attachment"},
                        {"index": 2, "codec_type": "attachment", "tags": {"mimetype": "image/webp"}}]}
    media = parse(Path("/videos/E01.mkv"), data)
    assert media.attachments == media.covers == 1
    recipe = project.new_recipe(model="m")
    recipe["video"]["enabled"] = recipe["encode"]["enabled"] = False
    assert "-2:2" in plan(recipe, media, drop=["p"]).ffmpeg
    art = plan(recipe, media, drop=["f"])
    assert "2:2" in art.ffmpeg and "2:t?" not in art.ffmpeg and not art.cover_command
