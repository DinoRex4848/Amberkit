"""VS filters: saved pieces of VapourSynth script that work on the video in a layer.

A filter file (TOML) holds the script, the settings it shows as sliders,
switches and lists, and what it needs. Built-in filters live in
``data/filters``; the user's own in ``<data folder>/filters``. Built-in and
user filters are the same kind of file, so anything Amberkit ships can be made
by hand (rule 6).

A recipe keeps its own **copy** of each filter it uses (script and settings),
with a note of which saved filter and version it came from. Editing the saved
filter later does not change a recipe silently: Amberkit asks (prompts
``filter_updated`` and ``queue_uses_edit``).

The script receives the picture as ``clip`` and leaves its result in
``clip``. Each setting is a variable of the same name. ``core`` and ``vs`` are
there as in any VapourSynth script.
"""
from __future__ import annotations

import ast
import copy
import functools
import keyword
from pathlib import Path
from typing import Any

from . import library, paths

store = library.Store("VS filter", lambda: paths.builtin_data() / "filters", lambda: paths.data_dir() / "filters",
                      header="# An Amberkit VS filter. See docs/how-it-works/vs-filters.md.\n\n")

FilterError = library.LibraryError
KINDS = ("number", "toggle", "choice")
#: What a filter can ask its picture to be given as.
FORMATS = ("any", "yuv16")
CUSTOM_HELP = ("Your own VapourSynth script. It gets the picture as clip and leaves its result in clip; core and vs "
               "are there as usual. Double-click to edit it.")


def _setting(raw: dict[str, Any]) -> dict[str, Any]:
    """A filter setting in the shape a layer uses: its definition plus its current value."""
    kind = raw.get("kind") if raw.get("kind") in KINDS else "number"
    out: dict[str, Any] = {"id": str(raw["id"]), "label": str(raw.get("label") or raw["id"]), "kind": kind,
                           "min": raw.get("min", 0), "max": raw.get("max", 100), "step": raw.get("step", 1)}
    default = raw.get("value", raw.get("default"))
    if kind == "toggle":
        out["value"] = bool(default)
        if raw.get("preview_source") is True:
            out["preview_source"] = True
    elif kind == "choice":
        out["options"] = []
        for option in raw.get("options", []):
            if not isinstance(option, dict) or "value" not in option:
                continue
            choice: dict[str, Any] = {"value": str(option["value"]), "label": str(option.get("label") or option["value"])}
            if option.get("help"):
                choice["help"] = str(option["help"])
            if option.get("needs_model"):
                choice["needs_model"] = True
            out["options"].append(choice)
        values = [o["value"] for o in out["options"]]
        out["value"] = str(default) if str(default) in values else (values[0] if values else "")
    else:
        out["value"] = default if isinstance(default, (int, float)) and not isinstance(default, bool) else out["min"]
    if raw.get("help"):
        out["help"] = str(raw["help"])
    condition = raw.get("show_if")
    if isinstance(condition, dict) and condition and all(
        isinstance(k, str) and k.isidentifier() and isinstance(v, str) for k, v in condition.items()
    ):
        out["show_if"] = dict(condition)
    return out


def script_settings(layer: dict) -> list[dict]:
    """Preview controls stay in the recipe but never enter script arguments or output tags."""
    return [s for s in layer.get("settings", []) if not s.get("preview_source")]


def correct_source_preview(layer: dict) -> bool:
    """A hidden preview switch must not carry over to a different mode."""
    settings = layer.get("settings", [])
    values = {s["id"]: s["value"] for s in settings}
    return any(s.get("preview_source") and s["value"]
               and all(values.get(k) == v for k, v in s.get("show_if", {}).items()) for s in settings)


def needs_model(layer: dict) -> bool:
    """A filter can use the model input in every mode or only in selected choices."""
    return bool(layer.get("needs_model")) or any(
        option.get("needs_model") and option["value"] == setting["value"]
        for setting in layer.get("settings", []) if setting.get("kind") == "choice"
        for option in setting.get("options", [])
    )


def check_setting_ids(settings: list[dict[str, Any]]) -> None:
    seen: set[str] = set()
    for s in settings:
        sid = str(s.get("id", "")) if isinstance(s, dict) else ""
        if not sid.isidentifier() or keyword.iskeyword(sid) or sid in (
            "clip", "core", "vs", "before", "original", "source_xyz",
        ):
            raise FilterError(f"A setting's name must be a plain name usable in the script (letters, digits and "
                              f"_, not starting with a digit, and not a Python word), not {sid!r}.")
        if sid in seen:
            raise FilterError(f"Two settings are both called {sid}. Give each its own name.")
        seen.add(sid)


def layer_from(item: library.Item, values: dict[str, Any] | None = None) -> dict[str, Any]:
    """A recipe layer for the saved filter ``item``: a copy of its script and settings."""
    data = item.data
    values = values or {}
    if item.builtin and values:
        # Older recipes can name a built-in filter and supply just its setting values.
        for old, new in (("colour", "color"), ("colour_only", "color_only")):
            if old in values and new not in values:
                values = {**values, new: values[old]}
    settings = [_setting({**s, **({"value": values[s["id"]]} if s.get("id") in values else {})})
                for s in data.get("settings", []) if isinstance(s, dict) and s.get("id")]
    return {
        "type": "filter",
        "filter": item.id,
        "version": int(data.get("version", 1)),
        "builtin": item.builtin,
        "title": item.name,
        "category": str(data.get("category") or ""),
        "help": str(data.get("description") or ""),
        "code": str((data.get("script") or {}).get("code") or "").strip("\n"),
        "settings": settings,
        "requires": [str(r) for r in data.get("requires", [])],
        "format": data.get("format") if data.get("format") in FORMATS else "any",
        "keeps_size": bool(data.get("keeps_size", False)),
        "bypass": str(data.get("bypass") or ""),
        "deinterlaces": bool(data.get("deinterlaces", False)),
        "needs_model": bool(data.get("needs_model", False)),
        "enabled": True,
        "summary": "",
    }


def custom_layer() -> dict[str, Any]:
    """A new Custom script layer: a one-off script that lives in its recipe until saved as a filter."""
    return {"type": "filter", "filter": "", "version": 0, "builtin": False, "title": "Custom script",
            "category": "Custom", "help": CUSTOM_HELP, "code": "# The picture arrives as clip.\nclip = clip\n",
            "settings": [], "requires": [], "format": "any", "keeps_size": False, "bypass": "",
            "deinterlaces": False, "needs_model": False, "enabled": True, "summary": ""}


# Script trust and output fingerprints both depend on the exact script text. Keep the original
# filter IDs and limit the spelling update to the built-in versions shipped with the old wording.
_SPELLING_VERSIONS = {"crop": 1, "deband": 1, "denoise-strong": 1, "deep-clean": 2, "grain": 1, "dcp-colour": 1}


def _shipped_item(path: Path) -> library.Item:
    """Read migration templates only from the application package."""
    data = store.read_file(path)
    return library.Item(path.stem, data["name"], data["description"], True, path, data)


@functools.cache
def preview_crop_origins() -> dict[str, tuple[str, str]]:
    """Local names for the actual crop offsets, keyed by the exact shipped script.

    This also covers older recipe copies without changing their code or output identity.
    Never interpret a recipe's own metadata as Python.
    """
    origins = {}
    for path in (paths.builtin_data() / "filters").glob("*.toml"):
        try:
            script = store.read_file(path).get("script", {})
        except FilterError:
            continue
        names = script.get("crop_origin")
        if isinstance(names, list) and len(names) == 2 and all(isinstance(n, str) and n.isidentifier() for n in names):
            origins[script["code"].strip("\n")] = (names[0], names[1])
    return origins


@functools.cache
def _spelling_changes() -> dict[str, tuple[dict, dict]]:
    """Exact before/after pairs from the read-only built-ins."""
    def previous(text: str) -> str:
        return (text.replace("color", "colour").replace("Color", "Colour")
                .replace("neighboring", "neighbouring").replace("cleanup", "clean-up"))

    changes = {}
    for fid, version in _SPELLING_VERSIONS.items():
        folder = "legacy" if fid == "dcp-colour" else "filters"
        path = paths.builtin_data() / folder / f"{fid}.toml"
        try:
            item = _shipped_item(path)
        except FilterError:
            continue
        if item.data.get("version") != version:
            continue
        current = layer_from(item)
        old = copy.deepcopy(current)
        for key in ("title", "category", "help", "code"):
            old[key] = previous(current[key])
        for setting in old["settings"]:
            for key in ("id", "label", "help"):
                if key in setting:
                    setting[key] = previous(setting[key])
        changes[fid] = old, current
    return changes


def _matches(layer: dict, template: dict) -> bool:
    settings = layer.get("settings", [])
    return (layer.get("code") == template["code"] and len(settings) == len(template["settings"])
            and all(isinstance(s, dict) and s.get("id") == ref["id"] for s, ref in zip(settings, template["settings"])))


def _refresh_spelling(layer: dict) -> None:
    """Update only stock text. An edited script or setting name keeps the entire original copy."""
    pair = _spelling_changes().get(str(layer.get("filter")))
    if not pair or layer.get("version") != pair[0]["version"] or not _matches(layer, pair[0]):
        return
    old, current = pair
    for key in ("title", "category", "help", "code"):
        if layer.get(key) == old[key]:
            layer[key] = current[key]
    for setting, before, after in zip(layer["settings"], old["settings"], current["settings"]):
        for key in ("id", "label", "help"):
            if key in before and setting.get(key) == before[key]:
                setting[key] = after[key]


def legacy_scripts() -> list[str]:
    """Copies with custom controls may still use the original built-in script."""
    return [template["code"] for template in _spelling_changes().get("dcp-colour", ())]


@functools.cache
def _preserve_colors() -> library.Item:
    return _shipped_item(paths.builtin_data() / "filters" / "preserve-colors.toml")


def _upgrade_dcp(layer: dict) -> dict:
    """Move stock DCP copies to the combined filter. Leave customized scripts and controls alone."""
    pair = _spelling_changes().get("dcp-colour")
    if not pair or not _matches(layer, pair[1]):
        return layer
    template = pair[1]
    for key in ("version", "format", "bypass", "keeps_size", "needs_model", "requires", "deinterlaces"):
        if layer[key] != template[key]:
            return layer
    for setting, ref in zip(layer["settings"], template["settings"]):
        if {**setting, "value": ref["value"]} != ref:
            return layer
    values = {s["id"]: s["value"] for s in layer["settings"]}
    upgraded = layer_from(_preserve_colors(), {**values, "mode": "dcp"})
    for key in ("id", "enabled", "title", "category", "help"):
        if key in layer and layer[key] != template.get(key):
            upgraded[key] = layer[key]
    return upgraded


def fingerprint_layer(layer: dict) -> dict:
    """Use the original script and setting IDs for existing output tags, preserving the actual values."""
    layer = {**layer, "settings": script_settings(layer)}
    if layer.get("filter") == "preserve-colors":
        template = layer_from(_preserve_colors())
        template["settings"] = script_settings(template)
        if template["version"] != 1 or not _matches(layer, template):
            return layer
        mode, strength, color = layer["settings"]
        if mode.get("value") != "dcp":
            return {**layer, "settings": [mode, strength]}  # Hidden toggle has no effect.
        if pair := _spelling_changes().get("dcp-colour"):
            old = pair[0]
            return {**layer, "filter": old["filter"], "code": old["code"],
                    "settings": [strength, {**color, "id": "colour_only"}]}
    pair = _spelling_changes().get(str(layer.get("filter")))
    if not pair or not _matches(layer, pair[1]):
        return layer
    old, _ = pair
    return {**layer, "code": old["code"], "settings": [
        {**s, "id": prior["id"]} for s, prior in zip(layer["settings"], old["settings"])
    ]}


def expand(layer: dict[str, Any]) -> dict[str, Any]:
    """A complete filter layer. A layer naming only its filter (as starter recipes do) gets that filter's
    script and settings; a layer with its own copy keeps it, with its settings put in shape."""
    if not layer.get("code") and layer.get("filter"):
        legacy_dcp = layer["filter"] == "dcp-colour"
        try:
            item = _preserve_colors() if legacy_dcp else store.find(str(layer["filter"]))
        except FilterError:
            out = {**custom_layer(), **layer, "title": str(layer.get("title") or layer["filter"]), "missing": True}
            out["help"] = f"The VS filter {layer['filter']} is not in your filters, so this layer has no script."
            return out
        values = dict(layer.get("values") or {})
        values.update({s["id"]: s.get("value") for s in layer.get("settings", []) if isinstance(s, dict)})
        if legacy_dcp:
            values["mode"] = "dcp"
        out = layer_from(item, values)
        out.update({k: layer[k] for k in ("id", "enabled") if k in layer})
        return out
    out = {**custom_layer(), **copy.deepcopy(layer)}
    values = dict(out.pop("values", None) or {})
    out["settings"] = [_setting({**s, **({"value": values[s["id"]]} if s.get("id") in values else {})})
                       for s in out.get("settings", []) if isinstance(s, dict) and s.get("id")]
    _refresh_spelling(out)
    if out["filter"] == "dcp-colour":
        out = _upgrade_dcp(out)
    elif out["filter"] == "preserve-colors":
        # Existing version 1 copies predate the preview switch. Keep their script and controls intact.
        template = layer_from(_preserve_colors())
        if out["version"] == template["version"] and _matches(out, {**template, "settings": script_settings(template)}):
            out["settings"].extend(s for s in template["settings"] if s.get("preview_source"))
    if out["format"] not in FORMATS:
        out["format"] = "any"
    return out


def compact_layer(layer: dict[str, Any]) -> dict[str, Any]:
    """What a recipe file keeps of a filter layer: the whole copy, but settings' values separate from their
    definitions only where that is shorter to read."""
    if layer.get("missing"):
        # Only the name of the filter it needs, so it comes back once the filter is installed.
        return {k: layer[k] for k in ("type", "id", "enabled", "filter", "title") if k in layer}
    keep = ("type", "id", "enabled", "filter", "version", "title", "category", "help", "code", "requires", "format",
            "keeps_size", "bypass", "deinterlaces", "needs_model", "declined")
    out = {k: layer[k] for k in keep if k in layer and layer[k] not in ("", [], None)}
    out["keeps_size"] = bool(layer.get("keeps_size"))
    out["settings"] = [{k: v for k, v in s.items() if k != "value"} | {"default": s["value"]}
                       for s in layer.get("settings", [])]
    return out


def summary(layer: dict[str, Any]) -> str:
    """The card text: the first setting's value, as Amberkit shows Recover Detail's."""
    s = (layer.get("settings") or [None])[0]
    if not s:
        return ""
    if s["kind"] == "toggle":
        return "On" if s["value"] else "Off"
    if s["kind"] == "choice":
        return next((o["label"] for o in s.get("options", []) if o["value"] == s["value"]), str(s["value"]))
    return f"{s['value']:g}" if isinstance(s["value"], float) else str(s["value"])


def check_code(code: str) -> str:
    """A plain-language problem with a script's Python syntax, or ""."""
    try:
        ast.parse(code)
    except SyntaxError as exc:
        return f"Line {exc.lineno}: {exc.msg}."
    return ""


# ---------------------------------------------------------------- the user's filters


def list_filters() -> tuple[list[dict[str, Any]], list[str]]:
    items, problems = store.items()
    out = []
    for item in items:
        try:
            out.append({**item.to_dict(), "category": str(item.data.get("category") or ""),
                        "version": int(item.data.get("version", 1)), "layer": layer_from(item)})
        except (KeyError, TypeError, ValueError) as exc:
            problems.append(f"{item.path.name} is not a usable VS filter ({exc}).")
    return out, problems


def save(layer: dict[str, Any], name: str, *, category: str = "", description: str = "",
         overwrite_id: str = "") -> library.Item:
    """Save a layer's script and settings as a filter. ``overwrite_id`` updates the user's own filter, raising
    its version so recipes with an older copy can be offered the new one."""
    problem = check_code(str(layer.get("code") or ""))
    if problem:
        raise FilterError(f"The script has a mistake. {problem}")
    check_setting_ids(layer.get("settings", []))
    version = 1
    if overwrite_id:
        old = store.find(overwrite_id)
        if old.builtin:
            raise FilterError(f"{old.name} is built in. Save your changes as a new filter.")
        version = int(old.data.get("version", 1)) + 1
    data = {
        "category": category or str(layer.get("category") or "Custom"),
        "description": description or str(layer.get("help") or ""),
        "version": version,
        "requires": [str(r) for r in layer.get("requires", [])],
        "format": layer.get("format") if layer.get("format") in FORMATS else "any",
        "keeps_size": bool(layer.get("keeps_size")),
        **({"bypass": layer["bypass"]} if layer.get("bypass") else {}),
        **({"deinterlaces": True} if layer.get("deinterlaces") else {}),
        **({"needs_model": True} if layer.get("needs_model") else {}),
        "settings": [{k: v for k, v in s.items() if k != "value"} | {"default": s["value"]}
                     for s in layer.get("settings", [])],
        "script": {"code": str(layer.get("code") or "").strip("\n") + "\n"},
    }
    if data["description"] == CUSTOM_HELP:
        data["description"] = ""
    return store.write(name, data, overwrite=bool(overwrite_id), item_id=overwrite_id)


def import_file(path: Path) -> library.Item:
    data = store.read_file(path)
    layer_from(library.Item("x", "x", "", False, path, data))  # refuses a file that is not a filter
    return store.write(store.free_name(str(data.get("name") or path.stem)), data)


def newer(layer: dict[str, Any]) -> library.Item | None:
    """The saved filter this layer was copied from, when it now has a newer version."""
    if not layer.get("filter"):
        return None
    try:
        item = store.find(str(layer["filter"]))
    except FilterError:
        return None
    version = int(item.data.get("version", 1))
    if version > int(layer.get("version") or 0) and version != int(layer.get("declined") or 0):
        return item
    return None
