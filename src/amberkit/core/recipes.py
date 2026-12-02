"""Recipes as files: the starter recipes Amberkit ships, and the user's own.

A recipe file is TOML with the five parts in their fixed order (video layers,
tracks, encode, metadata, output). Built-in recipes live in ``data/recipes`` and
are read-only; the user's are in ``<data folder>/recipes``, one file each, so
sharing a recipe is copying a file (rule 6).

Files hold only what the user chose. Titles, help texts and summaries that
Amberkit can work out again are left out when saving and filled in when
loading (:func:`normalize`), so an old recipe file picks up better wording
from a newer Amberkit.
"""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from . import encode, filters, library, paths

#: Recipe file format. Raised when a change needs old files read differently.
FORMAT = 1
RecipeError = library.LibraryError


#: The layer kinds that are part of Amberkit itself. Filter layers come from filter files.
LAYER_KINDS: dict[str, dict[str, Any]] = {
    "model": {
        "title": "Model",
        "help": "Upscales with an AI model. The engine for it is built on this computer the first time.",
        "settings": [],
    },
    "recover": {
        "title": "Recover Detail",
        "help": "Mixes the brightness of the picture before the model back into the result, which softens "
                "over-sharpened texture. 0 removes this layer from the job.",
        "settings": [{"id": "amount", "label": "Amount", "kind": "number", "min": 0, "max": 100, "step": 1,
                      "value": 20}],
    },
}


def parts_on(raw: dict[str, Any]) -> tuple[bool, bool]:
    """Whether Tracks and Metadata are on. Recipes before the split had one "tracks" part with two cards
    ("t1" audio and subtitles, "t2" episode names), each with its own switch."""
    tracks = raw.get("tracks") or {}
    tracks_on = bool(tracks.get("enabled", True))
    items = {i.get("id"): bool(i.get("enabled", True)) for i in tracks.get("items", []) if isinstance(i, dict)}
    metadata = raw.get("metadata")
    if isinstance(metadata, dict):
        metadata_on = bool(metadata.get("enabled", True))
    else:
        metadata_on = tracks_on and items.get("t2", True)
    return tracks_on and items.get("t1", True), metadata_on


# ---------------------------------------------------------------- shape


def _layer(raw: dict[str, Any], n: int) -> dict[str, Any]:
    layer = copy.deepcopy(raw)
    kind = str(layer.get("type") or "filter")
    layer["type"] = kind
    layer.setdefault("id", f"{kind}-{n}")
    layer["enabled"] = bool(layer.get("enabled", True))
    known = LAYER_KINDS.get(kind)
    if known:
        layer["title"] = known["title"]
        layer["help"] = known["help"]
        # Settings come from Amberkit; only their values come from the file.
        values = {s.get("id"): s.get("value") for s in layer.get("settings", []) if isinstance(s, dict)}
        values.update(layer.pop("values", {}) or {})
        layer["settings"] = [{**s, "value": values.get(s["id"], s["value"])} for s in known["settings"]]
        if kind == "model":
            layer.setdefault("model", "")
    else:
        layer = {**filters.expand(layer), "id": layer["id"], "enabled": layer["enabled"]}
    layer.setdefault("summary", "")
    return layer


def normalize(raw: dict[str, Any], *, name: str = "") -> dict[str, Any]:
    """A complete recipe in the shape the window uses, from a file or an older version."""
    video = raw.get("video") or {}
    enc = raw.get("encode") or {}
    output = raw.get("output") or {}

    simple, _ = encode.simple_from(enc.get("simple"))
    try:
        title, summary = encode.summary(simple)
    except encode.EncodeError:
        title, summary = "Encode", ""
    if enc.get("mode") == "advanced":
        title, summary = "Advanced", "FFmpeg arguments"

    tracks_on, metadata_on = parts_on(raw)
    return {
        "name": str(raw.get("name") or name or "Untitled recipe"),
        "description": str(raw.get("description") or ""),
        "video": {"enabled": bool(video.get("enabled", True)),
                  "layers": [_layer(layer, n) for n, layer in enumerate(video.get("layers", []), start=1)
                             if isinstance(layer, dict)]},
        "tracks": {"enabled": tracks_on},
        "encode": {"enabled": bool(enc.get("enabled", True)), "title": title, "summary": summary,
                   "mode": "advanced" if enc.get("mode") == "advanced" else "simple", "simple": simple,
                   "advanced": str(enc.get("advanced") or "")},
        "metadata": {"enabled": metadata_on},
        "output": {"container": str(output.get("container") or "MKV").upper(),
                   "folder": str(output.get("folder") or ""), "video_only": bool(output.get("video_only", False)),
                   "in_place": bool(output.get("in_place", False))},
    }


def compact(recipe: dict[str, Any]) -> dict[str, Any]:
    """What a recipe file keeps: the choices, not the texts Amberkit fills in."""
    r = normalize(recipe)
    layers = []
    for layer in r["video"]["layers"]:
        out = filters.compact_layer(layer)
        if layer["type"] in LAYER_KINDS:
            out = {"type": layer["type"], "enabled": layer["enabled"],
                   **({"model": layer.get("model", "")} if layer["type"] == "model" else {}),
                   **({"values": {s["id"]: s["value"] for s in layer["settings"]}} if layer["settings"] else {})}
        layers.append(library._clean(out))
    return library._clean({
        "format": FORMAT,
        "name": r["name"],
        "description": r["description"],
        "video": {"enabled": r["video"]["enabled"], "layers": layers},
        "tracks": {"enabled": r["tracks"]["enabled"]},
        "encode": {"enabled": r["encode"]["enabled"], "mode": r["encode"]["mode"], "simple": r["encode"]["simple"],
                   **({"advanced": r["encode"]["advanced"]} if r["encode"]["advanced"] else {})},
        "metadata": {"enabled": r["metadata"]["enabled"]},
        "output": {"container": r["output"]["container"], "video_only": r["output"]["video_only"],
                   **({"in_place": True} if r["output"]["in_place"] else {}),
                   **({"folder": r["output"]["folder"]} if r["output"]["folder"] else {})},
    })


# ---------------------------------------------------------------- files

store = library.Store("recipe", lambda: paths.builtin_data() / "recipes", lambda: paths.data_dir() / "recipes",
                      header="# An Amberkit recipe. See docs/how-it-works/recipes.md.\n\n")


def list_recipes() -> tuple[list[library.Item], list[str]]:
    return store.items()


def load(recipe_id: str) -> dict[str, Any]:
    item = store.find(recipe_id)
    recipe = normalize(item.data, name=item.name)
    recipe["source"] = {"id": item.id, "builtin": item.builtin}
    return recipe


def save(recipe: dict[str, Any], name: str, *, overwrite: bool = False, item_id: str = "") -> library.Item:
    """Save ``recipe`` as the user's recipe called ``name``; with ``item_id``, over that recipe of theirs."""
    return store.write(name, compact({**recipe, "name": name.strip()}), overwrite=overwrite, item_id=item_id)


def delete(recipe_id: str) -> None:
    store.delete(recipe_id)


def import_file(path: Path) -> library.Item:
    """Copy a recipe file someone shared into the user's recipes, under a name not yet taken."""
    recipe = normalize(store.read_file(path), name=path.stem)
    return save(recipe, store.free_name(recipe["name"]))
