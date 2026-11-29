"""Runs one job step in its own process: ``python -m amberkit.core.worker <job.json>``.

A separate process keeps a crash in TensorRT, VapourSynth or a plugin away
from the app, and lets the queue cancel a job by ending the process.

It reports on stdout, one JSON object per line:

    {"type": "progress", "frame": 120, "total": 34000, "fps": 13.4}
    {"type": "log", "level": "info", "text": "..."}

and exits 0 on success. On failure the last lines of stderr explain why.

Kinds of step:

* ``engine``: build a TensorRT engine for a model at one picture size.
* ``convert``: convert model weights (.pth, .safetensors) into an ONNX model package.
* ``vapoursynth``: run a job script and pipe its frames into FFmpeg.
* ``ffmpeg``: run FFmpeg alone, reading its ``-progress`` output.
* ``measure``: run a script (on a blank picture) and report the size, length and frame rate it gives.
* ``test``: run a script on the real file and render one frame, to find mistakes in a VS filter.
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

from .tools import CREATE_FLAGS

PROGRESS_EVERY = 0.5  # seconds


def emit(kind: str, **payload) -> None:
    sys.stdout.write(json.dumps({"type": kind, **payload}) + "\n")
    sys.stdout.flush()


def log(text: str, level: str = "info") -> None:
    emit("log", level=level, text=text)


class Rate:
    """Frames per second over the last few seconds."""

    def __init__(self) -> None:
        self.samples: deque[tuple[float, int]] = deque(maxlen=20)
        self.last = 0.0

    def update(self, frame: int, total: int, force: bool = False) -> None:
        now = time.monotonic()
        self.samples.append((now, frame))
        if not force and now - self.last < PROGRESS_EVERY:
            return
        self.last = now
        t0, f0 = self.samples[0]
        fps = (frame - f0) / (now - t0) if now > t0 else 0.0
        emit("progress", frame=frame, total=total, fps=round(fps, 2))


#: Encoder chatter FFmpeg prints even at -loglevel warning.
NOISE = ("Svt[info]", "x265 [info]", "x264 [info]")


def _drain(stream, keep: deque) -> None:
    for line in iter(stream.readline, b""):
        text = line.decode("utf-8", errors="replace").rstrip()
        if text and not text.startswith(NOISE):
            keep.append(text)


def run_engine(job: dict) -> int:
    from . import engines
    from .models import Model

    m = job["model"]
    model = Model(id=m["id"], name=m["name"], path=Path(m["path"]), scale=m["scale"],
                  graph_precision=m["graph_precision"], fp32_islands=m["fp32_islands"],
                  multiple_of=m.get("multiple_of", 1))
    last = [0.0]

    def stage(text: str, percent: float) -> None:
        now = time.monotonic()
        if now - last[0] >= PROGRESS_EVERY:
            last[0] = now
            emit("stage", text=text, percent=round(percent, 1))

    engines.build(model, job["width"], job["height"], job["precision"], Path(job["cache"]), log=log, stage=stage)
    return 0


def run_convert(job: dict) -> int:
    from . import convert

    convert.convert(Path(job["weights"]), Path(job["models"]), log=log)
    return 0


def run_vapoursynth(job: dict) -> int:
    import vapoursynth as vs

    script = Path(job["script"])
    namespace = {"__file__": str(script), "__name__": "__vapoursynth__"}
    exec(compile(script.read_text(encoding="utf-8"), str(script), "exec"), namespace)
    clip = vs.get_output(0)
    if isinstance(clip, vs.VideoOutputTuple):
        clip = clip.clip
    total = clip.num_frames
    log(f"Script ready: {clip.width}×{clip.height}, {total} frames.")

    errors: deque[str] = deque(maxlen=40)
    proc = subprocess.Popen(job["ffmpeg"], stdin=subprocess.PIPE, stderr=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, creationflags=CREATE_FLAGS)
    reader = threading.Thread(target=_drain, args=(proc.stderr, errors), daemon=True)
    reader.start()
    rate = Rate()
    try:
        clip.output(proc.stdin, y4m=True, progress_update=lambda done, all_: rate.update(done, all_))
        proc.stdin.close()
    except (BrokenPipeError, OSError, vs.Error) as exc:
        proc.kill()
        proc.wait()
        reader.join(timeout=2)
        detail = "\n".join(errors) or str(exc)
        print(f"The encode stopped: {detail}", file=sys.stderr)
        return 1
    code = proc.wait()
    reader.join(timeout=5)
    rate.update(total, total, force=True)
    for line in errors:
        log(line, "warn")
    if code != 0:
        print("FFmpeg failed:\n" + "\n".join(errors), file=sys.stderr)
        return code or 1
    return 0


def _script_clip(path: Path):
    import vapoursynth as vs

    namespace = {"__file__": str(path), "__name__": "__vapoursynth__"}
    exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), namespace)
    clip = namespace.get("clip")
    if not isinstance(clip, vs.VideoNode):
        raise RuntimeError("The script did not leave a picture in clip.")
    return clip


def _about(clip) -> dict:
    return {"width": clip.width, "height": clip.height, "frames": clip.num_frames,
            "fps": [clip.fps.numerator, clip.fps.denominator], "format": clip.format.name if clip.format else ""}


def run_measure(job: dict) -> int:
    emit("measure", **_about(_script_clip(Path(job["script"]))))
    return 0


def run_test(job: dict) -> int:
    clip = _script_clip(Path(job["script"]))
    frame = min(max(0, int(job.get("frame", 0))), clip.num_frames - 1)
    clip.get_frame(frame)
    emit("measure", **_about(clip), frame=frame)
    return 0


def run_runtime(job: dict) -> int:
    """VapourSynth's version and its plugins. Run here, not in the app: plugins load native libraries
    (OpenCL, LLVM) that can clash with the window's own."""
    import vapoursynth as vs

    emit("runtime", vapoursynth=f"R{vs.core.core_version.release_major}",
         plugins=sorted(p.namespace for p in vs.core.plugins()))
    return 0


def run_ffmpeg(job: dict) -> int:
    total = int(job.get("frames") or 0)
    errors: deque[str] = deque(maxlen=40)
    proc = subprocess.Popen(job["ffmpeg"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            creationflags=CREATE_FLAGS)
    reader = threading.Thread(target=_drain, args=(proc.stderr, errors), daemon=True)
    reader.start()
    rate = Rate()
    for raw in iter(proc.stdout.readline, b""):
        key, _, value = raw.decode("utf-8", errors="replace").strip().partition("=")
        if key == "frame" and value.isdigit():
            rate.update(int(value), total)
    code = proc.wait()
    reader.join(timeout=5)
    for line in errors:
        log(line, "warn")
    if code != 0:
        print("FFmpeg failed:\n" + "\n".join(errors), file=sys.stderr)
        return code or 1
    rate.update(total, total, force=True)
    return 0


def _end_with_parent() -> None:
    """Stop this worker and what it started once the app that started it is gone.

    The app holds this process's stdin open and never writes to it, so it reads as closed only when the
    app has exited, even if it crashed or was killed. Works the same on Linux and Windows.
    """
    def watch() -> None:
        import os

        try:
            # The raw descriptor, not sys.stdin: a thread blocked inside a buffered reader stops Python
            # from shutting down cleanly when the job ends normally.
            fd = sys.stdin.fileno()
            while os.read(fd, 4096):
                pass
        except (OSError, ValueError):
            return

        if sys.platform == "win32":
            from pathlib import Path as _P

            taskkill = _P(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
            subprocess.run([str(taskkill), "/T", "/F", "/PID", str(os.getpid())], capture_output=True,
                           creationflags=CREATE_FLAGS, check=False)
        else:
            import signal

            if os.getpgrp() == os.getpid():  # the worker leads its own group (tools.popen_group)
                os.killpg(os.getpgrp(), signal.SIGKILL)
        os._exit(1)

    threading.Thread(target=watch, name="amberkit-parent", daemon=True).start()


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    if "--watch-parent" in argv:  # the queue passes this; a worker run by hand does not watch
        _end_with_parent()
    argv = [a for a in argv if a != "--watch-parent"]
    job = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    runner = {"engine": run_engine, "convert": run_convert, "vapoursynth": run_vapoursynth,
              "ffmpeg": run_ffmpeg, "measure": run_measure, "test": run_test,
              "runtime": run_runtime}[job["kind"]]
    try:
        return runner(job)
    except Exception as exc:  # report every failure in plain words, the full trace in the log file
        import traceback

        traceback.print_exc()
        if job.get("script"):
            # The line of the job script where it went wrong, so a VS filter's mistake can be pointed at.
            lines = [f.lineno for f in traceback.extract_tb(exc.__traceback__) if f.filename == job["script"]]
            emit("error", text=str(exc).strip().splitlines()[-1] if str(exc).strip() else type(exc).__name__,
                 line=lines[-1] if lines else 0)
        print(f"{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
