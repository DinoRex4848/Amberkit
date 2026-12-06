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
    elif kind == "choice":
        out["options"] = [{"value": str(o["value"]), "label": str(o.get("label") or o["value"])}
                          for o in raw.get("options", []) if isinstance(o, dict) and "value" in o]
        values = [o["value"] for o in out["options"]]
        out["value"] = str(default) if str(default) in values else (values[0] if values else "")
    else:
        out["value"] = default if isinstance(default, (int, float)) and not isinstance(default, bool) else out["min"]
    if raw.get("help"):
        out["help"] = str(raw["help"])
    return out


def check_setting_ids(settings: list[dict[str, Any]]) -> None:
    seen: set[str] = set()
    for s in settings:
        sid = str(s.get("id", "")) if isinstance(s, dict) else ""
        if not sid.isidentifier() or keyword.iskeyword(sid) or sid in ("clip", "core", "vs", "before", "original"):
            raise FilterError(f"A setting's name must be a plain name usable in the script (letters, digits and "
                              f"_, not starting with a digit, and not a Python word), not {sid!r}.")
        if sid in seen:
            raise FilterError(f"Two settings are both called {sid}. Give each its own name.")
        seen.add(sid)


def layer_from(item: library.Item, values: dict[str, Any] | None = None) -> dict[str, Any]:
    """A recipe layer for the saved filter ``item``: a copy of its script and settings."""
    data = item.data
    values = values or {}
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


def expand(layer: dict[str, Any]) -> dict[str, Any]:
    """A complete filter layer. A layer naming only its filter (as starter recipes do) gets that filter's
    script and settings; a layer with its own copy keeps it, with its settings put in shape."""
    if not layer.get("code") and layer.get("filter"):
        try:
            item = store.find(str(layer["filter"]))
        except FilterError:
            out = {**custom_layer(), **layer, "title": str(layer.get("title") or layer["filter"]), "missing": True}
            out["help"] = f"The VS filter {layer['filter']} is not in your filters, so this layer has no script."
            return out
        values = dict(layer.get("values") or {})
        values.update({s["id"]: s.get("value") for s in layer.get("settings", []) if isinstance(s, dict)})
        out = layer_from(item, values)
        out.update({k: layer[k] for k in ("id", "enabled") if k in layer})
        return out
    out = {**custom_layer(), **copy.deepcopy(layer)}
    values = dict(out.pop("values", None) or {})
    out["settings"] = [_setting({**s, **({"value": values[s["id"]]} if s.get("id") in values else {})})
                       for s in out.get("settings", []) if isinstance(s, dict) and s.get("id")]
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
