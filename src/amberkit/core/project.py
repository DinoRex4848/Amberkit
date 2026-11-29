"""A project: a folder of videos (or loose files), one recipe per group.

Milestone 1 opens folders and adds files. Saving the project file beside the
videos arrives with recipes in milestone 2, so a project lasts while the app
is open.
"""
from __future__ import annotations

import copy
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import encode
from .probe import MediaInfo, ProbeError, probe

VIDEO_EXTENSIONS = {".mkv", ".mp4", ".m4v", ".mov", ".avi", ".webm", ".ts", ".m2ts", ".mts", ".wmv", ".flv", ".mpg", ".mpeg"}

#: The recipe a new project starts with: one model, Recover Detail, encode, tracks carried across.
STARTER_RECIPES = [
    "Upscale 2× (pick a model)",
    "Upscale and finish a season",
    "Clean up: light denoise",
    "Shrink: AV1",
    "Shrink: HEVC",
    "Remux: keep chosen languages",
    "Fix names and metadata",
]

PROFILE_ENCODER = {"av1-10bit": ("av1", 10), "hevc-10bit": ("hevc", 10), "h264-8bit": ("h264", 8), "ffv1": ("ffv1", 10)}


def natural_key(name: str) -> list:
    """Episode 2 before Episode 10."""
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", name)]


def new_recipe(model: str = "", encoder_profile: str = "av1-10bit", output_folder: str = "") -> dict[str, Any]:
    encoder_id, depth = PROFILE_ENCODER.get(encoder_profile, ("av1", 10))
    simple = encode.default_simple(encoder_id)
    simple["depth"] = depth if depth in encode.encoder(encoder_id)["depths"] else simple["depth"]
    title, summary = encode.summary(simple)
    return {
        "name": "Upscale and finish a season",
        "video": {
            "enabled": True,
            "layers": [
                {"id": "model", "type": "model", "title": "Model", "summary": "Choose a model", "enabled": True,
                 "model": model, "settings": [],
                 "help": "Upscales with an AI model. The engine for it is built on this computer the first time."},
                {"id": "recover", "type": "recover", "title": "Recover Detail", "summary": "20", "enabled": True,
                 "settings": [{"id": "amount", "label": "Amount", "min": 0, "max": 100, "step": 1, "value": 20}],
                 "help": "Mixes the brightness of the picture before the model back into the result, which "
                         "softens over-sharpened texture. 0 removes this layer from the job."},
            ],
        },
        "encode": {"enabled": True, "title": title, "summary": summary, "mode": "simple", "simple": simple,
                   "advanced": ""},
        "tracks": {
            "enabled": True,
            "items": [
                {"id": "t1", "title": "Audio & subtitles", "summary": "All kept", "enabled": True},
                {"id": "t2", "title": "Episode names", "summary": "Unchanged", "enabled": True},
            ],
        },
        "output": {"container": "MKV", "folder": output_folder, "video_only": False},
    }


@dataclass
class SourceFile:
    id: str
    path: Path
    info: MediaInfo | None
    problem: str = ""


@dataclass
class Project:
    name: str
    folder: Path | None
    sources: list[SourceFile] = field(default_factory=list)
    recipe: dict[str, Any] = field(default_factory=new_recipe)

    def find(self, source_id: str) -> SourceFile:
        for s in self.sources:
            if s.id == source_id:
                return s
        raise KeyError(source_id)

    def to_dict(self) -> dict[str, Any]:
        """The shape the interface draws (see frontend/src/lib/types.ts)."""
        layouts: dict[tuple, str] = {}
        layout_list = []
        sources = []
        for s in self.sources:
            info = s.info
            key = info.layout_key() if info else ("unreadable", s.id)
            if key not in layouts:
                layouts[key] = f"L{len(layouts) + 1}"
                layout_list.append({"id": layouts[key], "tracks": _layout_tracks(info)})
            badges = []
            if info and info.hdr:
                badges.append(info.hdr)
            badges += info.dynamic_hdr if info else []
            sources.append({
                "id": s.id, "name": s.path.name, "ticked": info is not None, "status": "failed" if s.problem else "idle",
                "progress": 0, "badges": badges, "group": "A", "layout": layouts[key],
                "info": info.info if info else s.problem,
                "size": [info.width, info.height] if info else [0, 0],
                "title": info.title if info else "",
                "path": str(s.path),
            })
        first = self.sources[0].info if self.sources and self.sources[0].info else None
        size = [first.width, first.height] if first else [1920, 1080]
        return {
            "name": self.name,
            "folder": self.name,
            "path": str(self.folder) if self.folder else "",
            "groups": [{"id": "A", "kind": "video", "recipe": self.recipe}],
            "sources": sources,
            "recipes": STARTER_RECIPES,
            "layouts": layout_list,
            "queue": [],
            "log": [],
            "preview": {"source": self.sources[0].id if self.sources else "", "frame": 0, "position": "0:00",
                        "duration": first.duration_text if first else "0:00", "source_size": size,
                        "result_size": [size[0] * 2, size[1] * 2], "trim": [0, 1], "playhead": 0},
            "engine": {"state": "idle", "text": ""},
        }


def _layout_tracks(info: MediaInfo | None) -> list[dict]:
    if info is None:
        return []
    tracks = [
        {"id": f"{t.kind[0].lower()}{t.n}", "kind": t.kind, "n": t.n, "lang": t.lang, "fmt": t.fmt,
         "name": t.title or f"{t.lang} · {t.fmt}", "keep": True, "default": t.default}
        for t in info.tracks
    ]
    if info.attachments:
        tracks.append({"id": "f", "kind": "Fonts", "n": 0, "lang": "", "fmt": "",
                       "name": f"{info.attachments} attachment{'s' if info.attachments != 1 else ''}",
                       "keep": True, "default": False})
    if info.chapters:
        tracks.append({"id": "c", "kind": "Chapters", "n": 0, "lang": "", "fmt": "",
                       "name": f"{info.chapters} chapter{'s' if info.chapters != 1 else ''}", "keep": True,
                       "default": False})
    return tracks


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
                   recipe=copy.deepcopy(recipe))


def add_files(project: Project, paths: list[Path], ffprobe: Path) -> Project:
    known = {s.path.resolve() for s in project.sources}
    fresh = [p for p in paths if p.is_file() and p.resolve() not in known]
    start = max((int(s.id[1:]) for s in project.sources), default=0) + 1
    project.sources += probe_all(sorted(fresh, key=lambda p: natural_key(p.name)), ffprobe, start)
    if project.folder is None and not project.name:
        project.name = "Loose files"
    return project
