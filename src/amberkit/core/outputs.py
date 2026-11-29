"""Existing outputs: what a new run can keep of an output a run before it made (rule 4, decision 20).

Every output carries a small **fingerprint** in two tags:

* ``AMBERKIT_VIDEO``: a hash of everything that makes its picture: the source's video, the active video
  layers and their settings, the encoder's arguments, the model precision and the trim.
* ``AMBERKIT_TRACKS``: a hash of which of the source's tracks it carries, in what order, and its container.

When a job's output already exists (or the file's last output, under the name it had before), Amberkit
compares, and takes the lightest way to the new output:

=========  ===========================================================================================
done       Same picture, same tracks, same names and flags: nothing to do, the job is skipped.
rename     As done, but the output is to have another file name: the file is renamed.
names      Same picture and tracks; only names, languages, default or forced flags or the title differ: the
           output is edited in place (mkvpropedit), in seconds. Without MKVToolNix, or for MP4: as reuse.
reuse      Same picture, other tracks: a remux takes the video from the existing output and the tracks
           from the source, so the picture is never made again. The new file replaces the old one.
full       No fingerprint, or another picture: the whole job runs.
=========  ===========================================================================================
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .probe import MediaInfo, language_code

TAG_VIDEO = "AMBERKIT_VIDEO"
TAG_TRACKS = "AMBERKIT_TRACKS"
#: Raised when what goes into a fingerprint changes meaning, so older outputs are not taken for new ones.
VERSION = 1

DONE, RENAME, NAMES, REUSE, FULL = "done", "rename", "names", "reuse", "full"


def _hash(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:20]


def _layer_key(layer: dict[str, Any]) -> dict[str, Any]:
    """What of a layer changes the picture: not its title, help or summary."""
    return {
        "type": layer.get("type"), "model": layer.get("model", ""), "filter": layer.get("filter", ""),
        "code": layer.get("code", ""), "format": layer.get("format", ""),
        "settings": {str(s.get("id")): s.get("value") for s in layer.get("settings", []) if isinstance(s, dict)},
    }


def fingerprint(info: MediaInfo, layers: list[dict[str, Any]], video_args: list[str], precision: str,
                trim: list[int] | None, arrangement: list[dict[str, Any]], drop: frozenset[str] | set[str],
                container: str) -> dict[str, str]:
    """The ``video`` and ``tracks`` hashes of a planned output (see the module's description)."""
    video = _hash({
        "v": VERSION,
        "source": {"codec": info.codec, "size": [info.width, info.height], "fps": str(info.fps),
                   "frames": info.frames, "pix_fmt": info.pix_fmt},
        "layers": [_layer_key(layer) for layer in layers],
        "encode": list(video_args),
        "precision": precision,
        "trim": list(trim) if trim else None,
    })
    kept = [c["id"] for c in arrangement if c.get("keep", True) and c["id"] not in drop]
    return {"video": video, "tracks": _hash({"v": VERSION, "tracks": kept, "container": container})}


def tag_args(fp: dict[str, str]) -> list[str]:
    """FFmpeg arguments that write a fingerprint into the output."""
    if not fp:
        return []
    return ["-metadata", f"{TAG_VIDEO}={fp['video']}", "-metadata", f"{TAG_TRACKS}={fp['tracks']}"]


def expected(info: MediaInfo, arrangement: list[dict[str, Any]], drop: frozenset[str] | set[str],
             title: str | None) -> dict[str, Any]:
    """The names and flags an output should have: its title, and each audio and subtitle track kept."""
    kinds = {f"{t.kind[0].lower()}{t.n}": t.kind for t in info.tracks}
    tracks = [{"kind": kinds[c["id"]], "name": c.get("name", ""), "lang": c.get("lang", "und"),
               "default": bool(c.get("default")), "forced": bool(c.get("forced"))}
              for c in arrangement if c["id"] in kinds and c.get("keep", True) and c["id"] not in drop]
    return {"title": info.title if title is None else title, "tracks": tracks}


def actual(info: MediaInfo) -> dict[str, Any]:
    """The names and flags an existing output has, in the shape of ``expected``."""
    return {"title": info.title,
            "tracks": [{"kind": t.kind, "name": t.title, "lang": t.code, "default": t.default, "forced": t.forced}
                       for t in info.tracks]}


def _same_meta(a: dict[str, Any], b: dict[str, Any]) -> bool:
    def norm(m: dict[str, Any]) -> tuple:
        return (m.get("title") or "", tuple((t["kind"], t["name"] or "", language_code(t["lang"]), bool(t["default"]),
                                            bool(t["forced"])) for t in m.get("tracks", [])))
    return norm(a) == norm(b)


def classify(fp: dict[str, str], wanted: dict[str, Any], existing: MediaInfo, same_path: bool) -> tuple[str, str]:
    """What a new run can keep of ``existing``, an output made before: (route, why), the route being one of
    done, rename, names, reuse or full (see the module's description)."""
    video = existing.tags.get(TAG_VIDEO, "")
    if not video:
        return FULL, "it was not made by Amberkit (or before outputs carried a fingerprint)"
    if video != fp.get("video"):
        return FULL, "its picture was made with other settings"
    if existing.tags.get(TAG_TRACKS, "") != fp.get("tracks"):
        return REUSE, "only its tracks change: the video is taken from it"
    if not _same_meta(actual(existing), wanted):
        return NAMES, "only names or flags change"
    return (DONE, "it is up to date") if same_path else (RENAME, "it only needs its new file name")


def propedit_args(path: Path, wanted: dict[str, Any], existing: MediaInfo) -> list[str]:
    """mkvpropedit arguments that give ``existing`` (at ``path``) the wanted title, track names, languages
    and flags. Its tracks are already the wanted ones, in order (``classify`` said ``names``)."""
    args = [str(path), "--edit", "info"]
    args += ["--set", f"title={wanted['title']}"] if wanted.get("title") else ["--delete", "title"]
    count = {"Audio": 0, "Subtitles": 0}
    for want in wanted.get("tracks", []):
        count[want["kind"]] += 1
        args += ["--edit", f"track:{'a' if want['kind'] == 'Audio' else 's'}{count[want['kind']]}"]
        args += ["--set", f"name={want['name']}"] if want.get("name") else ["--delete", "name"]
        args += ["--set", f"language={want['lang'] or 'und'}",
                 "--set", f"flag-default={1 if want['default'] else 0}",
                 "--set", f"flag-forced={1 if want['forced'] else 0}"]
    return args
