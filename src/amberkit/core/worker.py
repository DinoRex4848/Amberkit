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
* ``index``: index a video with BestSource ahead of the preview and jobs, at the lowest priority.

Run with ``--preview`` instead of a job file, it stays running and renders preview frames on request
(see ``run_preview``).
"""
from __future__ import annotations

import json
import os
import shutil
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

    engines.build(model, job["width"], job["height"], job["precision"], Path(job["cache"]), log=log, stage=stage,
                  dynamic=bool(job.get("dynamic")))
    return 0


def run_benchmark(job: dict) -> int:
    """Time an engine on a test picture of its size: frames per second, copies to and from the GPU included
    (as a job runs it). The result goes into the engine's .json, where Library > Models shows it."""
    import numpy as np
    import tensorrt as trt

    from .trt_runtime import Session

    path = Path(job["engine"])
    engine = trt.Runtime(trt.Logger(trt.Logger.ERROR)).deserialize_cuda_engine(path.read_bytes())
    if engine is None:
        raise RuntimeError("The engine could not be loaded. Build it again (delete its engines first).")
    session = Session(engine, (3, int(job["height"]), int(job["width"])))
    picture = np.random.default_rng(1).random(session.input_shape, dtype=np.float32).astype(session.dtype)
    log("Warming up.")
    for _ in range(3):
        session.run(picture)
    frames, started = 0, time.monotonic()
    while frames < 200 and (frames < 10 or time.monotonic() - started < 6):
        session.run(picture)
        frames += 1
        emit("stage", text=f"Measuring: {frames} frames", percent=min(99, 100 * (time.monotonic() - started) / 6))
    fps = frames / (time.monotonic() - started)
    about = path.with_suffix(".json")
    try:
        data = json.loads(about.read_text(encoding="utf-8"))
        data["benchmark_fps"] = round(fps, 2)
        # A dynamic engine runs many sizes, each at its own speed: kept by size.
        data.setdefault("benchmarks", {})[f"{session.input_shape[2]}x{session.input_shape[1]}"] = round(fps, 2)
        data["benchmarked"] = time.strftime("%Y-%m-%d %H:%M:%S")
        partial = about.with_name(about.name + ".partial")
        partial.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(partial, about)
    except (OSError, ValueError):
        pass
    emit("benchmark", fps=round(fps, 2))
    log(f"{fps:.1f} frames per second at {session.input_shape[2]}×{session.input_shape[1]}.", "ok")
    return 0


def run_convert(job: dict) -> int:
    from . import convert

    convert.convert(Path(job["weights"]), Path(job["models"]), log=log, extra=job.get("extra"),
                    model_id=str(job.get("model_id") or ""))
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


def _lowest_priority() -> None:
    """Run at the lowest priority, so background work never slows a job or the window."""
    import os

    try:
        if sys.platform == "win32":
            import ctypes

            idle = 0x40  # IDLE_PRIORITY_CLASS
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), idle)
        else:
            os.nice(19)
    except (OSError, AttributeError):
        pass


def run_index(job: dict) -> int:
    """Index one video with BestSource (see core/indexer.py), reporting how far it has got."""
    import re

    import vapoursynth as vs

    _lowest_priority()
    done = re.compile(r"index progress (\d+)%")

    def on_log(level: int, text: str) -> None:
        found = done.search(text)
        if found:
            emit("index", percent=int(found.group(1)))

    vs.core.add_log_handler(on_log)
    clip = vs.core.bs.VideoSource(job["source"], cachepath=job["cache"], showprogress=1)
    emit("index", percent=100, frames=clip.num_frames)
    return 0


def run_preview(folder: Path) -> int:
    """Render preview frames on request until stdin closes (see core/preview.py).

    A request names a script, a frame and the outputs wanted. The script leaves the pictures to show in
    variables of those names, as 8-bit RGB. The last few scripts stay open, so the next frame of the same
    script only costs decoding it.
    """
    import gc
    import os
    import traceback
    from collections import OrderedDict

    import numpy as np
    import vapoursynth as vs

    folder.mkdir(parents=True, exist_ok=True)
    opened: OrderedDict[str, dict] = OrderedDict()
    stdin = sys.stdin.buffer
    for raw in iter(stdin.readline, b""):
        try:
            req = json.loads(raw)
        except ValueError:
            continue
        rid = req.get("id")
        script = str(req.get("script") or "")
        try:
            outs = opened.get(script)
            if outs is None:
                # Close older scripts first: each one running a model holds that model's GPU memory, and a
                # new one needs room. The last one stays, so going back to it is quick.
                while len(opened) > 1:
                    opened.popitem(last=False)
                if "model(" in script and any("model(" in old for old in opened):
                    opened.clear()
                gc.collect()
                namespace: dict = {"__name__": "__vapoursynth__"}
                exec(compile(script, "<preview>", "exec"), namespace)
                outs = {k: v for k, v in namespace.items()
                        if k in ("source", "result", "encoder_input") and isinstance(v, vs.VideoNode)}
                opened[script] = outs
            else:
                opened.move_to_end(script)
            frames, total = {}, 0
            for name in req.get("outputs", []):
                clip = outs.get(name)
                if clip is None:
                    continue
                total = clip.num_frames
                n = min(max(0, int(req.get("frame", 0))), clip.num_frames - 1)
                f = clip.get_frame(n)
                rgb = np.empty((clip.height, clip.width, 3), dtype=np.uint8)
                for p in range(3):
                    rgb[:, :, p] = np.asarray(f[p])
                path = folder / f"{name}.rgb"
                rgb.tofile(path)
                frames[name] = {"path": str(path), "width": clip.width, "height": clip.height}
            stats = None
            if req.get("encode") and outs.get("encoder_input") is not None:
                frames["encoded"], stats = _preview_encode(outs["encoder_input"], req["encode"], folder, rid)
            emit("frame", id=rid, frames=frames, num_frames=total, encode=stats)
        except _Cancelled:
            emit("cancelled", id=rid)
        except Exception as exc:  # the script's own mistake, or a plugin's: say which line
            opened.pop(script, None)
            lines = [f.lineno for f in traceback.extract_tb(exc.__traceback__) if f.filename == "<preview>"]
            if isinstance(exc, SyntaxError) and exc.filename == "<preview>":
                lines.append(exc.lineno or 0)
            text = str(exc).strip().splitlines()[-1] if str(exc).strip() else type(exc).__name__
            emit("error", id=rid, text=text, line=lines[-1] if lines else 0)
    os._exit(0)  # stdin closed: the app is gone


class _Cancelled(Exception):
    """A Preview Encode given up because a newer frame was asked for."""


def _preview_encode(clip, enc: dict, folder: Path, rid: int) -> tuple[dict, dict]:
    """Preview Encode: encode a short stretch of the picture with the job's encoder settings, decode it
    back, and give the frame wanted as RGB, with the stretch's size for a bitrate estimate.

    The app gives up on it by leaving a file ``cancel-<id>`` in the folder (see PreviewWorker.cancel_encode):
    an encode takes seconds, and the next frame must not wait for it."""
    import numpy as np
    import vapoursynth as vs

    core = vs.core
    # The last stretch and its index (BestSource writes one for a stretch of 100 frames or more). On
    # Windows a file still open is skipped, and goes next time.
    flag = folder / f"cancel-{rid}"
    for old in [*folder.glob("encoded-*"), *(f for f in folder.glob("cancel-*") if f != flag)]:
        try:
            if old.is_dir():
                shutil.rmtree(old, ignore_errors=True)
            else:
                old.unlink(missing_ok=True)
        except OSError:
            pass
    out = folder / f"encoded-{rid}.mkv"
    start, end = int(enc["start"]), int(enc["end"])
    cmd = [str(out) if a == "{out}" else a for a in enc["cmd"]]
    errors: deque[str] = deque(maxlen=20)
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            creationflags=CREATE_FLAGS)
    reader = threading.Thread(target=_drain, args=(proc.stderr, errors), daemon=True)
    reader.start()
    cancelled = False

    def check(*_: int) -> None:
        nonlocal cancelled
        if not cancelled and flag.exists():
            cancelled = True
            proc.kill()  # FFmpeg alone, started by this worker

    try:
        clip[start:end].output(proc.stdin, y4m=True, progress_update=check)
        proc.stdin.close()
    except (BrokenPipeError, OSError, vs.Error):
        pass
    while proc.poll() is None:  # the encoder finishing its last frames
        check()
        time.sleep(0.05)
    code = proc.wait()
    reader.join(timeout=5)
    if cancelled or flag.exists():
        flag.unlink(missing_ok=True)
        raise _Cancelled()
    if code != 0 or not out.is_file():
        raise RuntimeError("The encoder failed: " + (errors[-1] if errors else f"FFmpeg ended with code {code}"))
    decoded = core.bs.VideoSource(str(out), cachepath=str(folder / "encoded-index"))  # removed above, next time
    shown = core.resize.Bicubic(decoded, format=vs.RGB24, matrix_in_s=enc["matrix"], range_in_s=enc["range"],
                                dither_type="error_diffusion")
    scale = int(enc.get("scale") or 1)
    if scale > 1:
        shown = core.resize.Bicubic(shown, width=max(2, shown.width // scale), height=max(2, shown.height // scale))
    n = min(max(0, int(enc["target"]) - start), shown.num_frames - 1)
    f = shown.get_frame(n)
    rgb = np.empty((shown.height, shown.width, 3), dtype=np.uint8)
    for p in range(3):
        rgb[:, :, p] = np.asarray(f[p])
    path = folder / "encoded.rgb"
    rgb.tofile(path)
    return ({"path": str(path), "width": shown.width, "height": shown.height},
            {"bytes": out.stat().st_size, "frames": decoded.num_frames})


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
    if argv and argv[0] == "--preview":
        return run_preview(Path(argv[1]))
    if "--watch-parent" in argv:  # the queue passes this; a worker run by hand does not watch
        _end_with_parent()
    argv = [a for a in argv if a != "--watch-parent"]
    job = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    runner = {"engine": run_engine, "convert": run_convert, "benchmark": run_benchmark, "vapoursynth": run_vapoursynth,
              "ffmpeg": run_ffmpeg, "measure": run_measure, "test": run_test,
              "runtime": run_runtime, "index": run_index}[job["kind"]]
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
