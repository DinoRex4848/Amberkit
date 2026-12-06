"""VS filters: the built-in files, filter layers in job plans, and running them for real."""
import shutil
import subprocess
from pathlib import Path

import pytest

from amberkit.core import filters, pipeline, project, recipes
from amberkit.core.library import LibraryError

vs = pytest.importorskip("vapoursynth")


def built_in(filter_id, **values):
    return filters.layer_from(filters.store.find(filter_id), values)


def run_layers(layers, fmt="YUV420P8", width=640, height=360, with_before=False):
    """Run filter layers exactly as a job script would, on a blank picture."""
    lines = ["import vapoursynth as vs", "from amberkit.core.vs_layers import to_16bit", "core = vs.core",
             f"clip = core.std.BlankClip(format=vs.{fmt}, width={width}, height={height}, length=4)",
             "original = clip",
             "before = core.resize.Point(clip, format=vs.YUV444PS)" if with_before else "before = None"]
    for n, layer in enumerate(layers, start=1):
        lines += pipeline.filter_lines(layer, n)
    namespace = {}
    exec("\n".join(lines), namespace)
    clip = namespace["clip"]
    clip.get_frame(1)
    return clip


def has_vsjetpack():
    try:
        import vstools  # noqa: F401
    except ImportError:
        return False
    return True


def test_every_built_in_filter_runs():
    found, problems = filters.list_filters()
    assert problems == []
    assert [f["id"] for f in found] == ["deinterlace", "crop", "resize", "denoise-light", "denoise-strong", "deband",
                                        "deep-clean", "sharpen", "grain"]
    for f in found:
        layer = f["layer"]
        if f["id"] == "deep-clean" and not has_vsjetpack():
            continue  # the optional vsjetpack extra; tested on its own below
        assert layer["code"] and layer["help"] and layer["category"], f["id"]
        for fmt in ("YUV420P8", "YUV420P10", "YUV444PS"):
            clip = run_layers([layer], fmt, with_before=bool(layer.get("needs_model")))
            assert clip.num_frames == 4, (f["id"], fmt)


@pytest.mark.skipif(not has_vsjetpack(), reason="the optional vsjetpack extra is not installed")
@pytest.mark.parametrize("values", [
    {},
    {"denoiser": "dfttest"},
    {"denoise": 9, "dehalo": True, "aa": True, "descale_height": 540, "descale_kernel": "catrom"},
    {"denoise": 0, "deband": False},
    {"denoise": 4.5, "denoiser": "dfttest"},
    {"denoise": 10},
])
def test_deep_clean_runs_with_each_option(values):
    clip = run_layers([built_in("deep-clean", **values)], width=1280, height=720)
    assert (clip.width, clip.height, clip.num_frames) == (1280, 720, 4)


def test_deep_clean_without_the_vsjetpack_extra_is_refused_before_the_job():
    p = plan(recipe_with(built_in("deep-clean")))
    assert any("Deep Clean layer needs the VapourSynth plugin mvu, vszip, dfttest2_cpu" in e.message for e in p.errors)
    p = plan(recipe_with(built_in("deep-clean")), plugins={"mvu", "vszip", "dfttest2_cpu"})
    assert not p.errors and p.size == (1920, 1080)  # keeps the picture size, so no measuring is needed


def test_size_filters():
    assert (run_layers([built_in("resize", width=1280, height=0)]).width,) == (1280,)
    assert run_layers([built_in("resize", width=1280, height=0)]).height == 720
    cropped = run_layers([built_in("crop", left=11, right=0, top=3, bottom=4)])
    assert (cropped.width, cropped.height) == (630, 354)  # rounded down to even numbers for 4:2:0


def recipe_with(*layers):
    r = recipes.load("upscale-finish")
    r["video"]["layers"] = [recipes._layer({**layer, "id": f"l{n}"}, n) for n, layer in enumerate(layers)]
    return r


def media(**kw):
    from fractions import Fraction

    from amberkit.core.probe import MediaInfo

    base = dict(path=Path("/v/E01.mkv"), width=1920, height=1080, fps=Fraction(24), frames=100, duration=4.2,
                pix_fmt="yuv420p", codec="h264", color_space="bt709", color_primaries="bt709",
                color_transfer="bt709", color_range="tv", hdr="")
    return MediaInfo(**{**base, **kw})


def plan(recipe, info=None, measure=None, plugins=frozenset({"knlm", "cas", "bwdif", "akarin"})):
    from amberkit.core.models import Model

    model = Model(id="m", name="M", path=Path("/m.onnx"), scale=2, graph_precision="fp32", fp32_islands="")
    return pipeline.plan_job(Path("/v/E01.mkv"), info or media(), recipe, {}, ffmpeg=Path("/bin/ffmpeg"),
                             find_model=lambda i: model, engine_path=lambda *a: None, measure=measure,
                             plugins=set(plugins))


def test_filter_only_recipe_takes_the_vapoursynth_route():
    p = plan(recipe_with(built_in("denoise-light"), built_in("sharpen")))
    assert p.route == pipeline.ROUTE_VS and not p.errors
    assert "def layer_1(clip, strength=0.6):" in p.script and "clip = to_16bit(clip, matrix='709')" in p.script
    assert "core.cas.CAS(clip, sharpness=sharpness)" in p.script and p.size == (1920, 1080)


def test_a_filter_at_zero_is_left_out():
    p = plan(recipe_with(built_in("sharpen", sharpness=0)))
    assert p.route == pipeline.ROUTE_FFMPEG


def test_missing_plugin_and_size_filters_need_measuring():
    p = plan(recipe_with(built_in("denoise-light")), plugins=set())
    assert any("plugin knlm" in e.message for e in p.errors)
    p = plan(recipe_with(built_in("resize", width=1280), {"type": "model", "model": "m"}))
    assert any("picture size" in e.message for e in p.errors)
    seen = []

    def measure(script):
        seen.append(script)
        scaled = "clip.width * 2" in script  # the model, as a plain enlargement
        return {"width": 2560 if scaled else 1280, "height": 1440 if scaled else 720, "frames": 100, "fps": [24, 1]}

    p = plan(recipe_with(built_in("resize", width=1280), {"type": "model", "model": "m"}), measure=measure)
    assert not p.errors and [(e.width, e.height) for e in p.engines] == [(1280, 720)]
    assert p.size == (2560, 1440) and "BlankClip" in seen[0] and "bs.VideoSource" not in seen[0]


def test_frame_count_change_is_a_warning():
    custom = {**filters.custom_layer(), "code": "clip = clip[::2]"}
    p = plan(recipe_with(custom), measure=lambda s: {"width": 1920, "height": 1080, "frames": 50, "fps": [24, 1]})
    assert any("number of frames" in w.message for w in p.problems if w.level == "warn")


def test_deinterlace_clears_the_interlaced_warning():
    model = {"type": "model", "model": "m"}
    assert any("interlaced" in w.message for w in plan(recipe_with(model), media(field_order="tt")).problems)
    p = plan(recipe_with(built_in("deinterlace"), model), media(field_order="tt"))
    assert not any("interlaced" in w.message for w in p.problems)


def test_saving_a_custom_script_as_a_filter():
    layer = {**filters.custom_layer(), "code": "clip = core.std.Invert(clip)",
             "settings": [{"id": "strength", "label": "Strength", "kind": "number", "min": 0, "max": 5, "step": 1,
                           "value": 2}]}
    item = filters.save(layer, "Invert", category="Fun", description="Upside-down colours")
    saved = filters.layer_from(item)
    assert (saved["filter"], saved["version"], saved["category"]) == ("invert", 1, "Fun")
    assert saved["settings"][0]["value"] == 2
    again = filters.save({**saved, "code": "clip = clip"}, "Invert", overwrite_id="invert")
    assert filters.layer_from(again)["version"] == 2
    # A recipe holding version 1 is offered version 2.
    assert filters.newer(saved).id == "invert"
    assert filters.newer({**saved, "declined": 2}) is None
    with pytest.raises(LibraryError, match="mistake"):
        filters.save({**layer, "code": "clip = ("}, "Broken")
    with pytest.raises(LibraryError, match="plain name"):
        filters.save({**layer, "settings": [{"id": "clip", "value": 1}]}, "Bad setting")
    with pytest.raises(LibraryError, match="built in"):
        filters.save(built_in("grain"), "Grain", overwrite_id="grain")


def test_recipe_keeps_its_own_copy_of_a_filter():
    r = recipe_with(built_in("deband", threshold=3))
    text = recipes.compact(r)
    layer = text["video"]["layers"][0]
    assert layer["code"].startswith("# Smooth") and layer["settings"][0]["default"] == 3
    back = recipes.normalize(text)["video"]["layers"][0]
    assert back["settings"][0]["value"] == 3 and back["code"] == r["video"]["layers"][0]["code"]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")
def test_filters_run_in_a_real_job(tmp_path):
    """Resize and denoise a clip end to end: measured size, VapourSynth route, checked output."""
    import time

    from fastapi.testclient import TestClient

    from amberkit.server.app import create_app

    videos = tmp_path / "v"
    videos.mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=12:duration=2",
                    "-c:v", "ffv1", str(videos / "Clip.mkv")], check=True)
    hdr = {"x-amberkit-token": "t"}
    c = TestClient(create_app("t", web_dir=tmp_path / "noweb"), base_url="http://127.0.0.1:1")
    proj = c.post("/api/project/open", json={"folder": str(videos)}, headers=hdr).json()["project"]
    recipe = proj["groups"][0]["recipe"]
    recipe["video"]["layers"] = [{**built_in("resize", width=320, height=0), "id": "r"},
                                 {**built_in("denoise-light"), "id": "d"},
                                 {**filters.custom_layer(), "id": "x", "code": "clip = clip.std.Invert()"}]
    recipe["encode"]["simple"] = {**recipe["encode"]["simple"], "encoder": "ffv1", "depth": 8}
    body = {"sources": ["s1"], "recipe": recipe}
    check = c.post("/api/queue/check", json=body, headers=hdr).json()
    assert check["errors"] == [], check
    # A mistake in a filter is pointed at, with its line.
    broken = {**recipe, "video": {**recipe["video"], "layers": [*recipe["video"]["layers"][:2],
                                                              {**filters.custom_layer(), "id": "x",
                                                               "title": "My script", "code": "a = 1\nclip = nope"}]}}
    test = c.post("/api/filters/test", json={"source": "s1", "recipe": broken, "layer": "x"}, headers=hdr).json()
    assert (test["ok"], test["layer"], test["line"]) == (False, "My script", 2) and "nope" in test["message"], test
    good = c.post("/api/filters/test", json={"source": "s1", "recipe": recipe, "layer": "x"}, headers=hdr).json()
    assert good["ok"] and (good["width"], good["height"]) == (320, 180)
    assert c.post("/api/queue/start", json=body, headers=hdr).json()["queued"] == 1
    deadline = time.time() + 90
    while time.time() < deadline:
        job = c.get("/api/bootstrap", headers=hdr).json()["queue"][0]
        if job["state"] not in ("queued", "running"):
            break
        time.sleep(0.3)
    assert job["state"] == "done", c.get(f"/api/queue/{job['id']}", headers=hdr).json()["log"]
    size = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height",
                           "-of", "csv=p=0", job["output"]], capture_output=True, text=True).stdout.strip()
    assert size == "320,180"


def test_recover_detail_after_a_16_bit_filter_keeps_the_brightness():
    from amberkit.core.vs_layers import recover_detail

    core = vs.core
    grey = core.std.BlankClip(format=vs.YUV444PS, width=64, height=64, length=1, color=[0.5, 0, 0])
    result = core.resize.Point(grey, format=vs.YUV444P16)  # what a 16-bit filter after the model gives
    mixed = recover_detail(result, grey, 50)
    stats = core.std.PlaneStats(mixed).get_frame(0).props
    assert mixed.format.id == result.format.id
    assert stats["PlaneStatsAverage"] == pytest.approx(0.5, abs=0.01)


def test_custom_filter_needs_model_before_and_original():
    model = {"type": "model", "model": "m"}
    post = {
        **filters.custom_layer(),
        "title": "Post-Model Check",
        "keeps_size": True,
        "needs_model": True,
        "bypass": "strength",
        "settings": [{"id": "strength", "label": "Strength", "kind": "number", "min": 0, "max": 100, "step": 1,
                      "default": 50, "value": 50}],
        "code": "if strength > 0 and before is not None and original is not None:\n    clip = clip",
    }
    # Without a model above it, refused before the job starts.
    assert any("needs a Model layer above it" in e.message for e in plan(recipe_with(post)).errors)
    # After a post-model resize/crop, also refused.
    after_crop = plan(recipe_with(model, built_in("crop", left=8), post),
                      measure=lambda s: {"width": 3832, "height": 2160, "frames": 100, "fps": [24, 1]})
    assert any("crops or resizes after the model" in e.message for e in after_crop.errors)
    # Below a model: plans cleanly with before and original in scope, and strength=0 bypasses it completely.
    ok = plan(recipe_with(model, post))
    assert not ok.errors and "original = clip" in ok.script and "before = " in ok.script and "Post-Model Check" in ok.script
    off_layer = {**post, "settings": [{**post["settings"][0], "value": 0}]}
    off = plan(recipe_with(model, off_layer))
    assert not off.errors and "Post-Model Check" not in off.script
    # Custom user filter with needs_model round-trips through save(), and "before"/"original" are reserved.
    saved = filters.save(post, "My Post-Model Filter")
    assert filters.layer_from(saved)["needs_model"] is True
    with pytest.raises(LibraryError, match="plain name"):
        filters.save({**filters.custom_layer(), "settings": [{"id": "before", "value": 1}]}, "Bad before")
    with pytest.raises(LibraryError, match="plain name"):
        filters.save({**filters.custom_layer(), "settings": [{"id": "original", "value": 1}]}, "Bad original")


