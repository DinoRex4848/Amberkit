"""A project: a folder of videos (or loose files), one recipe per group.

An opened folder's choices (its groups and their recipes, which files are
checked, typed output names and titles, unchecked tracks) are kept in a small
project file, ``amberkit-project.json``, beside the videos, or in Amberkit's
data folder (Settings > Storage > Project files). Paths in it are relative to
the folder (rule 10). Loose files make a project that is not saved.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import paths, tracks
from .probe import MediaInfo, ProbeError, language_code, probe

VIDEO_EXTENSIONS = {".mkv", ".mp4", ".m4v", ".mov", ".avi", ".webm", ".ts", ".m2ts", ".mts", ".wmv", ".flv", ".mpg", ".mpeg"}

def natural_key(name: str) -> list:
    """Episode 2 before Episode 10."""
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", name)]


DEFAULT_RECIPE = "upscale-finish"


def new_recipe(model: str = "", recipe_id: str = DEFAULT_RECIPE) -> dict[str, Any]:
    """A starting recipe: a saved or built-in recipe, with ``model`` in any Model layer left empty."""
    from . import recipes

    try:
        recipe = recipes.load(recipe_id)
    except recipes.RecipeError:
        recipe = recipes.load(DEFAULT_RECIPE)
    for layer in recipe["video"]["layers"]:
        if layer["type"] == "model" and not layer.get("model"):
            layer["model"] = model
    return recipe


PROJECT_FILE = "amberkit-project.json"
#: Project file format. Raised when a change needs old files read differently.
PROJECT_FORMAT = 1


@dataclass
class SourceFile:
    id: str
    path: Path
    info: MediaInfo | None
    problem: str = ""
    group: str = "A"
    #: None until the user checks or unchecks it: readable files start checked.
    ticked: bool | None = None
    out_name: str = ""
    out_title: str | None = None
    #: Track ids unchecked in Tracks (see pipeline.track_id): how project files before milestone 4
    #: kept them. ``tracks`` says it, and more, now.
    drop: list[str] = field(default_factory=list)
    #: The track arrangement set in Tracks (see core/tracks.py); None until one is set.
    tracks: list[dict] | None = None
    #: Removed from the project by the user: kept out until added again.
    removed: bool = False
    #: The first and last frame to keep (both kept), set in the preview; None keeps the whole file.
    trim: list[int] | None = None
    #: Where its last output went (relative to the project's folder): renaming it later can keep its picture.
    last_output: str = ""


def trim_of(value: Any) -> list[int] | None:
    """A trim from a file or the window: two whole frame numbers, first not after last; else None."""
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    try:
        first, last = int(value[0]), int(value[1])
    except (TypeError, ValueError):
        return None
    return [first, last] if 0 <= first <= last else None


def tracks_of(value: Any) -> list[dict] | None:
    """A track arrangement from a file or the window, kept as given (``tracks.arrangement_of`` checks it
    against the file each time it is used); None when there is none."""
    if not isinstance(value, list):
        return None
    return [dict(item) for item in value if isinstance(item, dict) and isinstance(item.get("id"), str)][:500]


def first_group(recipe: dict[str, Any]) -> dict[str, Any]:
    return {"id": "A", "kind": "video", "recipe": recipe}


@dataclass
class Project:
    name: str
    folder: Path | None
    sources: list[SourceFile] = field(default_factory=list)
    groups: list[dict[str, Any]] = field(default_factory=lambda: [first_group(new_recipe())])

    @property
    def recipe(self) -> dict[str, Any]:
        """The first group's recipe."""
        return self.groups[0]["recipe"]

    def group(self, group_id: str) -> dict[str, Any]:
        return next((g for g in self.groups if g["id"] == group_id), self.groups[0])

    def find(self, source_id: str) -> SourceFile:
        for s in self.sources:
            if s.id == source_id:
                return s
        raise KeyError(source_id)

    def to_dict(self, recipes: list[dict] | None = None, rules: tracks.Rules | None = None) -> dict[str, Any]:
        """The shape the interface draws (see frontend/src/lib/types.ts). ``rules`` (Settings > Tracks)
        say where files without an arrangement of their own start."""
        layouts: dict[tuple, str] = {}
        layout_list = []
        starts: dict[tuple, list[dict]] = {}
        sources = []
        group_ids = {g["id"] for g in self.groups}
        for s in self.sources:
            if s.removed:
                continue
            info = s.info
            key = info.layout_key() if info else ("unreadable", s.id)
            if key not in layouts:
                layouts[key] = f"L{len(layouts) + 1}"
                # "start": the arrangement a file of this layout starts with, and Reset goes back to. From
                # its first file, so every file of the layout starts the same (line counts, which tell
                # signs from dialogue, differ a little from episode to episode).
                starts[key] = tracks.default_arrangement(info, rules) if info else []
                layout_list.append({"id": layouts[key], "tracks": _layout_tracks(info), "start": starts[key]})
            badges = []
            if info and info.hdr:
                badges.append(info.hdr)
            badges += info.dynamic_hdr if info else []
            sources.append({
                "id": s.id, "name": s.path.name, "ticked": info is not None and s.ticked is not False,
                "status": "failed" if s.problem else "idle",
                "progress": 0, "badges": badges, "group": s.group if s.group in group_ids else self.groups[0]["id"],
                "layout": layouts[key],
                # Its track arrangement: the one set in Tracks, or else the source's.
                "tracks": (tracks.arrangement_of(info, s.tracks, s.drop, rules) if s.tracks or s.drop
                           else copy.deepcopy(starts[key])) if info else [],
                "info": info.info if info else s.problem,
                "size": [info.width, info.height] if info else [0, 0],
                "title": info.title if info else "",
                "path": str(s.path),
                # For the preview: length in frames, frame rate, and the trim.
                "frames": info.frames if info else 0,
                "fps": [info.fps.numerator, info.fps.denominator] if info and info.fps else [24, 1],
                "chapters": [{"frame": frame, "title": title} for frame, title in info.chapter_marks] if info else [],
                **({"trim": s.trim} if s.trim else {}),
                **({"outName": s.out_name} if s.out_name else {}),
                **({"outTitle": s.out_title} if s.out_title else {}),
            })
        shown = [s for s in self.sources if not s.removed]
        first = shown[0].info if shown and shown[0].info else None
        size = [first.width, first.height] if first else [1920, 1080]
        return {
            "name": self.name,
            "folder": self.name,
            "path": str(self.folder) if self.folder else "",
            "groups": self.groups,
            "sources": sources,
            "recipes": recipes or [],
            "layouts": layout_list,
            "preferred": preferred_languages(rules),
            "queue": [],
            "log": [],
            "preview": {"source": shown[0].id if shown else "", "source_size": size},
            "engine": {"state": "idle", "text": ""},
        }


def preferred_languages(rules: tracks.Rules | None) -> dict[str, list[str]]:
    """The preferred languages from Settings > Tracks, as clean three-letter codes (``ja`` typed is ``jpn``),
    for the window to fold other languages away when asked to."""
    return {"audio": list(rules.audio_languages) if rules else [],
            "subtitles": list(rules.subtitle_languages) if rules else []}


def _layout_tracks(info: MediaInfo | None) -> list[dict]:
    if info is None:
        return []
    # The source's tracks as they are; each file's arrangement of them is in its own "tracks".
    found = [
        {"id": f"{t.kind[0].lower()}{t.n}", "kind": t.kind, "n": t.n, "lang": t.lang, "code": t.code,
         # The usual code for its language ("fra" is "fre"), as the preferred languages are compared.
         "usual": language_code(t.code), "fmt": t.fmt, "name": t.title, "default": t.default, "forced": t.forced,
         # For audio: its channels, which set a conversion's bitrate, and its bit depth (0 when lossy).
         **({"channels": t.channels, "bits": t.bits} if t.kind == "Audio" else {})}
        for t in info.tracks
    ]
    if info.attachments:
        found.append({"id": "f", "kind": "Fonts", "n": 0, "lang": "", "code": "", "fmt": "",
                      "name": f"{info.attachments} attachment{'s' if info.attachments != 1 else ''}",
                      "default": False, "forced": False})
    if info.chapters:
        found.append({"id": "c", "kind": "Chapters", "n": 0, "lang": "", "code": "", "fmt": "",
                      "name": f"{info.chapters} chapter{'s' if info.chapters != 1 else ''}",
                      "default": False, "forced": False})
    if info.covers:
        found.append({"id": "p", "kind": "Cover art", "n": 0, "lang": "", "code": "", "fmt": "",
                      "name": f"{info.covers} picture{'s' if info.covers != 1 else ''}",
                      "default": False, "forced": False})
    return found


def video_files(folder: Path) -> list[Path]:
    """Videos directly in ``folder``, in natural order. Amberkit's own .partial files are skipped."""
    files = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS
             and ".partial" not in p.name]
    return sorted(files, key=lambda p: natural_key(p.name))


def probe_all(paths: list[Path], ffprobe: Path, start: int = 1) -> list[SourceFile]:
    def one(item: tuple[int, Path]) -> SourceFile:
        n, path = item
        try:
            return SourceFile(f"s{n}", path, probe(path, ffprobe))
        except ProbeError as exc:
            return SourceFile(f"s{n}", path, None, str(exc))
        except subprocess.TimeoutExpired:
            return SourceFile(f"s{n}", path, None, f"Could not read {path.name}: ffprobe took too long.")

    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(one, enumerate(paths, start=start)))


def open_folder(folder: Path, ffprobe: Path, recipe: dict[str, Any], start: int = 1) -> Project:
    """Open a folder. ``start`` numbers its files, so ids stay unique after opening another folder."""
    if not folder.is_dir():
        raise FileNotFoundError(f"{folder} is not a folder.")
    return Project(name=folder.name, folder=folder, sources=probe_all(video_files(folder), ffprobe, start),
                   groups=[first_group(copy.deepcopy(recipe))])


# ---------------------------------------------------------------- the project file


def project_file(folder: Path, where: str = "beside") -> Path | None:
    """Where ``folder``'s project file goes: beside the videos, in the data folder, or nowhere ("off")."""
    if where == "off":
        return None
    if where == "data":
        digest = hashlib.sha256(str(folder.resolve()).encode("utf-8")).hexdigest()[:16]
        return paths.data_dir() / "projects" / f"{folder.name[:40]}-{digest}.json"
    return folder / PROJECT_FILE


def read_state(path: Path) -> dict[str, Any] | None:
    """A project file's contents, or None when there is none or it cannot be read."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("amberkit_project") else None


def apply_state(project: Project, state: dict[str, Any], normalize: Any) -> None:
    """Put saved choices back on a freshly opened project. Files that are gone are ignored; new files keep
    their defaults. ``normalize`` turns a saved recipe into a complete one (``recipes.normalize``)."""
    groups = [g for g in state.get("groups", []) if isinstance(g, dict) and isinstance(g.get("recipe"), dict)]
    if groups:
        project.groups = [{"id": str(g.get("id") or chr(65 + n)), "kind": str(g.get("kind") or "video"),
                           "recipe": _absolute_output({**normalize(g["recipe"]),
                                                       **({"source": g["source"]} if isinstance(g.get("source"), dict)
                                                          else {})}, project.folder)}
                          for n, g in enumerate(groups)]
    files = state.get("files") if isinstance(state.get("files"), dict) else {}
    ids = {g["id"] for g in project.groups}
    for src in project.sources:
        saved = files.get(src.path.name)
        if not isinstance(saved, dict):
            continue
        src.group = str(saved.get("group")) if saved.get("group") in ids else project.groups[0]["id"]
        src.ticked = bool(saved.get("ticked", True))
        src.out_name = str(saved.get("name") or "")
        src.out_title = saved.get("title") if isinstance(saved.get("title"), str) else None
        src.drop = [str(d) for d in saved.get("drop", []) if isinstance(d, str)]
        src.tracks = tracks_of(saved.get("tracks"))
        src.removed = bool(saved.get("removed", False))
        src.trim = trim_of(saved.get("trim"))
        out = saved.get("output")
        # Only a relative path, as Amberkit writes it: never absolute or rooted (a folder beside the project's,
        # "../Done/E01.mkv", is fine). Whatever it names is only renamed or replaced if its fingerprint says
        # it was made from this very file.
        ok = isinstance(out, str) and bool(out) and not out.startswith(("/", "\\")) \
            and not re.match(r"^[A-Za-z]:", out)
        src.last_output = out if ok else ""


def _relative_output(recipe: dict[str, Any], folder: Path | None) -> dict[str, Any]:
    """An output folder inside the project's folder is kept relative to it, so the project file still works
    when the folder is moved or opened from another computer (rule 10)."""
    out = recipe.get("output") or {}
    target = str(out.get("folder") or "")
    if folder is None or not target or not Path(target).is_absolute():
        return recipe
    try:
        rel = Path(target).resolve().relative_to(folder.resolve())
    except ValueError:
        return recipe  # elsewhere: kept as chosen
    return {**recipe, "output": {**out, "folder": rel.as_posix() if rel.parts else "."}}


def _absolute_output(recipe: dict[str, Any], folder: Path | None) -> dict[str, Any]:
    out = recipe.get("output") or {}
    target = str(out.get("folder") or "")
    if folder is None or not target or Path(target).is_absolute() or re.match(r"^([A-Za-z]:|\\\\|/)", target):
        return recipe  # absolute, or a path from another kind of system (the plan says so)
    return {**recipe, "output": {**out, "folder": str((folder / target).resolve())}}


def state_of(project: Project, compact: Any) -> dict[str, Any]:
    """What the project file keeps. ``compact`` is ``recipes.compact``."""
    return {
        "amberkit_project": PROJECT_FORMAT,
        # "source" remembers which saved recipe a group's recipe was loaded from.
        "groups": [{"id": g["id"], "kind": g.get("kind", "video"),
                    "recipe": compact(_relative_output(g["recipe"], project.folder)),
                    **({"source": g["recipe"]["source"]} if isinstance(g["recipe"].get("source"), dict) else {})}
                   for g in project.groups],
        "files": {s.path.name: {"group": s.group, "ticked": s.ticked is not False, "name": s.out_name,
                                **({"title": s.out_title} if s.out_title is not None else {}),
                                **({"tracks": s.tracks} if s.tracks else {"drop": s.drop} if s.drop else {}),
                                **({"removed": True} if s.removed else {}),
                                **({"trim": s.trim} if s.trim else {}),
                                **({"output": s.last_output} if s.last_output else {})}
                  for s in project.sources},
    }


def write_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    partial.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    partial.replace(path)


def add_files(project: Project, paths: list[Path], ffprobe: Path) -> Project:
    wanted = {p.resolve() for p in paths}
    for s in project.sources:
        if s.removed and s.path.resolve() in wanted:
            s.removed = False  # added again
    known = {s.path.resolve() for s in project.sources}
    fresh = [p for p in paths if p.is_file() and p.resolve() not in known]
    start = max((int(s.id[1:]) for s in project.sources), default=0) + 1
    project.sources += probe_all(sorted(fresh, key=lambda p: natural_key(p.name)), ffprobe, start)
    if project.folder is None and not project.name:
        project.name = "Loose files"
    return project
