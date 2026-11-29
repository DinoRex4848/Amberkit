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
    simple, problem = encode.simple_from(enc.get("simple"))
    if problem:
        raise library.LibraryError(problem)
    advanced = enc.get("mode") == "advanced"
    title, summary = ("Advanced", "FFmpeg arguments") if advanced else encode.summary(simple)
    return {"enabled": True, "title": title, "summary": summary, "mode": "advanced" if advanced else "simple",
            "simple": simple, "advanced": str(enc.get("advanced") or "")}


def list_profiles() -> tuple[list[dict[str, Any]], list[str]]:
    """Every profile that can be used, and a message for each file that cannot (one bad file must not
    hide the others)."""
    items, problems = store.items()
    out = []
    for i in items:
        try:
            out.append({**i.to_dict(), "encode": encode_part(i.data)})
        except (library.LibraryError, encode.EncodeError, TypeError, ValueError, KeyError) as exc:
            problems.append(f"The encoder profile {i.name} cannot be used: {exc}")
    return out, problems


def save(part: dict[str, Any], name: str, description: str = "", *, overwrite: bool = False) -> library.Item:
    data = {"description": description,
            "encode": {"mode": part.get("mode", "simple"), "simple": part.get("simple") or {},
                       **({"advanced": part["advanced"]} if part.get("advanced") else {})}}
    return store.write(name, data, overwrite=overwrite)


def import_file(path: Path) -> library.Item:
    data = store.read_file(path)
    try:
        encode_part(data)  # check it before it is saved
    except (encode.EncodeError, TypeError, ValueError, KeyError) as exc:
        raise library.LibraryError(f"{path.name} is not an encoder profile Amberkit can use: {exc}") from exc
    return store.write(store.free_name(str(data.get("name") or path.stem)), data)
