"""Encoding benchmark: how fast the recipe's encoder runs at the output's picture size, on its own.

During a job, VapourSynth feeds FFmpeg through a pipe, so the job runs at the speed of the slower of the two
and one fps figure cannot tell them apart. The model side has its own benchmark (worker ``benchmark``); this
is the encoder's.

A few seconds from the middle of a real file are enlarged to the output size with a plain resize (no model,
no VS filters), written out as raw frames, and then encoded from that file with the recipe's arguments. The
timing covers FFmpeg alone: decoding the source and resizing happen before it starts. Results are kept in
``encode-benchmarks.json`` in the data folder, by encoder arguments and picture size.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from fractions import Fraction
from pathlib import Path
from typing import Any

from . import paths
from .probe import MediaInfo

#: Seconds of video to encode, and the most raw frames to write (bytes): 4K 10-bit is about 25 MB a frame.
SECONDS = 5.0
MAX_BYTES = 2_500_000_000
MIN_FRAMES = 48

_BYTES = {"YUV420P8": 1.5, "YUV420P10": 3.0, "YUV420P12": 3.0}


def results_path() -> Path:
    return paths.data_dir() / "encode-benchmarks.json"


def key(video_args: list[str], width: int, height: int, fmt: str) -> str:
    """What a result is stored under: the encoder's arguments, the picture size and the format handed over."""
    text = json.dumps([list(video_args), width, height, fmt])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def load() -> dict[str, dict[str, Any]]:
    try:
        data = json.loads(results_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def store(result_key: str, result: dict[str, Any], path: Path | None = None) -> None:
    """Keep a result, replacing an older one for the same settings. Written to a .partial and renamed, so a
    reader never sees half a file."""
    path = path or results_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    data[result_key] = result
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    partial.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(partial, path)


def frame_count(width: int, height: int, fmt: str, fps: Fraction, total: int) -> int:
    """How many frames to encode: about ``SECONDS`` of video, fewer for large pictures (the raw frames are
    written to disk first), never more than the file has."""
    per_frame = width * height * _BYTES.get(fmt, 3.0)
    wanted = round(SECONDS * float(fps or 24))
    return max(1, min(total, max(MIN_FRAMES, min(wanted, int(MAX_BYTES // per_frame)))))


def script(source: Path, info: MediaInfo, width: int, height: int, fmt: str, matrix: str, rng: str,
           start: int, count: int, index_dir: str, rgb: bool) -> str:
    """A VapourSynth script giving ``count`` frames of the source from ``start``, at ``width``×``height`` in the
    encoder's format. A plain Bicubic resize stands in for the model: what matters is real picture content at
    the output size."""
    src_range = "full" if info.color_range == "pc" and not rgb else "limited"
    matrix_arg = f", matrix_s={matrix!r}" if rgb else ""
    cache = f", cachepath={index_dir!r}" if index_dir else ""
    return "\n".join([
        f"# Amberkit encoding benchmark for {source.name}",
        "import vapoursynth as vs",
        "core = vs.core",
        f"clip = core.bs.VideoSource({str(source)!r}{cache})",
        f"clip = clip[{start}:{start + count}]",
        f"clip = core.resize.Bicubic(clip, {width}, {height}, format=vs.{fmt}{matrix_arg}, "
        f"range_in_s={src_range!r}, range_s={rng!r}, dither_type='error_diffusion')",
        "clip.set_output()",
        "",
    ])


def ffmpeg_command(ffmpeg: Path | str, frames: Path, video_args: list[str], out: Path) -> list[str]:
    """FFmpeg encoding the raw frames with the recipe's video arguments, reporting progress on stdout."""
    return [str(ffmpeg), "-hide_banner", "-nostdin", "-loglevel", "error", "-nostats", "-progress", "pipe:1",
            "-y", "-f", "yuv4mpegpipe", "-i", str(frames), *video_args, "-an", "-f", "matroska", str(out)]


def steady_fps(samples: list[tuple[float, int]], frames: int, started: float, ended: float) -> float:
    """Frames per second once the encoder is under way. Encoders take a moment to start (reading ahead,
    setting up threads), which on a few seconds of video would make them look slower than they run in a
    whole episode, so timing starts at the first progress report past a tenth of the frames."""
    after = [(t, f) for t, f in samples if f >= max(1, frames // 10) and f < frames]
    if after:
        t0, f0 = after[0]
        if ended - t0 > 0.2 and frames > f0:
            return (frames - f0) / (ended - t0)
    return frames / max(ended - started, 1e-6)


def result(fps: float, cores: float | None, kbps: float, frames: int, width: int, height: int, fmt: str,
           video_args: list[str], source: str) -> dict[str, Any]:
    return {"fps": round(fps, 2), "cores": round(cores, 1) if cores is not None else None, "kbps": round(kbps),
            "frames": frames, "width": width, "height": height, "format": fmt, "args": list(video_args),
            "source": source, "when": time.strftime("%Y-%m-%d %H:%M:%S")}
