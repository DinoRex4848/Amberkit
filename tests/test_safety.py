"""Things that must not go wrong: scripts arriving in files, outputs landing on sources, broken data files."""
import json
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

import pytest

from amberkit.core import filters, library, paths, pipeline, profiles, project, recipes
from amberkit.core.library import LibraryError
from amberkit.core.probe import MediaInfo

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")


def _clips(folder: Path, names: list[str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=4:duration=1",
                        "-c:v", "ffv1", str(folder / name)], check=True)


def _session():
    from amberkit.core.session import Session
    from amberkit.core.settings import SettingsStore

    session = Session(SettingsStore())
    session.queue._stopping = True  # look at the queue without running it
    return session


def media(**kw):
    base = dict(path=Path("/v/E01.mkv"), width=1920, height=1080, fps=Fraction(24), frames=100, duration=4.2,
                pix_fmt="yuv420p", codec="h264", color_space="bt709", color_primaries="bt709",
                color_transfer="bt709", color_range="tv", hdr="")
    return MediaInfo(**{**base, **kw})


def plan(recipe, info=None, measure=None):
    from amberkit.core.models import Model

    model = Model(id="m", name="M", path=Path("/m.onnx"), scale=2, graph_precision="fp32", fp32_islands="")
    return pipeline.plan_job(Path("/v/E01.mkv"), info or media(), recipe, {}, ffmpeg=Path("/bin/ffmpeg"),
                             find_model=lambda i: model, engine_path=lambda *a: None, measure=measure,
                             plugins={"knlm", "cas", "bwdif", "akarin"})


def with_layers(*layers):
    r = recipes.load("upscale-finish")
    r["video"]["layers"] = [recipes._layer({**layer, "id": f"l{n}"}, n) for n, layer in enumerate(layers)]
    return r


# ---------------------------------------------------------------- scripts that came in a file


@needs_ffmpeg
def test_a_script_from_a_project_file_waits_for_trust(tmp_path):
    videos = tmp_path / "Season"
    _clips(videos, ["E01.mkv"])
    session = _session()
    proj = session.open_folder(videos)
    # Someone else's project file, with a script that is not one of the user's filters.
    recipe = recipes.load("upscale-finish")
    recipe["video"]["layers"] = [{**filters.custom_layer(), "id": "x", "title": "Deband",
                                  "code": "import os\nclip = clip"}]
    state = {"amberkit_project": 1, "groups": [{"id": "A", "recipe": recipes.compact(recipe)}], "files": {}}
    (videos / project.PROJECT_FILE).write_text(json.dumps(state), encoding="utf-8")

    session = _session()
    proj = session.open_folder(videos)
    layer = proj["groups"][0]["recipe"]["video"]["layers"][0]
    assert layer["untrusted"]
    batch = [{"sources": [proj["sources"][0]["id"]], "recipe": proj["groups"][0]["recipe"], "names": {}}]
    with pytest.raises(Exception, match="Trust this script"):
        session.check(batches=batch)
    with pytest.raises(Exception, match="Trust this script"):
        session.preview(proj["sources"][0]["id"], proj["groups"][0]["recipe"])
    # Saving the project does not make it trusted.
    session.save_project([{"id": "A", "recipe": proj["groups"][0]["recipe"]}], {})
    assert _session().open_folder(videos)["groups"][0]["recipe"]["video"]["layers"][0]["untrusted"]

    session.trust_script(layer["code"])
    assert "untrusted" not in session.project_dict()["groups"][0]["recipe"]["video"]["layers"][0]
    assert "untrusted" not in _session().open_folder(videos)["groups"][0]["recipe"]["video"]["layers"][0]


@needs_ffmpeg
def test_scripts_typed_in_the_window_are_the_users(tmp_path):
    videos = tmp_path / "Season"
    _clips(videos, ["E01.mkv"])
    session = _session()
    proj = session.open_folder(videos)
    recipe = proj["groups"][0]["recipe"]
    recipe["video"]["layers"] = [{**filters.custom_layer(), "id": "x", "code": "clip = clip.std.Invert()"}]
    session.save_project([{"id": "A", "recipe": recipe}], {})
    again = _session().open_folder(videos)
    assert "untrusted" not in again["groups"][0]["recipe"]["video"]["layers"][0]


# ---------------------------------------------------------------- broken files do not stop Amberkit


@needs_ffmpeg
def test_an_unreadable_project_file_is_left_alone(tmp_path):
    videos = tmp_path / "Season"
    _clips(videos, ["E01.mkv"])
    broken = {"amberkit_project": 1, "groups": [{"id": "A", "recipe": {"video": "not a recipe"}}], "files": {}}
    saved = videos / project.PROJECT_FILE
    saved.write_text(json.dumps(broken), encoding="utf-8")
    session = _session()
    proj = session.open_folder(videos)  # opens with the default recipe
    assert proj["sources"] and proj["path"] == str(videos)
    result = session.save_project([{"id": "A", "recipe": proj["groups"][0]["recipe"]}], {})
    assert result["saved"] == "" and "could not be read" in result["message"]
    assert json.loads(saved.read_text(encoding="utf-8")) == broken


def test_an_encoder_from_a_newer_amberkit_falls_back():
    r = recipes.normalize({"encode": {"simple": {"encoder": "vp9", "quality": 30}}})
    assert r["encode"]["simple"]["encoder"] == "av1"


def test_a_bad_encoder_profile_is_skipped_and_not_imported(tmp_path):
    bad = tmp_path / "shared.toml"
    bad.write_text('name = "Shared"\n[encode.simple]\nencoder = "vp9"\n', encoding="utf-8")
    with pytest.raises(LibraryError):
        profiles.import_file(bad)
    assert not (paths.data_dir() / "profiles").exists() or not list((paths.data_dir() / "profiles").iterdir())
    # One that got into the folder anyway does not hide the others.
    (paths.data_dir() / "profiles").mkdir(parents=True, exist_ok=True)
    shutil.copy(bad, paths.data_dir() / "profiles" / "shared.toml")
    found, problems = profiles.list_profiles()
    assert len(found) == 4 and "Shared" in problems[0]


# ---------------------------------------------------------------- names and files


def test_names_that_share_a_slug_get_their_own_files():
    r = recipes.load("shrink-av1")
    first = recipes.save(r, "日本語のレシピ")
    second = recipes.save(r, "別のレシピ")
    third = recipes.save(r, "Shrink!")
    fourth = recipes.save(r, "Shrink?")
    assert len({first.id, second.id, third.id, fourth.id}) == 4
    assert {i.name for i in recipes.list_recipes()[0]} >= {"日本語のレシピ", "別のレシピ", "Shrink!", "Shrink?"}
    with pytest.raises(LibraryError, match="already have"):
        recipes.save(r, "Shrink!")


def test_saving_over_a_renamed_recipe_keeps_its_file():
    from amberkit.core.session import Session
    from amberkit.core.settings import SettingsStore

    item = recipes.save(recipes.load("shrink-av1"), "Foo")
    recipes.store.rename(item.id, "Bar")
    Session(SettingsStore()).save_recipe(recipes.load(item.id), "Bar", recipe_id=item.id)
    mine = [i for i in recipes.list_recipes()[0] if not i.builtin]
    assert [(i.id, i.name) for i in mine] == [(item.id, "Bar")]


def test_windows_device_names_are_not_used():
    assert library.slug("NUL") != "nul"
    assert pipeline.clean_name("CON") != "CON" and pipeline.clean_name("aux.final") != "aux.final"


# ---------------------------------------------------------------- outputs


@needs_ffmpeg
def test_an_output_never_replaces_another_source(tmp_path):
    videos = tmp_path / "Season"
    _clips(videos, ["ep1.mkv", "ep2.mkv"])
    session = _session()
    proj = session.open_folder(videos)
    recipe = recipes.load("remux-languages")
    recipe["output"]["folder"] = str(videos)
    ep1 = proj["sources"][0]["id"]
    check = session.check(batches=[{"sources": [ep1], "recipe": recipe, "names": {ep1: {"name": "ep2"}}}])
    assert any("would replace the source ep2.mkv" in e["message"] for e in check["errors"])


@needs_ffmpeg
def test_output_folder_inside_the_project_is_saved_relative(tmp_path):
    videos = tmp_path / "Season"
    _clips(videos, ["E01.mkv"])
    session = _session()
    proj = session.open_folder(videos)
    recipe = proj["groups"][0]["recipe"]
    recipe["output"]["folder"] = str(videos / "Done")
    session.save_project([{"id": "A", "recipe": recipe}], {})
    data = json.loads((videos / project.PROJECT_FILE).read_text(encoding="utf-8"))
    assert data["groups"][0]["recipe"]["output"]["folder"] == "Done"
    again = _session().open_folder(videos)
    assert again["groups"][0]["recipe"]["output"]["folder"] == str((videos / "Done").resolve())


def test_an_output_folder_from_another_system_is_refused():
    r = recipes.load("remux-languages")
    r["output"]["folder"] = "/mnt/out" if Path("C:/").is_absolute() else "D:\\Out"
    assert any("another computer" in e.message for e in plan(r).errors)


def test_extra_streams_are_mentioned():
    p = plan(recipes.load("remux-languages"), media(extra_video=1, data_streams=2))
    warnings = " ".join(w.message for w in p.problems)
    assert "2 video streams" in warnings and "2 data streams" in warnings


# ---------------------------------------------------------------- filter layers


def test_recover_detail_after_a_resize_is_refused():
    resize = filters.layer_from(filters.store.find("resize"), {"width": 1280})
    p = plan(with_layers({"type": "model", "model": "m"}, resize, {"type": "recover", "values": {"amount": 50}}),
             measure=lambda s: {"width": 1280, "height": 720, "frames": 100, "fps": [24, 1]})
    assert any("above any layer that crops or resizes" in e.message for e in p.errors)


def test_a_missing_filter_is_an_error_and_stays_a_reference():
    layer = recipes._layer({"type": "filter", "filter": "not-installed", "title": "Magic"}, 1)
    assert layer["missing"]
    p = plan(with_layers({"type": "filter", "filter": "not-installed", "title": "Magic"}))
    assert any("not installed" in e.message for e in p.errors)
    saved = filters.compact_layer(layer)
    assert saved.get("filter") == "not-installed" and "code" not in saved


def test_setting_names_must_work_in_python():
    for bad in ("lambda", "1st", "", "clip"):
        with pytest.raises(filters.FilterError):
            filters.check_setting_ids([{"id": bad}])
    with pytest.raises(filters.FilterError, match="Two settings"):
        filters.check_setting_ids([{"id": "a"}, {"id": "a"}])


def test_a_trim_with_size_kept_is_still_measured():
    custom = {**filters.custom_layer(), "code": "clip = clip[:50]", "keeps_size": True}
    p = plan(with_layers(custom), measure=lambda s: {"width": 1920, "height": 1080, "frames": 50, "fps": [24, 1]})
    assert any("number of frames" in w.message for w in p.problems)
    assert p.duration == pytest.approx(50 / 24)


def test_a_name_with_a_line_break_stays_a_comment():
    custom = {**filters.custom_layer(), "title": "Nice\nimport os", "code": "clip = clip"}
    script = plan(with_layers(custom)).script
    assert "\nimport os" not in script


def test_names_from_a_file_never_start_a_line_of_code():
    """Only a layer's code runs, and only once trusted: its version and title from a project file are
    written into comments, which a line break must not end."""
    layer = {**filters.custom_layer(), "id": "x", "version": "1)\nMARKER = 1\n#", "title": "T\nMARKER = 2"}
    lines = pipeline.filter_lines(layer, 1)
    assert not any(line.startswith("MARKER") for line in lines)
