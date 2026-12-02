"""Recipes, encoder profiles and project files."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from amberkit.core import paths, profiles, project, recipes
from amberkit.core.library import LibraryError


def test_starter_recipes_ship_as_files_in_order():
    found, problems = recipes.list_recipes()
    assert problems == []
    assert [r.id for r in found] == ["upscale-2x", "upscale-finish", "light-denoise", "shrink-av1", "shrink-hevc",
                                     "remux-languages", "fix-names"]
    assert all(r.builtin and r.description for r in found)


def test_recipes_before_the_split_keep_their_switches():
    """Tracks & names was one part with two cards; its switches become Tracks and Metadata."""
    def parts(tracks):
        r = recipes.normalize({"tracks": tracks})
        return r["tracks"]["enabled"], r["metadata"]["enabled"]

    items = lambda t1, t2: [{"id": "t1", "enabled": t1}, {"id": "t2", "enabled": t2}]
    assert parts({"enabled": True, "items": items(True, True)}) == (True, True)
    assert parts({"enabled": True, "items": items(False, True)}) == (False, True)
    assert parts({"enabled": True, "items": items(True, False)}) == (True, False)
    assert parts({"enabled": False, "items": items(True, True)}) == (False, False)
    assert parts({}) == (True, True)
    saved = recipes.compact(recipes.normalize({"tracks": {"enabled": True, "items": items(True, False)}}))
    assert saved["tracks"] == {"enabled": True} and saved["metadata"] == {"enabled": False}
    assert list(saved)[3:7] == ["video", "tracks", "encode", "metadata"]


def test_loaded_recipe_is_complete():
    r = recipes.load("upscale-finish")
    assert [layer["type"] for layer in r["video"]["layers"]] == ["model", "recover"]
    recover = r["video"]["layers"][1]
    assert recover["title"] == "Recover Detail" and recover["settings"][0]["value"] == 20 and recover["help"]
    assert (r["encode"]["title"], r["encode"]["summary"]) == ("AV1 · 10-bit", "Quality 20")
    assert r["source"] == {"id": "upscale-finish", "builtin": True}
    shrink = recipes.load("shrink-hevc")
    assert not shrink["video"]["enabled"] and shrink["encode"]["simple"]["encoder"] == "hevc"


def test_save_and_load_round_trip():
    r = recipes.load("upscale-finish")
    r["video"]["layers"][0]["model"] = "my-model"
    r["video"]["layers"][1]["settings"][0]["value"] = 35
    r["encode"]["simple"]["quality"] = 18
    r["output"]["container"] = "MKV"
    item = recipes.save(r, "My season", overwrite=False)
    assert item.path.parent == paths.data_dir() / "recipes" and item.path.read_text(encoding="utf-8").startswith("#")
    text = item.path.read_text(encoding="utf-8")
    assert "help" not in text and "summary" not in text  # texts Amberkit fills in are not saved
    back = recipes.load(item.id)
    assert back["name"] == "My season" and back["source"] == {"id": "my-season", "builtin": False}
    assert back["video"]["layers"][0]["model"] == "my-model"
    assert back["video"]["layers"][1]["settings"][0]["value"] == 35
    assert back["encode"]["simple"]["quality"] == 18
    with pytest.raises(LibraryError, match="already have"):
        recipes.save(r, "My season")
    recipes.save(r, "My season", overwrite=True)
    assert [i.id for i in recipes.list_recipes()[0]][-1] == "my-season"


def test_built_in_recipes_are_read_only():
    r = recipes.load("shrink-av1")
    with pytest.raises(LibraryError, match="built-in"):
        recipes.save(r, "Shrink: AV1")
    with pytest.raises(LibraryError, match="built in"):
        recipes.delete("shrink-av1")


def test_import_takes_a_free_name(tmp_path):
    shared = tmp_path / "shared.toml"
    shared.write_text('name = "Shrink: AV1"\n[encode]\nenabled = true\n', encoding="utf-8")
    first = recipes.import_file(shared)
    second = recipes.import_file(shared)
    assert (first.name, second.name) == ("Shrink: AV1 (2)", "Shrink: AV1 (3)")
    recipes.delete(first.id)
    assert first.id not in [i.id for i in recipes.list_recipes()[0]]


def test_broken_recipe_file_is_reported_not_fatal():
    folder = paths.data_dir() / "recipes"
    folder.mkdir(parents=True)
    (folder / "bad.toml").write_text("name = [", encoding="utf-8")
    found, problems = recipes.list_recipes()
    assert len(found) == 7 and "bad.toml" in problems[0]


def test_encoder_profiles():
    listed, _ = profiles.list_profiles()
    assert [p["id"] for p in listed] == ["av1-10bit", "hevc-10bit", "h264-8bit", "ffv1"]
    hevc = listed[1]["encode"]
    assert hevc["title"] == "HEVC · 10-bit" and hevc["simple"]["preset"] == "slow" and hevc["enabled"]
    profiles.save({**hevc, "simple": {**hevc["simple"], "quality": 16}}, "Archive HEVC", "Near lossless")
    mine = profiles.list_profiles()[0][-1]
    assert (mine["name"], mine["builtin"], mine["encode"]["summary"]) == ("Archive HEVC", False, "Quality 16")


def test_recipe_setting_kind():
    from amberkit.core.settings import SettingsStore

    store = SettingsStore()
    assert store.values()["defaults.new_project_recipe"] == "upscale-finish"
    store.update({"defaults.new_project_recipe": "shrink-av1"})
    assert store.values()["defaults.new_project_recipe"] == "shrink-av1"


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")
def test_project_file_keeps_choices(tmp_path):
    from amberkit.core.session import Session
    from amberkit.core.settings import SettingsStore

    videos = tmp_path / "Season"
    videos.mkdir()
    for name in ("E01.mkv", "E02.mkv"):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=4:duration=1",
                        "-c:v", "ffv1", str(videos / name)], check=True)
    store = SettingsStore()
    store.update({"defaults.new_project_recipe": "shrink-hevc"})
    session = Session(store)
    proj = session.open_folder(videos)
    assert proj["groups"][0]["recipe"]["name"] == "Shrink: HEVC"
    assert not (videos / project.PROJECT_FILE).exists()  # opening writes nothing
    ids = [s["id"] for s in proj["sources"]]
    recipe = proj["groups"][0]["recipe"]
    recipe["encode"]["simple"]["quality"] = 26
    result = session.save_project([{"id": "A", "recipe": recipe}],
                                  {ids[0]: {"group": "A", "ticked": False, "name": "Pilot", "title": "The pilot",
                                            "drop": ["s1"]}})
    saved = videos / project.PROJECT_FILE
    assert result == {"saved": str(saved), "message": ""}
    data = json.loads(saved.read_text(encoding="utf-8"))
    assert set(data["files"]) == {"E01.mkv", "E02.mkv"}  # names, never absolute paths
    again = Session(store).open_folder(videos)
    first, second = again["sources"]
    assert (first["ticked"], first["outName"], first["outTitle"]) == (False, "Pilot", "The pilot")
    assert second["ticked"] and "outName" not in second
    assert again["groups"][0]["recipe"]["encode"]["simple"]["quality"] == 26
    assert again["groups"][0]["recipe"]["source"] == {"id": "shrink-hevc", "builtin": True}

    # Kept in the data folder instead, the video folder stays untouched.
    store.update({"storage.project_files": "data"})
    saved.unlink()
    session = Session(store)
    proj = session.open_folder(videos)
    session.save_project([{"id": "A", "recipe": proj["groups"][0]["recipe"]}], {})
    assert not saved.exists() and list((paths.data_dir() / "projects").glob("Season-*.json"))
    store.update({"storage.project_files": "off"})
    assert session.save_project([], {})["saved"] == ""


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")
def test_groups_start_with_their_own_recipes(tmp_path):
    from amberkit.core.session import Session
    from amberkit.core.settings import SettingsStore

    videos = tmp_path / "Season"
    videos.mkdir()
    for name in ("E01.mkv", "E02.mkv", "NCOP.mkv"):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=4:duration=1",
                        "-c:v", "ffv1", str(videos / name)], check=True)
    session = Session(SettingsStore())
    session.queue._stopping = True  # look at the queue without running it
    proj = session.open_folder(videos)
    a, b, c = (s["id"] for s in proj["sources"])
    shrink, remux = recipes.load("shrink-hevc"), recipes.load("remux-languages")
    batches = [{"sources": [a, b], "recipe": shrink, "names": {}},
               {"sources": [c], "recipe": remux, "names": {c: {"name": "E01"}}}]
    check = session.check(batches=batches)
    assert check["jobs"] == 3 and any("same as" in e["message"] for e in check["errors"])  # across groups
    batches[1]["names"] = {}
    assert session.check(batches=batches)["errors"] == []
    assert session.start(batches=batches)["queued"] == 3
    routes = {j["source"]: j["route"] for j in session.queue.snapshot()}
    assert routes == {a: "Encode → mux", b: "Encode → mux", c: "Remux"}

    # Groups and removed files are kept in the project file.
    session.save_project([{"id": "A", "kind": "video", "recipe": shrink}, {"id": "B", "kind": "encode",
                                                                           "recipe": remux}],
                         {c: {"group": "B", "ticked": True}})
    session.remove_sources([b])
    again = Session(SettingsStore()).open_folder(videos)
    assert [(g["id"], g["kind"], g["recipe"]["name"]) for g in again["groups"]] == [
        ("A", "video", "Shrink: HEVC"), ("B", "encode", "Remux: keep chosen languages")]
    assert [(s["name"], s["group"]) for s in again["sources"]] == [("E01.mkv", "A"), ("NCOP.mkv", "B")]


def test_rename_keeps_the_id():
    r = recipes.load("shrink-av1")
    item = recipes.save(r, "Small files")
    recipes.store.rename(item.id, "Tiny files", "For the phone")
    again = recipes.store.find(item.id)
    assert (again.id, again.name, again.description) == ("small-files", "Tiny files", "For the phone")
    with pytest.raises(LibraryError, match="built in"):
        recipes.store.rename("shrink-av1", "Mine")
    recipes.save(r, "Other")
    with pytest.raises(LibraryError, match="already"):
        recipes.store.rename("other", "tiny files")


def test_rename_a_bare_onnx_model(tmp_path):
    onnx = pytest.importorskip("onnx")
    from onnx import TensorProto, helper

    from amberkit.core import models

    graph = helper.make_graph(
        [helper.make_node("Conv", ["input", "w"], ["c"]), helper.make_node("DepthToSpace", ["c"], ["output"], blocksize=2)],
        "g", [helper.make_tensor_value_info("input", TensorProto.FLOAT, [1, 3, None, None])],
        [helper.make_tensor_value_info("output", TensorProto.FLOAT, [1, 3, None, None])],
        [helper.make_tensor("w", TensorProto.FLOAT, [12, 3, 1, 1], [0.0] * 36)])
    folder = tmp_path / "models"
    folder.mkdir()
    onnx.save(helper.make_model(graph), str(folder / "My_Model.onnx"))
    before = models.list_models(folder)[0][0]
    renamed = models.rename(folder, before.id, "Anime 2×", "Sharp lines, keeps grain")
    assert (renamed.id, renamed.name, renamed.description, renamed.scale) == (before.id, "Anime 2×",
                                                                              "Sharp lines, keeps grain", 2)
    assert renamed.path == folder / before.id / "My_Model.onnx"
    again = models.rename(folder, before.id, "Anime 2× v2")
    assert (again.name, again.description) == ("Anime 2× v2", "Sharp lines, keeps grain")
    assert [m.id for m in models.list_models(folder)[0]] == [before.id]
