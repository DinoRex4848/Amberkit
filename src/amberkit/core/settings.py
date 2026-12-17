"""Standing preferences.

The schema lives in ``data/settings.toml``; the user's values live in one
readable ``settings.toml`` in their config folder. Settings are addressed by
flat keys such as ``appearance.theme``. Prompt answers use
``prompts.<prompt id>`` with the value ``"ask"`` or one of the prompt's answers.
"""
from __future__ import annotations

import os
import shutil
import threading
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import tomli_w

from . import paths, themes

SETTINGS_FILE = "settings.toml"
#: Settings that moved to another category: their old keys are read as the new ones, and saved as those.
MOVED = {
    "tracks.title_service": "metadata.title_service",
    "tracks.title_service_key": "metadata.title_service_key",
}
MAX_TEXT = 4000
MODIFIERS = ("Ctrl", "Alt", "Shift")
KEY_NAMES = {
    "Space", "Plus", "Left", "Right", "Up", "Down", "Enter", "Backspace", "Delete",
    "Home", "End", "PageUp", "PageDown", "Insert", *(f"F{i}" for i in range(1, 25)),
}

# Kinds that hold a single value in the settings file.
VALUE_KINDS = {"choice", "recipe", "theme", "toggle", "number", "text", "folder"}


class SettingsError(ValueError):
    pass


@dataclass
class Schema:
    categories: list[dict]
    shortcuts: list[dict]
    prompts: list[dict]
    settings: dict[str, dict] = field(default_factory=dict)  # flat key -> setting

    def to_dict(self) -> dict:
        return {"categories": self.categories, "shortcuts": self.shortcuts, "prompts": self.prompts}


def _read_toml(path: Path) -> dict:
    # utf-8-sig: Windows editors often start a UTF-8 file with a byte-order mark.
    return tomllib.loads(path.read_text(encoding="utf-8-sig"))


def load_schema() -> Schema:
    base = paths.builtin_data()
    categories = _read_toml(base / "settings.toml")["category"]
    shortcuts = _read_toml(base / "shortcuts.toml")["shortcut"]
    prompts = _read_toml(base / "prompts.toml")["prompt"]
    schema = Schema(categories=categories, shortcuts=shortcuts, prompts=prompts)
    for cat in categories:
        for setting in cat.get("setting", []):
            setting.setdefault("wired", False)
            setting.setdefault("help", "")
            key = f"{cat['id']}.{setting['key']}"
            setting["id"] = key
            if setting["kind"] in VALUE_KINDS:
                schema.settings[key] = setting
    for shortcut in shortcuts:
        key = f"keyboard.{shortcut['id']}"
        shortcut["keys"] = _shortcut(shortcut["keys"])
        schema.settings[key] = {"id": key, "kind": "shortcut", "default": shortcut["keys"]}
    for prompt in prompts:
        key = f"prompts.{prompt['id']}"
        schema.settings[key] = {
            "id": key,
            "kind": "prompt",
            "default": "ask",
            "options": [{"value": "ask", "label": "Ask me"}, *prompt["answers"]],
        }
    _check_shortcuts(schema, defaults(schema))
    return schema


def defaults(schema: Schema) -> dict[str, Any]:
    return {key: s["default"] for key, s in schema.settings.items()}


def _shortcut(value: Any) -> str:
    """One key with optional modifiers, or the empty string to unbind."""
    if value == "":
        return ""
    if isinstance(value, str) and len(value) <= 40:
        *mods, name = value.split("+")
        if len(name) == 1 and len(name.upper()) == 1:
            name = name.upper()
        single = len(name) == 1 and name.isprintable() and not name.isspace()
        ordered = [mod for mod in MODIFIERS if mod in mods]
        if len(ordered) == len(mods) and (single or name in KEY_NAMES):
            keys = "+".join([*ordered, name])
            if keys not in ("Alt+F4", "Shift+F10"):
                return keys
    raise SettingsError("Choose one key, optionally with Ctrl, Alt or Shift. Esc, Tab, Alt+F4 and Shift+F10 are reserved.")


def _conflict(schema: Schema, values: dict[str, Any]) -> tuple[dict, dict] | None:
    seen = {}
    for shortcut in schema.shortcuts:
        keys = values[f"keyboard.{shortcut['id']}"]
        if keys and keys in seen:
            return seen[keys], shortcut
        seen[keys] = shortcut
    return None


def _check_shortcuts(schema: Schema, values: dict[str, Any]) -> None:
    if pair := _conflict(schema, values):
        a, b = pair
        keys = values[f"keyboard.{a['id']}"]
        raise SettingsError(f"{keys} is assigned to both “{a['label']}” and “{b['label']}”. Choose different keys.")


def validate(schema: Schema, key: str, value: Any) -> Any:
    """Return the value if it is valid for ``key``, else raise SettingsError."""
    setting = schema.settings.get(key)
    if setting is None:
        raise SettingsError(f"There is no setting called {key}.")
    kind = setting["kind"]
    if kind == "shortcut":
        try:
            return _shortcut(value)
        except SettingsError as exc:
            raise SettingsError(f"Invalid shortcut for {key}. {exc}") from exc
    elif kind in ("choice", "prompt"):
        allowed = [o["value"] for o in setting["options"]]
        if value not in allowed:
            raise SettingsError(f"{key} must be one of: {', '.join(map(str, allowed))}.")
    elif kind == "theme":
        known = [t.id for t in themes.list_themes()[0]]
        if value not in known:
            raise SettingsError(f"There is no theme called {value!r}.")
    elif kind == "toggle":
        if not isinstance(value, bool):
            raise SettingsError(f"{key} must be on or off.")
    elif kind == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise SettingsError(f"{key} must be a number.")
        lo, hi = setting.get("min"), setting.get("max")
        if (lo is not None and value < lo) or (hi is not None and value > hi):
            raise SettingsError(f"{key} must be between {lo} and {hi}.")
        if isinstance(setting["default"], int) and float(value).is_integer():
            value = int(value)
    elif kind == "recipe":
        # Any recipe id: one that is later deleted falls back to the built-in default when used.
        if not isinstance(value, str) or not value or len(value) > MAX_TEXT:
            raise SettingsError(f"{key} must be a recipe.")
    elif kind in ("text", "folder"):
        if not isinstance(value, str) or len(value) > MAX_TEXT:
            raise SettingsError(f"{key} must be text.")
    return value


class SettingsStore:
    """Thread-safe access to the user's settings file."""

    def __init__(self, schema: Schema | None = None, directory: Path | None = None):
        self.schema = schema or load_schema()
        self.directory = directory or paths.config_dir()
        self.path = self.directory / SETTINGS_FILE
        self.problems: list[str] = []
        self._lock = threading.Lock()
        self._unreadable = False
        self._values = self._load()

    def _load(self) -> dict[str, Any]:
        values = defaults(self.schema)
        if not self.path.exists():
            return values
        try:
            data = _read_toml(self.path)
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            if isinstance(exc, UnicodeDecodeError):
                exc = "it is not UTF-8 text"
            self._unreadable = True
            self.problems.append(
                f"Your settings file could not be read ({exc}). Defaults are in use; "
                f"the old file will be kept as {SETTINGS_FILE}.broken when settings are next saved."
            )
            return values
        for category, table in data.items():
            if not isinstance(table, dict):
                continue
            for name, value in table.items():
                key = f"{category}.{name}"
                key = MOVED.get(key, key)
                if key not in self.schema.settings:
                    continue  # Unknown keys from newer or older versions are ignored.
                try:
                    values[key] = validate(self.schema, key, value)
                except SettingsError as exc:
                    self.problems.append(f"{exc} The default is used instead.")
        # A manual edit can collide with a default. Restoring one key can in
        # turn expose a second collision. Preserve unrelated customizations.
        while pair := _conflict(self.schema, values):
            a, b = pair
            self.problems.append(f"“{a['label']}” and “{b['label']}” share a shortcut. Both use their defaults.")
            for item in pair:
                values[f"keyboard.{item['id']}"] = item["keys"]
        return values

    def values(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._values)

    def export_shortcuts(self) -> str:
        values = self.values()
        bindings = {s["id"]: values[f"keyboard.{s['id']}"] for s in self.schema.shortcuts}
        return tomli_w.dumps({"keyboard": bindings})

    def preview_shortcuts(self, text: str) -> dict[str, str]:
        """Validate an import without saving. Missing actions keep their current keys."""
        if len(text.encode("utf-8")) > 65536:
            raise SettingsError("Choose a shortcuts file of 64 KB or less.")
        try:
            data = tomllib.loads(text.removeprefix("\ufeff"))
        except (tomllib.TOMLDecodeError, RecursionError) as exc:
            raise SettingsError("Could not read the shortcuts. Choose a valid TOML file.") from exc
        table = data.get("keyboard")
        if len(data) != 1 or not isinstance(table, dict) or not table:
            raise SettingsError("Choose a shortcuts file containing only a [keyboard] section with shortcuts.")
        changes = {}
        for name, value in table.items():
            key = f"keyboard.{name}"
            if key not in self.schema.settings or self.schema.settings[key]["kind"] != "shortcut":
                raise SettingsError(f"Unknown shortcut “{name}”. Check the action names in the file.")
            changes[key] = validate(self.schema, key, value)
        _check_shortcuts(self.schema, {**self.values(), **changes})
        return changes

    def update(self, changes: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            checked = {key: validate(self.schema, key, value) for key, value in changes.items()}
            self._commit({**self._values, **checked})
            return dict(self._values)

    def reset(self, category: str) -> dict[str, Any]:
        with self._lock:
            prefix = category + "."
            reset = {k: s["default"] for k, s in self.schema.settings.items() if k.startswith(prefix)}
            if not reset:
                raise SettingsError(f"There is no settings category called {category}.")
            self._commit({**self._values, **reset})
            return dict(self._values)

    def _commit(self, values: dict[str, Any]) -> None:
        """Save ``values``, and keep them only if the file was written."""
        _check_shortcuts(self.schema, values)
        try:
            self._save(values)
        except OSError as exc:
            raise SettingsError(
                f"Your settings could not be saved ({exc.strerror or exc}). "
                f"Check that {self.path} is not read-only or open in another program."
            ) from exc
        self._values = values

    def _save(self, values: dict[str, Any]) -> None:
        """Write only values that differ from the defaults, atomically."""
        tables: dict[str, dict[str, Any]] = {}
        for key, value in values.items():
            if value != self.schema.settings[key]["default"]:
                category, name = key.split(".", 1)
                tables.setdefault(category, {})[name] = value
        self.directory.mkdir(parents=True, exist_ok=True)
        if self._unreadable and self.path.exists():
            shutil.copy2(self.path, self.path.with_name(SETTINGS_FILE + ".broken"))
            self._unreadable = False
        header = "# Amberkit settings. Only values changed from the defaults are listed.\n\n"
        partial = self.path.with_name(SETTINGS_FILE + ".partial")
        partial.write_text(header + tomli_w.dumps(tables), encoding="utf-8")
        os.replace(partial, self.path)
