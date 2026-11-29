"""A file's track arrangement: which of its audio and subtitle tracks go into the output, in what order,
under what name and language, and which are marked default or forced; and whether its fonts and chapters
are kept.

An arrangement is a list of choices, one per track, in output order (audio first, then subtitles, then
fonts and chapters)::

    {"id": "a2", "keep": True, "name": "English 5.1", "lang": "eng", "default": True, "forced": False}

``id`` is the track in the source (``a2`` is its second audio track, see ``pipeline.track_id``; ``f`` is
every attachment, ``c`` the chapters). Files whose tracks match share a layout in Tracks & names, and an
edit there gives every file of that layout in the group the same arrangement. Each file keeps its own in
the project file, so moving a file between groups never changes another group's files.
"""
from __future__ import annotations

import re
from typing import Any

from .probe import MediaInfo, language_code

KINDS = ("Audio", "Subtitles")
_CODE = re.compile(r"^[a-z]{3}$")


def track_id(kind: str, n: int) -> str:
    """``a1`` for Audio 1, ``s2`` for Subtitles 2."""
    return f"{kind[0].lower()}{n}"


def source_arrangement(info: MediaInfo) -> list[dict[str, Any]]:
    """The file as it is: every track kept, in its own order, with its own names, languages and flags."""
    out: list[dict[str, Any]] = []
    for kind in KINDS:
        for t in info.tracks:
            if t.kind == kind:
                out.append({"id": track_id(t.kind, t.n), "keep": True, "name": t.title, "lang": t.code,
                            "default": t.default, "forced": t.forced})
    if info.attachments:
        out.append({"id": "f", "keep": True})
    if info.chapters:
        out.append({"id": "c", "keep": True})
    return out


def default_arrangement(info: MediaInfo) -> list[dict[str, Any]]:
    """Where a file starts in Tracks & names, and what Reset goes back to: every track kept in its own
    order with its own names and languages; the first audio and the first subtitle track are the default
    ones, and nothing is forced. (Sources often mark several tracks default, or none.)"""
    out = source_arrangement(info)
    first: set[str] = set()
    for choice in out:
        kind = choice["id"][:1]
        if kind in ("a", "s"):
            choice["default"] = kind not in first
            choice["forced"] = False
            first.add(kind)
    return out


def _kind_rank(track: str) -> int:
    return {"a": 0, "s": 1, "f": 2, "c": 3}.get(track[:1], 4)


def arrangement_of(info: MediaInfo, saved: Any = None, drop: Any = ()) -> list[dict[str, Any]]:
    """A complete arrangement for ``info`` from a saved or given one, which may be partial or come from a
    file (anything malformed is ignored): tracks it names come in its order with its choices, tracks it
    leaves out start as ``default_arrangement`` has them, and tracks the file does not have are dropped from it. ``drop`` (track ids,
    the older way of saving unticked tracks) unticks those tracks."""
    base = {c["id"]: c for c in default_arrangement(info)}
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in saved if isinstance(saved, list) else []:
        if not isinstance(item, dict) or item.get("id") not in base or item["id"] in seen:
            continue
        track = item["id"]
        seen.add(track)
        choice = dict(base[track])
        if isinstance(item.get("keep"), bool):
            choice["keep"] = item["keep"]
        if "name" in choice:  # audio and subtitles: fonts and chapters are only kept or not
            if isinstance(item.get("name"), str):
                choice["name"] = " ".join(item["name"].split())[:200]
            if isinstance(item.get("lang"), str) and _CODE.match(item["lang"].strip().lower()):
                choice["lang"] = item["lang"].strip().lower()
            for flag in ("default", "forced"):
                if isinstance(item.get(flag), bool):
                    choice[flag] = item[flag]
        out.append(choice)
    out += [dict(c) for t, c in base.items() if t not in seen]
    dropped = {str(d) for d in drop} if isinstance(drop, (list, tuple, set, frozenset)) else set()
    for choice in out:
        if choice["id"] in dropped:
            choice["keep"] = False
    # Audio stays before subtitles, and fonts and chapters at the end, whatever order was given.
    out.sort(key=lambda c: _kind_rank(c["id"]))
    return out


def dropped(arrangement: list[dict[str, Any]]) -> frozenset[str]:
    """The tracks left out."""
    return frozenset(c["id"] for c in arrangement if not c.get("keep", True))


def is_changed(info: MediaInfo, arrangement: list[dict[str, Any]]) -> bool:
    """Whether the arrangement differs from where the file starts (``default_arrangement``)."""
    return arrangement != default_arrangement(info)


def same_language(a: str, b: str) -> bool:
    return language_code(a) == language_code(b)
