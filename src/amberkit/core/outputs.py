"""Existing outputs: what a new run can keep of an output a run before it made (rule 4, decision 20).

Every output carries a small **fingerprint** in two tags:

* ``AMBERKIT_VIDEO``: a hash of everything that makes its picture: the source's video itself (samples of
  its packets, so another episode of the same length is never taken for it, while a metadata edit of the
  source changes nothing), the active video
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
import os
import subprocess
from pathlib import Path
from typing import Any

from . import filters
from .probe import MediaInfo, language_code

TAG_VIDEO = "AMBERKIT_VIDEO"
TAG_TRACKS = "AMBERKIT_TRACKS"
#: Raised when what goes into a fingerprint changes meaning, so older outputs are not taken for new ones.
VERSION = 3

DONE, RENAME, NAMES, REUSE, FULL = "done", "rename", "names", "reuse", "full"


def _hash(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:20]


def _layer_key(layer: dict[str, Any]) -> dict[str, Any]:
    """What of a layer changes the picture: not its title, help or summary."""
    if layer.get("type") == "filter":
        layer = filters.fingerprint_layer(layer)
    return {
        "type": layer.get("type"), "model": layer.get("model", ""), "filter": layer.get("filter", ""),
        "code": layer.get("code", ""), "format": layer.get("format", ""),
        "settings": {str(s.get("id")): s.get("value") for s in layer.get("settings", []) if isinstance(s, dict)},
    }


def source_key(path: Path, ffmpeg: Path | None = None, duration: float = 0.0) -> str:
    """The source's identity for the fingerprint: a hash of its video itself (two stretches of its packets,
    at the start and the middle), so another episode of the same length, or another release, is never taken
    for it, while editing its names or flags (in place, with MKVToolNix) changes nothing. Quick for any size
    of file. "" when it cannot be read."""
    try:
        st = path.stat()
    except OSError:
        return ""
    if ffmpeg is None:
        return ""
    return _source_key(str(path), st.st_size, st.st_mtime_ns, str(ffmpeg), round(duration, 1))


@functools.lru_cache(maxsize=2048)
def _source_key(path: str, _size: int, _mtime: int, ffmpeg: str, duration: float) -> str:
    from . import tools

    h = hashlib.sha256()
    for at in (0.0, duration / 2) if duration > 4 else (0.0,):
        try:
            done = tools.run([ffmpeg, "-v", "error", "-nostdin", "-ss", f"{at:.3f}", "-i", path, "-map", "0:V:0",
                              "-c", "copy", "-frames:v", "24", "-f", "streamhash", "-hash", "sha256", "-"], timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        if done.returncode != 0 or "=" not in done.stdout:
            return ""
        h.update(done.stdout.encode("utf-8"))
    return h.hexdigest()[:20]


def artwork_key(info: MediaInfo, ffmpeg: Path) -> str:
    """Changing only a cover should reuse the video and replace the old artwork."""
    files = [(p.filename, p.mime, p.digest) for p in info.artwork]
    streams = tuple(p.index for p in info.artwork if not p.attachment)
    if not streams:
        return _hash(files)
    try:
        st = info.path.stat()
        digest = _picture_hash(info.path, st.st_size, st.st_mtime_ns, ffmpeg, streams)
        return _hash([files, digest or (st.st_size, st.st_mtime_ns)])
    except OSError:
        return _hash(files)


@functools.lru_cache(maxsize=512)
def _picture_hash(path: Path, _size: int, _mtime: int, ffmpeg: Path, streams: tuple[int, ...]) -> str:
    from . import tools

    # As in pipeline._attach_covers, seek near EOF to avoid scanning the entire video.
    maps = [arg for stream in streams for arg in ("-map", f"0:{stream}")]
    try:
        done = tools.run([ffmpeg, "-v", "error", "-nostdin", "-sseof", "-1", "-i", path, *maps,
                          "-c", "copy", "-frames:v", "1", "-f", "streamhash", "-hash", "sha256", "-"], timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout if done.returncode == 0 else ""


def model_key(path: Path) -> str:
    """A model file's identity: its size and a hash of its start and end, so new weights under the same name
    are another picture, while copying or restoring the models folder (new file times) is not."""
    try:
        size = path.stat().st_size
        h = hashlib.sha256(str(size).encode("ascii"))
        with open(path, "rb") as f:
            h.update(f.read(1 << 20))
            f.seek(max(0, size - (1 << 20)))
            h.update(f.read(1 << 20))
    except OSError:
        return ""
    return h.hexdigest()[:20]


def fingerprint(info: MediaInfo, layers: list[dict[str, Any]], video_args: list[str], precision: str,
                trim: list[int] | None, arrangement: list[dict[str, Any]], drop: frozenset[str] | set[str],
                container: str, source: str = "", models: dict[str, str] | None = None,
                artwork: str = "") -> dict[str, str]:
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
    # A converted audio track is told apart by its conversion, so changing it remakes the tracks.
    kept = [[c["id"], c["convert"]] if c.get("convert") else c["id"]
            for c in arrangement if c.get("keep", True) and c["id"] not in drop]
    if artwork:
        kept.append(["artwork", artwork])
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
    return {"title": info.title if title is None else title, "tracks": tracks,
            "covers": 0 if "p" in drop else len(info.artwork)}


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
    if existing.tags.get(TAG_TRACKS, "") != fp.get("tracks") or existing.covers != wanted.get("covers", 0) or \
            len(existing.tracks) != len(wanted.get("tracks", [])):  # (a track taken out by another program)
        return REUSE, "only its tracks change: the video is taken from it"
    if not same_meta(actual(existing), wanted):
        return NAMES, "only names or flags change"
    return (DONE, "it is up to date") if same_path else (RENAME, "it only needs its new file name")


#: Lightest first: of two outputs made before, the one needing less work is kept.
RANK = {DONE: 0, RENAME: 1, NAMES: 2, REUSE: 3, FULL: 4}


def decide(fp: dict[str, str], wanted: dict[str, Any], existing: MediaInfo, old: Path, target: Path, *,
           remux: bool, can_edit: bool) -> tuple[str, str, Path]:
    """What to do with ``old``, an output made before, for a job that writes ``target``: (route, why, where
    the result goes). When ``target`` is another file (an output kept beside it with "Keep both", or a name
    another episode has), the kept output stays where it is rather than replace it. ``remux``: the job
    copies the video anyway; ``can_edit``: MKVToolNix can edit ``old`` in place."""
    same = same_place(old, target)
    taken = not same and target.exists() and not _same_file(old, target)
    route, why = classify(fp, wanted, existing, same or taken)
    if taken and route == DONE:
        why = f"it is up to date as {old.name} ({target.name} is another file, so it keeps its own name)"
    if route == NAMES and not can_edit:
        route, why = REUSE, "only names or flags change: a remux keeps the picture"
    if route == REUSE and remux:
        why = "only its tracks change: the source is remuxed again (its video is copied either way)"
    return route, why, old if taken else target


def _same_file(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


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
