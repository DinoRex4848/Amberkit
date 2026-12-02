import pytest

from amberkit.core import paths
from amberkit.core.settings import SettingsError, SettingsStore, load_schema


def test_schema_is_consistent():
    schema = load_schema()
    ids = [c["id"] for c in schema.categories]
    assert len(ids) == len(set(ids))
    assert ids[:2] == ["general", "appearance"]
    for key, setting in schema.settings.items():
        if setting["kind"] in ("choice", "prompt"):
            assert setting["default"] in [o["value"] for o in setting["options"]], key
        if setting["kind"] == "number":
            assert setting["min"] <= setting["default"] <= setting["max"], key
    assert all(s["wired"] for s in schema.categories[1]["setting"]), "Appearance is wired in milestone 0"


def test_defaults_without_a_file():
    store = SettingsStore()
    assert store.values()["appearance.theme"] == "amber"
    assert not store.path.exists()


def test_update_saves_only_changes_and_reloads():
    store = SettingsStore()
    store.update({"appearance.theme": "dino", "preview.cache_mb": 2048, "prompts.output_exists": "skip"})
    text = store.path.read_text(encoding="utf-8")
    assert 'theme = "dino"' in text
    assert "interface_size" not in text  # unchanged values are not written
    again = SettingsStore()
    assert again.values()["appearance.theme"] == "dino"
    assert again.values()["preview.cache_mb"] == 2048
    assert again.values()["prompts.output_exists"] == "skip"


@pytest.mark.parametrize("key,value", [
    ("appearance.theme", "nope"),
    ("appearance.reduced_motion", "yes"),
    ("preview.cache_mb", 1),
    ("preview.cache_mb", True),
    ("general.when_done", "explode"),
    ("metadata.title_service_key", "secret"),  # secrets never go in the file
    ("nothing.here", 1),
])
def test_invalid_values_are_refused(key, value):
    store = SettingsStore()
    with pytest.raises(SettingsError):
        store.update({key: value})


def test_reset_category():
    store = SettingsStore()
    store.update({"appearance.theme": "dino", "general.check_updates": False})
    values = store.reset("appearance")
    assert values["appearance.theme"] == "amber"
    assert values["general.check_updates"] is False


def test_broken_file_falls_back_and_is_kept():
    config = paths.config_dir()
    config.mkdir(parents=True)
    (config / "settings.toml").write_text("this is [not toml", encoding="utf-8")
    store = SettingsStore()
    assert store.problems and store.values()["appearance.theme"] == "amber"
    store.update({"appearance.theme": "dino"})
    assert (config / "settings.toml.broken").read_text(encoding="utf-8") == "this is [not toml"


def test_a_setting_that_moved_is_read_from_its_old_place():
    config = paths.config_dir()
    config.mkdir(parents=True)
    (config / "settings.toml").write_text('[tracks]\ntitle_service = "tvmaze"\n', encoding="utf-8")
    store = SettingsStore()
    assert store.values()["metadata.title_service"] == "tvmaze" and not store.problems
    store.update({"appearance.theme": "dino"})
    text = store.path.read_text(encoding="utf-8")
    assert "[metadata]" in text and "[tracks]" not in text


def test_invalid_saved_value_uses_default():
    config = paths.config_dir()
    config.mkdir(parents=True)
    (config / "settings.toml").write_text('[appearance]\ntheme = "gone"\n[future]\nthing = 1\n', encoding="utf-8")
    store = SettingsStore()
    assert store.values()["appearance.theme"] == "amber"
    assert len(store.problems) == 1
