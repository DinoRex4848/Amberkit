"""Preview frames: a worker that stays running and renders frames of a script on request.

VapourSynth never runs in the app's own process (its plugins load libraries that clash with the window's),
so the preview has a worker of its own, started the first time a frame is wanted. It keeps the last few
scripts it ran open, so stepping through frames, or switching between files, does not open them again.

A request is one JSON line on the worker's stdin; the answer is one JSON line on its stdout, and the
pictures themselves are written to files as plain RGB, three bytes a pixel, row after row (no compression,
so the preview shows exactly the pixels a job makes). See ``worker.run_preview``.

Frames are kept in a cache of a set size (Settings > Preview > Preview cache size), so going back to a
frame already seen is instant.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Callable

from . import paths, pipeline, tools

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MAX_CLIPBOARD_PNG = 128 * 1024 * 1024  # 128 MiB: plenty for an 8K lossless PNG frame


class PreviewError(RuntimeError):
    """The script failed. ``line`` is the line of the preview script it failed on (0 when unknown)."""

    def __init__(self, text: str, line: int = 0):
        super().__init__(text)
        self.line = line


class PreviewBusy(PreviewError):
    """The frame could not be rendered as planned: the worker was stopped for a job, or the script loads a
    model while a job has the GPU. Plan it again (with stand-ins) and ask once more."""

    def __init__(self) -> None:
        super().__init__("A job is using the GPU.")


class FrameCache:
    """Rendered frames, newest last, up to ``limit`` bytes."""

    def __init__(self, limit: int):
        self.limit = limit
        self._items: OrderedDict[tuple, dict] = OrderedDict()
        self._size = 0

    def get(self, key: tuple) -> dict | None:
        item = self._items.get(key)
        if item is not None:
            self._items.move_to_end(key)
        return item

    def put(self, key: tuple, item: dict) -> None:
        size = sum(len(f["data"]) for f in item["frames"].values())
        if key in self._items:
            self._size -= self._items.pop(key)["size"]
        self._items[key] = {**item, "size": size}
        self._size += size
        while self._size > self.limit and len(self._items) > 1:
            _, old = self._items.popitem(last=False)
            self._size -= old["size"]

    def clear(self) -> None:
        self._items.clear()
        self._size = 0


class PreviewWorker:
    """The running worker. One request at a time; a request that has been overtaken by a newer one before
    its turn comes is not run at all (scrubbing asks for many frames, only the last one matters)."""

    def __init__(self) -> None:
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        #: Tickets have a lock of their own: a new request takes its place in line at once, even while
        #: another is rendering.
        self._ticket_lock = threading.Lock()
        #: The id of the Preview Encode being rendered, if one is.
        self._encoding: int | None = None
        self._ticket = 0
        self._ids = 0
        #: Counts stops: a render that sees it change was cut short on purpose, and does not start again.
        self._stops = 0
        #: Asked before a script runs; False refuses it (a model while a job has the GPU, see PreviewBusy).
        self.gate: Callable[[str], bool] | None = None
        self.folder = paths.cache_dir() / "preview"

    def _start(self) -> subprocess.Popen:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        self.folder.mkdir(parents=True, exist_ok=True)
        # No --watch-parent: the worker reads its requests from stdin, and ends when stdin closes.
        self._proc = subprocess.Popen([sys.executable, "-m", "amberkit.core.worker", "--preview", str(self.folder)],
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                      env=tools.python_env(), **tools.popen_group())
        return self._proc

    def ticket(self) -> int:
        """Take a place in line; ``render`` returns None for a place overtaken by a newer one."""
        with self._ticket_lock:
            self._ticket += 1
            return self._ticket

    def cancel_encode(self) -> None:
        """Give up on the Preview Encode being rendered, if any: a newer frame was asked for. Its
        ``render`` returns None."""
        rid = self._encoding
        if rid is not None:
            try:
                (self.folder / f"cancel-{rid}").touch()
            except OSError:
                pass

    def render(self, script: str, frame: int, outputs: list[str], scale: int, ticket: int | None = None,
               timeout: float = 120, encode: dict | None = None, memory_limit: int = 0) -> dict | None:
        """Render ``frame`` of the script's ``outputs`` ("source", "result"). Returns {"frames": {name:
        {"width", "height", "data"}}, "num_frames", "encode", "source_rect"}, or None if a newer request came first.

        ``encode`` (Preview Encode) also encodes frames ``start`` to ``end`` of the script's
        ``encoder_input`` with the FFmpeg command ``cmd`` and adds the decoded ``target`` frame as "encoded";
        "encode" in the answer then holds the encoded stretch's size in bytes and its frames."""
        with self._lock:
            if ticket is not None and ticket != self._ticket:
                return None
            if self.gate is not None and not self.gate(script):
                raise PreviewBusy()
            stops = self._stops
            self._ids += 1
            request = {"id": self._ids, "script": script, "frame": frame, "outputs": outputs, "scale": scale,
                       "memory_limit": max(0, int(memory_limit)), **({"encode": encode} if encode else {})}
            for attempt in (1, 2):
                proc = self._start()
                assert proc.stdin and proc.stdout
                try:
                    self._encoding = request["id"] if encode else None
                    proc.stdin.write((json.dumps(request) + "\n").encode("utf-8"))
                    proc.stdin.flush()
                    answer = self._read(proc, request["id"], timeout)
                    break
                except (BrokenPipeError, OSError, EOFError, ValueError):
                    self.stop_locked()
                    if stops != self._stops or (self.gate is not None and not self.gate(script)):
                        raise PreviewBusy() from None  # stopped for a job or for closing, not crashed
                    # The worker crashed (a plugin, the GPU): start a new one and try once more.
                    if attempt == 2:
                        raise PreviewError("The preview stopped without saying why. Try another frame, or check "
                                           "the layers.") from None
                finally:
                    self._encoding = None
            if answer.get("type") == "cancelled":
                return None
            if answer.get("type") == "error":
                raise PreviewError(str(answer.get("text") or "The script failed."), int(answer.get("line") or 0))
            frames = {}
            for name, info in (answer.get("frames") or {}).items():
                path = Path(info["path"])
                frames[name] = {"width": int(info["width"]), "height": int(info["height"]), "data": path.read_bytes()}
            return {"frames": frames, "num_frames": int(answer.get("num_frames") or 0), "encode": answer.get("encode"),
                    "source_rect": answer.get("source_rect")}

    @staticmethod
    def _read(proc: subprocess.Popen, request_id: int, timeout: float) -> dict:
        result: dict = {}

        def read() -> None:
            assert proc.stdout
            for raw in iter(proc.stdout.readline, b""):
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(msg, dict) and msg.get("id") == request_id:
                    result.update(msg)
                    return

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        reader.join(timeout)
        if reader.is_alive():
            tools.kill_tree(proc)
            raise PreviewError("The preview took more than two minutes for one frame, so it was stopped.")
        if not result:
            raise EOFError
        return result

    def stop_locked(self) -> None:
        if self._proc is not None:
            try:
                if self._proc.stdin:
                    self._proc.stdin.close()
            except OSError:
                pass
            tools.kill_tree(self._proc, grace=1.0)
        self._proc = None

    def stop(self) -> None:
        """End the worker now, giving back its memory, without waiting for a frame in progress (a Preview
        Encode can take seconds): the render that was waiting gives up (PreviewBusy)."""
        self._stops += 1
        proc = self._proc
        if proc is not None:
            tools.kill_tree(proc, grace=1.0)
            try:
                proc.wait(timeout=3)  # its GPU memory is free once it has gone
            except subprocess.TimeoutExpired:
                pass
        with self._lock:
            self.stop_locked()


def script_key(script: str) -> str:
    return hashlib.sha256(script.encode("utf-8")).hexdigest()[:20]


def save_clipboard_png(data: bytes, name: str, folder: Path | None = None, keep: int = 20) -> Path:
    """Write a lossless PNG frame into the clipboard cache folder and prune older copies.

    Keeping the file on disk lets the native clipboard carry both the image (for pasting into apps) and the
    file itself (for pasting straight into a folder in Explorer or a Linux file manager).
    """
    if not data.startswith(PNG_MAGIC):
        raise ValueError("Expected a PNG image.")
    if len(data) > MAX_CLIPBOARD_PNG:
        raise ValueError("The frame image is too large to copy.")
    dest = folder or (paths.cache_dir() / "clipboard")
    dest.mkdir(parents=True, exist_ok=True)
    raw = name[:-4] if name.lower().endswith(".png") else name
    stem = pipeline.clean_name(pipeline.clean_name(raw).lstrip(".")[:120]).lstrip(".") or "frame"
    stamp = time.strftime("%H-%M-%S")
    base = f"{stem} - {stamp}"
    target = dest / f"{base}.png"
    n = 2
    while target.exists():
        target = dest / f"{base}-{n}.png"
        n += 1
    target.write_bytes(data)
    # Keep the newest copies so recent clipboard pastes stay valid, without letting the cache grow forever.
    try:
        files = sorted((p for p in dest.glob("*.png") if p.is_file()), key=lambda p: p.stat().st_mtime_ns)
        for old in files[:-max(1, keep)]:
            try:
                old.unlink(missing_ok=True)
            except OSError:
                pass
    except OSError:
        pass
    return target
