"""Existing outputs: what a new run can keep of an output a run before it made (rule 4, decision 20).

Every output carries a small **fingerprint** in two tags:

* ``AMBERKIT_VIDEO``: a hash of everything that makes its picture: the source file itself (its size and
  samples of its content, so another episode of the same length is never taken for it), the active video
  layers and their settings (a model by its file, so new weights under the same name count as a change), the
  encoder's arguments, the model precision and the trim.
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

import functools
import hashlib
import json
from pathlib import Path
from typing import Any

from .probe import MediaInfo, language_code

TAG_VIDEO = "AMBERKIT_VIDEO"
TAG_TRACKS = "AMBERKIT_TRACKS"
#: Raised when what goes into a fingerprint changes meaning, so older outputs are not taken for new ones.
VERSION = 2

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


#: How much of the source is read for its identity: this much from its start, middle and end.
SAMPLE = 1 << 20


def source_key(path: Path) -> str:
    """The source file's identity for the fingerprint: its size and a hash of three samples of its content.
    Quick for any size of file, and different for two episodes even of the same length. "" when it cannot
    be read."""
    try:
        st = path.stat()
    except OSError:
        return ""
    return _source_key(str(path), st.st_size, st.st_mtime_ns)


@functools.lru_cache(maxsize=512)
def _source_key(path: str, size: int, _mtime: int) -> str:
    h = hashlib.sha256(str(size).encode("ascii"))
    try:
        with open(path, "rb") as f:
            for at in sorted({0, max(0, size // 2 - SAMPLE // 2), max(0, size - SAMPLE)}):
                f.seek(at)
                h.update(f.read(SAMPLE))
    except OSError:
        return ""
    return h.hexdigest()[:20]


def model_key(path: Path) -> str:
    """A model file's identity: new weights under the same name are another picture."""
    try:
        st = path.stat()
    except OSError:
        return ""
    return f"{path.name}:{st.st_size}:{st.st_mtime_ns}"


def fingerprint(info: MediaInfo, layers: list[dict[str, Any]], video_args: list[str], precision: str,
                trim: list[int] | None, arrangement: list[dict[str, Any]], drop: frozenset[str] | set[str],
                container: str, source: str = "", models: dict[str, str] | None = None) -> dict[str, str]:
    """The ``video`` and ``tracks`` hashes of a planned output (see the module's description). ``source`` is
    ``source_key`` of the source file, ``models`` each model id's ``model_key``."""
    video = _hash({
        "v": VERSION,
        "source": {"file": source, "codec": info.codec, "size": [info.width, info.height], "fps": str(info.fps),
                   "frames": info.frames, "pix_fmt": info.pix_fmt},
        "layers": [_layer_key(layer) for layer in layers],
        "models": dict(sorted((models or {}).items())),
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
             title: str | None, container: str = "mkv") -> dict[str, Any]:
    """The names and flags an output should have: its title, and each audio and subtitle track kept. MP4
    keeps no track names, so for MP4 they are not expected (None)."""
    kinds = {f"{t.kind[0].lower()}{t.n}": t.kind for t in info.tracks}
    tracks = [{"kind": kinds[c["id"]], "name": None if container == "mp4" else c.get("name", ""),
               "lang": c.get("lang", "und"),
               "default": bool(c.get("default")), "forced": bool(c.get("forced"))}
              for c in arrangement if c["id"] in kinds and c.get("keep", True) and c["id"] not in drop]
    return {"title": info.title if title is None else title, "tracks": tracks}


def actual(info: MediaInfo) -> dict[str, Any]:
    """The names and flags an existing output has, in the shape of ``expected``."""
    return {"title": info.title,
            "tracks": [{"kind": t.kind, "name": t.title, "lang": t.code, "default": t.default, "forced": t.forced}
                       for t in info.tracks]}


def same_meta(have: dict[str, Any], want: dict[str, Any]) -> bool:
    """Whether an output's names and flags (``have``) are the wanted ones; a wanted name of None (MP4) is not
    compared."""
    hs, ws = have.get("tracks", []), want.get("tracks", [])
    if (have.get("title") or "") != (want.get("title") or "") or len(hs) != len(ws):
        return False
    for h, w in zip(hs, ws):
        if (h["kind"], language_code(h["lang"]), bool(h["default"]), bool(h["forced"])) != \
                (w["kind"], language_code(w["lang"]), bool(w["default"]), bool(w["forced"])):
            return False
        if w["name"] is not None and (h["name"] or "") != (w["name"] or ""):
            return False
    return True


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
    if not same_meta(actual(existing), wanted):
        return NAMES, "only names or flags change"
    return (DONE, "it is up to date") if same_path else (RENAME, "it only needs its new file name")


def same_place(a: Path, b: Path) -> bool:
    """Whether two paths name the same output, spelled the same: a change of case only (episode 1 to Episode 1)
    is a rename, though Windows sees one file."""
    return a.resolve() == b.resolve() and a.name == b.name


def propedit_args(path: Path, wanted: dict[str, Any], existing: MediaInfo) -> list[str]:
    """mkvpropedit arguments that give ``existing`` (at ``path``) the wanted title, track names, languages
    and flags. Its tracks are already the wanted ones, in order (``classify`` said ``names``). Only what
    differs is set: a language that is already right keeps its own tags (a region or script, such as
    zh-Hans, would be lost by setting it again), and flags not asked about are left alone."""
    args = [str(path), "--edit", "info"]
    if (wanted.get("title") or "") != (existing.title or ""):
        args += ["--set", f"title={wanted['title']}"] if wanted.get("title") else ["--delete", "title"]
    else:
        args = [str(path)]
    have = {"Audio": [t for t in existing.tracks if t.kind == "Audio"],
            "Subtitles": [t for t in existing.tracks if t.kind == "Subtitles"]}
    count = {"Audio": 0, "Subtitles": 0}
    for want in wanted.get("tracks", []):
        kind = want["kind"]
        count[kind] += 1
        old = have[kind][count[kind] - 1] if count[kind] <= len(have[kind]) else None
        edits: list[str] = []
        if want.get("name") is not None and (old is None or (old.title or "") != (want["name"] or "")):
            edits += ["--set", f"name={want['name']}"] if want["name"] else ["--delete", "name"]
        if old is None or language_code(old.code) != language_code(want.get("lang") or "und"):
            edits += ["--set", f"language={want.get('lang') or 'und'}"]
        if old is None or old.default != bool(want["default"]):
            edits += ["--set", f"flag-default={1 if want['default'] else 0}"]
        if old is None or old.forced != bool(want["forced"]):
            edits += ["--set", f"flag-forced={1 if want['forced'] else 0}"]
        if edits:
            args += ["--edit", f"track:{'a' if kind == 'Audio' else 's'}{count[kind]}", *edits]
    return args
