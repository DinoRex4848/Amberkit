"""Live export measurements. All sampling stays in the export worker."""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any, BinaryIO, Callable

WINDOW = 10.0
INTERVAL = 0.5


class Hardware:
    """System-wide counters. A missing driver or unsupported counter never stops an export."""

    def __init__(self) -> None:
        self.cpu = self.nv = self.device = None
        self.name = ""
        try:
            import psutil

            psutil.cpu_percent()  # prime the interval on this sampling thread
            self.cpu = psutil
        except Exception:
            pass
        try:
            import pynvml

            pynvml.nvmlInit()
            self.nv = pynvml
            self.device = pynvml.nvmlDeviceGetHandleByIndex(0)
            self.name = pynvml.nvmlDeviceGetName(self.device)
        except Exception:
            pass

    def read(self) -> dict:
        values = {}
        if self.cpu:
            try:
                values["cpu"] = self.cpu.cpu_percent()
            except Exception:
                pass
        if self.device is not None:
            values["gpuName"] = self.name
            try:
                load = self.nv.nvmlDeviceGetUtilizationRates(self.device).gpu
                if 0 <= load <= 100:
                    values["gpu"] = load
            except Exception:
                pass
            try:
                memory = self.nv.nvmlDeviceGetMemoryInfo(self.device)
                if 0 <= memory.used <= memory.total and memory.total > 0:
                    values.update(vram=round(memory.used / 2**20), vramTotal=round(memory.total / 2**20))
            except Exception:
                pass
        return values

    def close(self) -> None:
        if self.nv:
            try:
                self.nv.nvmlShutdown()
            except Exception:
                pass


class FramePipe:
    """Time each Y4M frame from its first write through its delivery callback.

    VapourSynth can write one row at a time. Read the clock twice per frame, never per row.
    Keep cumulative counters so the sampler can calculate rates without delaying the writer.
    """

    def __init__(self, stream: BinaryIO) -> None:
        self.stream = stream
        self.start = None
        self.fastest = float("inf")
        self.counts = (0, 0.0, 0.0)  # frames, seconds writing, estimated seconds waiting
        self.finished = None

    def write(self, data: memoryview) -> int:
        if self.start is None:
            self.start = time.monotonic()
        return self.stream.write(data)

    def flush(self) -> None:
        self.stream.flush()

    def delivered(self, frame: int, total: int) -> None:
        if frame and self.start is not None:
            now = time.monotonic()
            elapsed = now - self.start
            self.start = None
            # A transfer always costs something, even when FFmpeg is ready.
            self.fastest = min(self.fastest, elapsed)
            _, writing, waiting = self.counts
            self.counts = (frame, writing + elapsed, waiting + elapsed - self.fastest)
            if frame == total:
                self.finished = now


def _limit(wait: float, writing: float) -> str:
    if wait >= 30:
        return "ffmpeg"
    if wait <= 10 and writing < 35:
        return "processing"
    return "balanced"


class Monitor:
    """Read FFmpeg's output count independently of VS. Keep ten seconds of samples and full-run totals."""

    def __init__(self, total: int, pipe: FramePipe | None, emit: Callable) -> None:
        self.total, self.pipe, self.emit = total, pipe, emit
        self.frames = 0
        self.started = time.monotonic()
        self.samples = deque([(self.started, 0, 0, 0.0, 0.0)])
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._sample, daemon=True)
        self.sums: dict[str, float] = {}
        self.counts: dict[str, int] = {}
        self.hardware: dict[str, Any] = {}
        self.limit = "warming"
        self.candidate = ""

    def read_progress(self, stream: BinaryIO) -> None:
        for line in stream:
            key, _, value = line.partition(b"=")
            if key == b"frame" and value.strip().isdigit():
                self.frames = int(value)

    def _sample(self) -> None:
        hardware = Hardware()
        try:
            while not self.stop.wait(INTERVAL):
                readings = hardware.read()
                if self.stop.is_set():
                    break
                self.tick(time.monotonic(), readings)
        finally:
            hardware.close()

    def finish(self) -> None:
        ended = time.monotonic()
        self.stop.set()
        self.thread.join(timeout=1)
        self.tick(ended, {}, final=True)

    def tick(self, now: float, readings: dict, final: bool = False) -> None:
        elapsed = max(0.001, now - self.started)
        frames = self.frames
        sent, writing, waiting = self.pipe.counts if self.pipe else (0, 0.0, 0.0)
        self.samples.append((now, frames, sent, writing, waiting))
        while len(self.samples) > 2 and self.samples[1][0] <= now - WINDOW:
            self.samples.popleft()
        start, prev, prev_sent, prev_write, prev_wait = self.samples[0]
        span = max(0.001, now - start)
        fps = round(max(0, frames - prev) / span, 2)
        stats = {"seconds": round(elapsed, 2), "fps": fps, "average": round(frames / elapsed, 2)}
        if self.pipe:
            # Once VS has sent the last frame, count the remaining time only against FFmpeg.
            end = self.pipe.finished or now
            active = max(0.001, end - self.started)
            recent = max(0.001, end - start)
            wait = min(100.0, 100 * (waiting - prev_wait) / recent)
            write = 100 * (writing - prev_write) / recent
            state = "warming"
            if self.pipe.finished:
                state = "finishing"
            elif elapsed >= 3 and frames and sent >= 8 and sent > prev_sent:
                # Two successive readings must agree before changing the diagnosis.
                candidate = _limit(wait, write)
                if candidate == self.candidate:
                    self.limit = candidate
                self.candidate = candidate
                state = self.limit
            stats.update(vsFps=round((sent - prev_sent) / recent, 2), wait=round(wait, 1), limit=state)
            if final:
                stats.update(vsFps=round(sent / active, 2), wait=round(100 * waiting / active, 1),
                             limit=_limit(100 * waiting / active, 100 * writing / active)
                             if self.limit != "warming" else None)
        for key in ("cpu", "gpu", "vram"):
            if key in readings:
                self.sums[key] = self.sums.get(key, 0.0) + readings[key]
                self.counts[key] = self.counts.get(key, 0) + 1
        self.hardware.update({k: readings[k] for k in ("gpuName", "vramTotal") if k in readings})
        if final:
            stats.update(self.hardware)
            stats.update({k: round(v / self.counts[k], 1) for k, v in self.sums.items()})
        else:
            stats.update(readings)
        self.emit("progress", frame=frames, total=self.total, fps=fps, performance=stats, final=final)
