"""Encoder profiles: a saved Encode part (encoder, quality, speed, depth, or Advanced arguments).

Kept like recipes (see ``library``): built-in profiles in ``data/profiles``,
the user's own in ``<data folder>/profiles``. Loading a profile into a recipe
copies its settings; the recipe does not follow later changes to the profile.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from . import encode, library, paths

store = library.Store("encoder profile", lambda: paths.builtin_data() / "profiles",
                      lambda: paths.data_dir() / "profiles",
                      header="# An Amberkit encoder profile. See docs/how-it-works/recipes.md.\n\n")


def encode_part(data: dict[str, Any]) -> dict[str, Any]:
    """A complete Encode part from a profile file (switched on)."""
    enc = data.get("encode") or {}
    simple = {**encode.default_simple(str((enc.get("simple") or {}).get("encoder") or "av1")),
              **(enc.get("simple") or {})}
    advanced = enc.get("mode") == "advanced"
    title, summary = ("Advanced", "FFmpeg arguments") if advanced else encode.summary(simple)
    return {"enabled": True, "title": title, "summary": summary, "mode": "advanced" if advanced else "simple",
            "simple": simple, "advanced": str(enc.get("advanced") or "")}


def list_profiles() -> list[dict[str, Any]]:
    items, _ = store.items()
    return [{**i.to_dict(), "encode": encode_part(i.data)} for i in items]


def save(part: dict[str, Any], name: str, description: str = "", *, overwrite: bool = False) -> library.Item:
    data = {"description": description,
            "encode": {"mode": part.get("mode", "simple"), "simple": part.get("simple") or {},
                       **({"advanced": part["advanced"]} if part.get("advanced") else {})}}
    return store.write(name, data, overwrite=overwrite)


def import_file(path: Path) -> library.Item:
    data = store.read_file(path)
    return store.write(store.free_name(str(data.get("name") or path.stem)), data)
