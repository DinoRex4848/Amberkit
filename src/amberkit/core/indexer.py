"""Index the opened folder's videos in the background, so the preview can jump to any frame at once.

BestSource reads a whole file the first time it opens it, to find every frame (about half a minute for a
24-minute episode), and keeps the result in ``paths.index_dir()``. Done ahead, in a worker at the lowest
priority, one file at a time in list order, the preview and the first job of each file skip that wait.

The file being previewed goes first. While a video job runs, no new file is started: the job indexes its
own file, and the computer's time is better spent on it. (The file being indexed when the job starts
finishes, at the lowest priority.)
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading
from pathlib import Path
from typing import Callable

from . import paths, tools

SUFFIX = ".bsindex"


def index_file(path: Path, video_index: int, index_dir: Path | None = None) -> Path | None:
    """Where BestSource keeps ``path``'s index, if it is there and newer than the file; else None.

    BestSource names it after the file's full path inside its cache folder (``…/index/mnt/Videos/E01.mkv.0
    .bsindex``, the number being the video stream). The exact layout differs between systems, so the
    expected place is tried first, then any index whose path ends with the file's whole path (under some
    other start, such as a drive letter written another way); another file of the same name elsewhere
    never counts."""
    index_dir = index_dir or paths.index_dir()
    name = f"{path.name}.{video_index}{SUFFIX}"
    absolute = path.absolute()
    parts = [p.replace(":", "") for p in absolute.parts[1:]]
    candidates = [index_dir.joinpath(*parts[:-1], name)] if parts else []
    if absolute.drive:  # Windows: the drive letter may be kept as a folder
        candidates.append(index_dir.joinpath(absolute.drive.rstrip(":\\"), *parts[:-1], name))
    found = next((c for c in candidates if c.is_file()), None)
    if found is None and index_dir.is_dir():
        tail = tuple(parts[:-1])
        found = next((c for c in index_dir.rglob(name)
                      if tail and c.parent.relative_to(index_dir).parts[-len(tail):] == tail), None)
    try:
        if found is not None and found.stat().st_mtime >= path.stat().st_mtime:
            return found
    except OSError:
        pass
    return None


class Indexer:
    """One background thread that indexes files in order. ``emit`` sends ``{"type": "index", ...}`` events
    to the window; ``busy()`` says whether a video job is running (indexing then waits)."""

    def __init__(self, emit: Callable[[dict], None], busy: Callable[[], bool]):
        self._emit = emit
        self._busy = busy
        self._lock = threading.Condition()
        self._todo: list[tuple[str, Path, int]] = []
        #: source id -> percent indexed (100 when ready).
        self.state: dict[str, int] = {}
        self._current: tuple[str, Path, int] | None = None
        self._proc: subprocess.Popen | None = None
        self._stopping = False
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------ what to index

    def set_files(self, files: list[tuple[str, Path, int]]) -> None:
        """The files of the open project, in list order. Ones already indexed are marked ready."""
        with self._lock:
            old, self._todo, self.state = self.state, [], {}
            current = self._current
            for source_id, path, video_index in files:
                if index_file(path, video_index):
                    self.state[source_id] = 100
                elif current and current[0] == source_id:
                    self.state[source_id] = old.get(source_id, 0)  # being indexed now: it carries on
                else:
                    self.state[source_id] = 0
                    self._todo.append((source_id, path, video_index))
            if current and current[0] not in self.state:
                self._stop_current()  # that file is no longer in the project
            self._lock.notify_all()
        self._ensure_thread()

    def first(self, source_id: str) -> None:
        """Index this file next (it is being previewed)."""
        with self._lock:
            for n, item in enumerate(self._todo):
                if item[0] == source_id:
                    self._todo.insert(0, self._todo.pop(n))
                    self._lock.notify_all()
                    return

    def ready(self, source_id: str) -> bool:
        return self.state.get(source_id) == 100

    def wake(self) -> None:
        """Something changed (a job finished): look again whether indexing can go on."""
        with self._lock:
            self._lock.notify_all()

    def stop(self) -> None:
        with self._lock:
            self._stopping = True
            self._stop_current()
            self._lock.notify_all()

    # ------------------------------------------------------------ the thread

    def _ensure_thread(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, name="amberkit-indexer", daemon=True)
            self._thread.start()

    def _stop_current(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            tools.kill_tree(self._proc)

    def _run(self) -> None:
        while True:
            with self._lock:
                while not self._stopping and (not self._todo or self._busy()):
                    self._lock.wait(timeout=2)  # also wakes to see whether a job has finished
                if self._stopping:
                    return
                item = self._todo.pop(0)
                self._current = item
            source_id, path, video_index = item
            ok = self._index(source_id, path)
            with self._lock:
                self._current = None
                if source_id in self.state:
                    if ok or index_file(path, video_index):
                        self.state[source_id] = 100
                    else:
                        self.state[source_id] = -1  # could not be indexed: jobs and the preview try themselves
            self._emit({"type": "index", "source": source_id, "percent": self.state.get(source_id, -1)})

    def _index(self, source_id: str, path: Path) -> bool:
        folder = paths.cache_dir() / "indexing"
        folder.mkdir(parents=True, exist_ok=True)
        spec = folder / "index.json"
        request = {"kind": "index", "source": str(path), "cache": str(paths.index_dir())}
        spec.write_text(json.dumps(request), encoding="utf-8")
        try:
            proc = subprocess.Popen([sys.executable, "-m", "amberkit.core.worker", str(spec), "--watch-parent"],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    env=tools.python_env(), **tools.popen_group())
        except OSError:
            return False
        with self._lock:
            self._proc = proc
        assert proc.stdout is not None
        for raw in iter(proc.stdout.readline, b""):
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if isinstance(msg, dict) and msg.get("type") == "index":
                percent = max(0, min(99, int(msg.get("percent", 0))))
                with self._lock:
                    if source_id in self.state:
                        self.state[source_id] = percent
                self._emit({"type": "index", "source": source_id, "percent": percent})
        code = proc.wait()
        with self._lock:
            self._proc = None
        return code == 0
