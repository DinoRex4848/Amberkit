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


def test_shortcuts_persist_unbind_and_reset():
    store = SettingsStore()
    bindings = {f"keyboard.{item['id']}": item["keys"] for item in store.schema.shortcuts}
    assert len(bindings) == len(store.schema.shortcuts)
    assert store.values().items() >= bindings.items()
    store.update({"keyboard.rescan": "Shift+Ctrl+r", "keyboard.open_folder": "", "appearance.theme": "dino"})
    again = SettingsStore()
    assert again.values()["keyboard.rescan"] == "Ctrl+Shift+R"
    assert again.values()["keyboard.open_folder"] == ""
    assert "section_work" not in again.path.read_text(encoding="utf-8")
    reset = again.reset("keyboard")
    assert reset["keyboard.rescan"] == "F5" and reset["keyboard.open_folder"] == "Ctrl+O"
    assert reset["appearance.theme"] == "dino"
    assert "[keyboard]" not in again.path.read_text(encoding="utf-8")


def test_shortcut_conflicts_checked_as_one_change():
    store = SettingsStore()
    original = store.values()
    with pytest.raises(SettingsError, match="Open folder.*Rescan folder"):
        store.update({"keyboard.rescan": "Ctrl+o", "appearance.theme": "dino"})
    assert store.values() == original and not store.path.exists()
    store.update({"keyboard.rescan": "Ctrl+O", "keyboard.open_folder": "F5"})
    assert SettingsStore().values() == store.values()
    store.update({"keyboard.rescan": "", "keyboard.open_folder": ""})
    assert SettingsStore().values() == store.values()


@pytest.mark.parametrize("bad", [True, 1, [], "Ctrl", "Ctrl+", "A+B", "Ctrl+Ctrl+R", "F25",
                                  "Escape", "Tab", "Alt+F4", "Shift+F10", " ", "Ctrl+\n"])
def test_invalid_shortcut(bad):
    with pytest.raises(SettingsError, match="Invalid shortcut"):
        SettingsStore().update({"keyboard.rescan": bad})


def test_read_conflicting_manual_edits():
    config = paths.config_dir()
    config.mkdir(parents=True)
    (config / "settings.toml").write_text(
        '[keyboard]\nrescan = "Ctrl+O"\nsection_work = "F5"\nsection_library = "Alt+Plus"\n', encoding="utf-8"
    )
    store = SettingsStore()
    assert len(store.problems) == 2
    assert store.values()["keyboard.rescan"] == "F5"
    assert store.values()["keyboard.section_work"] == "1"
    assert store.values()["keyboard.section_library"] == "Alt+Plus"


def test_shortcuts_import_and_export():
    store = SettingsStore()
    store.update({"keyboard.rescan": "Alt+É", "keyboard.open_folder": "", "appearance.theme": "dino"})
    text = store.export_shortcuts()
    assert "appearance" not in text and "prompts" not in text
    original = store.reset("keyboard")
    changes = store.preview_shortcuts("\ufeff" + text)
    assert len(changes) == len(store.schema.shortcuts)
    assert changes["keyboard.open_folder"] == "" and changes["keyboard.rescan"] == "Alt+É"
    assert store.values() == original
    store.update(changes)
    partial = store.preview_shortcuts('[keyboard]\nsection_library = "Shift+Plus"')
    assert store.update(partial)["keyboard.rescan"] == "Alt+É"
    assert SettingsStore().values()["keyboard.section_library"] == "Shift+Plus"


@pytest.mark.parametrize("bad", ["[", "[keyboard]", "keyboard = 10", '[keyboard]\nrescan = "Ctrl+O"',
                                  '[keyboard]\nrescan = "R"\nunknown = "K"', '[keyboard]\nopen_folder = true',
                                  '[keyboard]\nrescan = "J"\n[appearance]\ntheme = "dino"', " " * 65537])
def test_bad_shortcut_file_does_not_change_settings(bad):
    store = SettingsStore()
    original = store.update({"keyboard.section_library": "Alt+2"})
    with pytest.raises(SettingsError):
        store.preview_shortcuts(bad)
    assert store.values() == SettingsStore().values() == original


def test_failed_shortcut_reassignment_keeps_both_bindings(monkeypatch):
    store = SettingsStore()
    original = store.update({"keyboard.open_folder": "Ctrl+L"})

    def read_only(_values):
        raise PermissionError("read-only")

    monkeypatch.setattr(store, "_save", read_only)
    with pytest.raises(SettingsError, match="could not be saved"):
        store.update({"keyboard.open_folder": "", "keyboard.rescan": "Ctrl+L"})
    assert store.values() == SettingsStore().values() == original
