"""The queue: every kind of work, run one job at a time in a worker process.

Engine builds queue themselves ahead of the jobs that need them. A job is
planned again just before it runs, so it uses the engine that was built for
it and the files as they are at that moment.

Outputs are written as ``.partial``, checked, then renamed into place
(rule 9). The source is never touched.
"""
from __future__ import annotations

import errno
import itertools
import json
import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import outputs, paths, pipeline, tools, worker
from .pipeline import EngineNeed, Plan
from .probe import MediaInfo, ProbeError, audio_lead, keyframe_before, probe

ACTIVE = {"queued", "running"}
#: Audio stored further ahead of its video than this makes seeking go silent (seconds).
AUDIO_LEAD_LIMIT = 3.0
LOG_LIMIT = 2000


@dataclass
class Job:
    id: str
    kind: str  # "engine", "benchmark", "encode_benchmark", "convert", "download" or "video"
    name: str
    source: str = ""
    path: Path | None = None
    info: MediaInfo | None = None
    recipe: dict | None = None
    need: EngineNeed | None = None
    weights: Path | None = None
    #: A catalog entry to download (see core/catalog.py), for a "download" job.
    download: dict | None = None
    #: What an "encode_benchmark" job encodes (see Queue.add_encode_benchmark).
    bench: dict | None = None
    #: Output name (no extension) and title for this file, when the user set them.
    out_name: str = ""
    out_title: str | None = None
    #: Track ids unchecked in Tracks, left out of the output (the older way of saying it).
    drop: list[str] = field(default_factory=list)
    #: The track arrangement from Tracks (see core/tracks.py); None keeps the source's.
    tracks: list[dict] | None = None
    #: An output made before that this job may keep from (see core/outputs.py): {"from": its path,
    #: "route": what the check before Start found}. Looked at again when the job runs.
    reuse: dict | None = None
    #: First and last frame kept, set in the preview; None keeps the whole file.
    trim: list[int] | None = None
    #: Where the job will write, as planned when it was queued (so two jobs never share an output).
    target: Path | None = None
    depends: list[str] = field(default_factory=list)
    existing: str = "overwrite"  # what to do if the output appears meanwhile: "overwrite" or "rename"
    route: str = ""
    state: str = "queued"
    progress: float = 0.0
    detail: str = "Waiting"
    fps: float = 0.0
    frames: int = 0
    # Small, immutable snapshots for the live report. Keep the graph out of whole-queue broadcasts.
    performance: dict | None = None
    folder: Path | None = None
    plan: Plan | None = None
    output: str = ""
    started: float = 0.0
    finished: float = 0.0
    log: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "source": self.source, "name": self.name,
            "depends": list(self.depends),
            # A download adds a model, as a conversion does: the window reads the model list again after either.
            "kind": "video", "engine": self.kind == "engine", "convert": self.kind in ("convert", "download"),
            "benchmark": self.kind == "benchmark",
            # Timing the encoder (Encode > Benchmark the encoder), and which settings and size it is for.
            "encodeBenchmark": self.kind == "encode_benchmark",
            "benchKey": self.bench["key"] if self.bench else "",
            "route": self.route, "state": self.state, "progress": round(self.progress, 2), "detail": self.detail,
            "fps": self.fps, "output": self.output,
            # Which model an engine build is for, so the window can show it beside the model.
            "model": self.need.model.id if self.need else "",
            "size": [self.need.width, self.need.height] if self.need else [],
            "dynamic": bool(self.need and self.need.dynamic),
            "started": self.started,
            "finished": self.finished,
        }


@dataclass
class Context:
    """What the queue needs from the rest of the app, read fresh for every job."""

    settings: dict
    ffmpeg: Path
    ffprobe: Path
    find_model: Callable
    engine_path: Callable
    engine_cache: Path
    jobs_dir: Path
    models_folder: Path
    measure: Callable | None = None
    plugins: set[str] | None = None
    #: MKVToolNix's mkvpropedit, for editing an output's names in place; None when it is not installed.
    mkvpropedit: Path | None = None
    #: ``dynamic_engine(model, w, h, precision) -> Path | None``: a dynamic engine taking that size, ignoring
    #: one built for exactly it (an engine asked for as dynamic is built even when such a one exists).
    dynamic_engine: Callable | None = None


def _clock() -> str:
    return time.strftime("%H:%M:%S")


def _duration(seconds: float) -> str:
    seconds = int(seconds)
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h} h {m} min" if h else f"{m} min {s} s" if m else f"{s} s"


def remove_file(path: Path, tries: int = 20) -> bool:
    """Delete ``path``, waiting briefly while another program still has it open (Windows locks open files,
    and FFmpeg can take a moment to exit after its worker is ended). Returns False if it could not."""
    for _ in range(tries):
        try:
            path.unlink(missing_ok=True)
            return True
        except PermissionError:
            time.sleep(0.25)
        except OSError:
            return False
    return False


def move_file(old: Path, new: Path) -> None:
    """Move an output to its new name or folder: creating the folder, and copying across disks. Errors are
    said in plain words."""
    try:
        new.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.replace(old, new)
        except OSError as exc:
            if exc.errno != errno.EXDEV:
                raise
            # Another disk: copied beside the new name as .moving, renamed into place once complete, and
            # only then is the old one removed, so a full disk or unplugged drive never leaves half a file.
            moving = new.with_name(new.name + ".moving")
            try:
                shutil.copy2(old, moving)
                os.replace(moving, new)
            except OSError:
                moving.unlink(missing_ok=True)
                raise
            old.unlink()
    except OSError as exc:
        raise RuntimeError(f"{old.name} could not be moved to {new.parent}: {exc.strerror or exc}. Is the "
                           "file open in another program, or the folder read-only?") from None


def _same_file(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def free_name(path: Path) -> Path:
    """``name (2).mkv``, ``name (3).mkv``: the first name not taken."""
    for n in itertools.count(2):
        candidate = path.with_name(f"{path.stem} ({n}){path.suffix}")
        if not candidate.exists():
            return candidate
    raise AssertionError("unreachable")


class Queue:
    def __init__(self, context: Callable[[], Context], emit: Callable[[dict], None]):
        self._context = context
        self._emit = emit
        self._jobs: list[Job] = []
        self._log: deque[dict] = deque(maxlen=LOG_LIMIT)
        self._lock = threading.RLock()
        self._wake = threading.Condition(self._lock)
        self._proc: subprocess.Popen | None = None
        self._canceled: set[str] = set()
        self._ids = itertools.count(1)
        self._stopping = False
        #: Paused: the running job finishes, the next one waits until resumed.
        self.paused = False
        #: Called just before a job that uses the GPU starts: the preview gives its GPU memory back.
        self.before_gpu: Callable[[], None] = lambda: None
        #: Called when a file job has written its output, so the project can remember where.
        self.after_output: Callable[[Job], None] = lambda job: None
        #: Called when the queue runs out of work after running at least one file job (not while paused with
        #: jobs left, nor when the app closes), with how many jobs were done, failed and canceled.
        self.on_finished: Callable[[dict], None] = lambda summary: None
        #: Called as each job starts (a countdown to sleep or shut down stops: there is work again).
        self.on_job_start: Callable[[], None] = lambda: None
        #: The jobs that ended since the queue was last idle, for ``on_finished``.
        self._ended: list[Job] = []
        #: Settings > Queue & performance > Process priority, read when each job starts.
        self._low_priority = False
        self._session = time.strftime("%Y%m%d-%H%M%S")
        self._thread = threading.Thread(target=self._run, name="amberkit-queue", daemon=True)
        self._thread.start()

    # ------------------------------------------------------------ reading

    def snapshot(self) -> list[dict]:
        with self._lock:
            return [j.to_dict() for j in self._jobs]

    def log_lines(self) -> list[dict]:
        with self._lock:
            return list(self._log)

    def details(self, job_id: str) -> dict:
        with self._lock:
            job = self._get(job_id)
            plan = job.plan
            script_path = str(job.folder / "job.vpy") if job.folder else "job.vpy"
            script, commands = (plan.script, plan.commands_text(script_path)) if plan else ("", "")
            if job.bench:
                # The encoder benchmark: the script that makes the test frames, and the encode that is timed.
                from .encode_bench import ffmpeg_command

                folder = job.folder or Path(".")
                quote = subprocess.list2cmdline if sys.platform == "win32" else shlex.join
                script = job.bench["script"]
                commands = (f"{quote(['vspipe', '-c', 'y4m', str(folder / 'bench.vpy'), str(folder / 'frames.y4m')])}\n"
                            + quote(ffmpeg_command(job.bench["ffmpeg"], folder / "frames.y4m", job.bench["video_args"],
                                                   folder / "encoded.mkv")))
            return {
                "id": job.id, "name": job.name, "route": job.route, "state": job.state,
                "script": script,
                "commands": commands,
                "output": str(plan.output) if plan else "",
                "log": list(job.log), "performance": job.performance,
            }

    # ------------------------------------------------------------ changing

    def jobs(self) -> list[Job]:
        """The jobs, as they are now (a copy of the list)."""
        with self._lock:
            return list(self._jobs)

    def active_files(self) -> tuple[set[Path], set[Path]]:
        """Sources and planned outputs of video jobs still waiting or running."""
        with self._lock:
            jobs = [j for j in self._jobs if j.kind == "video" and j.state in ACTIVE]
            return ({j.path.resolve() for j in jobs if j.path}, {j.target.resolve() for j in jobs if j.target})

    def uses_filter(self, filter_id: str) -> int:
        """How many waiting video jobs have a layer copied from this VS filter."""
        with self._lock:
            return sum(1 for j in self._jobs if j.kind == "video" and j.state == "queued" and j.recipe
                       and any(l.get("filter") == filter_id for l in j.recipe.get("video", {}).get("layers", [])))

    def update_filter(self, layer: dict) -> int:
        """Give waiting jobs a filter's new script and settings, keeping each job's values where the setting
        still exists. Jobs already running are not touched. Returns how many changed."""
        changed = 0
        with self._lock:
            for job in self._jobs:
                if job.kind != "video" or job.state != "queued" or not job.recipe:
                    continue
                layers = job.recipe.get("video", {}).get("layers", [])
                for i, old in enumerate(layers):
                    if old.get("filter") != layer["filter"]:
                        continue
                    values = {s["id"]: s["value"] for s in old.get("settings", [])}
                    layers[i] = {**layer, "id": old.get("id"), "enabled": old.get("enabled", True),
                                 "settings": [{**s, "value": values.get(s["id"], s["value"])}
                                              for s in layer["settings"]]}
                    changed += 1
        if changed:
            self.changed()
        return changed

    def log(self, text: str, level: str = "info") -> None:
        line = {"time": _clock(), "level": level, "text": text}
        with self._lock:
            self._log.append(line)
        self._emit({"type": "log", "line": line})

    def add_engine(self, need: EngineNeed) -> str:
        """Queue an engine build unless the same one is already waiting. Returns its job id."""
        with self._lock:
            for j in self._jobs:
                n = j.need
                if (j.kind == "engine" and j.state in ACTIVE and n and n.model.path == need.model.path
                        and (n.width, n.height, n.precision, n.dynamic)
                        == (need.width, need.height, need.precision, need.dynamic)):
                    return j.id
            what = "dynamic" if need.dynamic else f"{need.width}×{need.height}"
            job = Job(id=f"j{next(self._ids)}", kind="engine", need=need,
                      name=f"Engine: {need.model.name} · {what}", route="Engine build")
            self._jobs.append(job)
        self.log(f"Queued a dynamic engine build for {need.model.name}." if need.dynamic
                 else f"Queued an engine build for {need.model.name} at {need.width}×{need.height}.")
        return job.id

    def add_benchmark(self, need: EngineNeed, depends: list[str]) -> str:
        """Queue timing a model at a size (after its engine is built, if it must be), unless the same one is
        waiting."""
        with self._lock:
            for j in self._jobs:
                n = j.need
                if (j.kind == "benchmark" and j.state in ACTIVE and n and n.model.path == need.model.path
                        and (n.width, n.height, n.precision) == (need.width, need.height, need.precision)):
                    return j.id
            job = Job(id=f"j{next(self._ids)}", kind="benchmark", need=need, depends=list(depends),
                      name=f"Benchmark: {need.model.name} · {need.width}×{need.height}", route="Benchmark")
            self._jobs.append(job)
            self._wake.notify_all()
        self.log(f"Queued a benchmark of {need.model.name} at {need.width}×{need.height}.")
        return job.id

    def add_encode_benchmark(self, bench: dict, name: str) -> str:
        """Queue timing the encoder at a picture size, unless the same one is waiting. ``bench`` holds the
        worker's job (core/encode_bench.py): "key", "script", "ffmpeg", "video_args", "format", "results"."""
        with self._lock:
            for j in self._jobs:
                if j.kind == "encode_benchmark" and j.state in ACTIVE and j.bench and j.bench["key"] == bench["key"]:
                    return j.id
            job = Job(id=f"j{next(self._ids)}", kind="encode_benchmark", bench=dict(bench), name=name,
                      route="Benchmark")
            self._jobs.append(job)
            self._wake.notify_all()
        self.log(f"Queued an encoding benchmark ({name.removeprefix('Encoder benchmark: ')}).")
        return job.id

    def add_download(self, entry: dict) -> str:
        """Queue downloading a catalog model (then converting it, if it is weights), unless it is waiting."""
        with self._lock:
            for j in self._jobs:
                if j.kind == "download" and j.state in ACTIVE and j.download and j.download["id"] == entry["id"]:
                    return j.id
            job = Job(id=f"j{next(self._ids)}", kind="download", download=dict(entry),
                      name=f"Download: {entry['name']}", route="Catalog → model")
            self._jobs.append(job)
            self._wake.notify_all()
        self.log(f"Queued downloading {entry['name']} ({entry['licence']}) from {entry['url']}.")
        return job.id

    def add_convert(self, weights: Path) -> str:
        """Queue converting model weights to ONNX, unless the same file is already waiting."""
        with self._lock:
            for j in self._jobs:
                if j.kind == "convert" and j.state in ACTIVE and j.weights == weights:
                    return j.id
            job = Job(id=f"j{next(self._ids)}", kind="convert", weights=weights, name=f"Convert: {weights.name}",
                      route="Weights → ONNX")
            self._jobs.append(job)
            self._wake.notify_all()
        self.log(f"Queued converting {weights.name} to ONNX.")
        return job.id

    def add_video(self, source_id: str, path: Path, info: MediaInfo, recipe: dict, route: str,
                  depends: list[str], existing: str, out_name: str = "", out_title: str | None = None,
                  target: Path | None = None, drop: list[str] | None = None,
                  trim: list[int] | None = None, tracks: list[dict] | None = None,
                  reuse: dict | None = None) -> str:
        with self._lock:
            # A file given its own output name is listed by that name, so it is easy to tell apart.
            shown = target.name if out_name and target is not None else path.name
            job = Job(id=f"j{next(self._ids)}", kind="video", name=shown, source=source_id, path=path, info=info,
                      recipe=json.loads(json.dumps(recipe)), depends=depends, existing=existing, route=route,
                      out_name=out_name, out_title=out_title, target=target, drop=list(drop or []),
                      trim=list(trim) if trim else None, tracks=json.loads(json.dumps(tracks)) if tracks else None,
                      reuse=dict(reuse) if reuse else None)
            self._jobs.append(job)
            self._wake.notify_all()
        return job.id

    def changed(self) -> None:
        with self._lock:
            self._wake.notify_all()
            # Publish in lock order, so an earlier snapshot cannot undo a move
            # on screen when a worker and a window update the queue together.
            self._emit({"type": "queue", "queue": self.snapshot(), "paused": self.paused})

    def pause(self, paused: bool) -> None:
        """Pause or resume the queue. Pausing lets the running job finish and starts nothing after it."""
        with self._lock:
            self.paused = paused
        self.log("Queue paused: the running job finishes, the rest wait." if paused else "Queue resumed.")
        self.changed()

    def job(self, job_id: str) -> Job:
        with self._lock:
            return self._get(job_id)

    def move(self, job_id: str, anchor_id: str, after: bool = False) -> None:
        """Move one waiting job before or after another. Only waiting slots change."""
        with self._lock:
            job, anchor = self._get(job_id), self._get(anchor_id)
            if job.state != "queued" or anchor.state != "queued":
                raise ValueError("The queue changed. Choose two jobs that are still waiting.")
            if job is anchor:
                return

            # Resolve IDs under the same lock the worker uses to start a job.
            # A canceled row can sit between two waiting ones and stays put.
            slots = [i for i, j in enumerate(self._jobs) if j.state == "queued"]
            waiting = [self._jobs[i] for i in slots]
            old = waiting.index(job)
            waiting.pop(old)
            new = waiting.index(anchor) + int(after)
            if old == new:
                return
            if any(j.id in job.depends for j in waiting[new:]):
                raise ValueError("Move this job after the engine builds it needs.")
            if any(job.id in j.depends for j in waiting[:new]):
                raise ValueError("Keep this engine build ahead of the jobs that need it.")
            waiting.insert(new, job)
            for slot, item in zip(slots, waiting):
                self._jobs[slot] = item
            self.changed()

    def cancel(self, job_id: str) -> None:
        with self._lock:
            job = self._get(job_id)
            if job.state == "queued":
                job.state, job.detail = "cancelled", "Canceled"
                self._discard_if_idle()
            elif job.state == "running":
                self._canceled.add(job.id)
                if self._proc:
                    tools.kill_tree(self._proc)
        self.changed()

    def remove(self, job_id: str) -> None:
        with self._lock:
            job = self._get(job_id)
            if job.state == "running":
                raise ValueError("Cancel the job before removing it.")
            self._jobs.remove(job)
            if job.state == "queued":
                self._discard_if_idle()
        self.changed()

    def _discard_if_idle(self) -> None:
        """Emptying the queue by hand ends the run without triggering a power action."""
        if not any(j.state in ACTIVE for j in self._jobs):
            self._ended.clear()

    def clear_finished(self) -> None:
        with self._lock:
            self._jobs = [j for j in self._jobs if j.state in ACTIVE]
        self.changed()

    @staticmethod
    def _uses_gpu(job: Job) -> bool:
        """Engine builds and VapourSynth jobs may need all of the GPU's memory; a remux or a plain FFmpeg
        encode does not."""
        return job.kind in ("engine", "benchmark") or (job.kind == "video" and job.route == pipeline.ROUTE_VS)

    def running_gpu(self) -> bool:
        """Whether a job that may need all of the GPU's memory is running (see ``_uses_gpu``)."""
        with self._lock:
            return any(self._uses_gpu(j) and j.state == "running" for j in self._jobs)

    def running_video(self) -> bool:
        """Whether a file job is running now (background indexing waits meanwhile)."""
        with self._lock:
            return any(j.kind == "video" and j.state == "running" for j in self._jobs)

    def stop(self) -> None:
        """Stop for good (the app is closing): end the running job and delete its unfinished output."""
        with self._lock:
            self._stopping = True
            running = [j for j in self._jobs if j.state == "running"]
            self._canceled.update(j.id for j in running)
            proc = self._proc
            self._wake.notify_all()
        if proc and proc.poll() is None:
            tools.kill_tree(proc)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        for job in running:
            if job.plan:
                remove_file(job.plan.partial, tries=8)

    def _get(self, job_id: str) -> Job:
        for j in self._jobs:
            if j.id == job_id:
                return j
        raise KeyError(job_id)

    # ------------------------------------------------------------ running

    def _next(self) -> Job | None:
        if self.paused:
            return None
        by_id = {j.id: j for j in self._jobs}
        found, failed = None, False
        for job in self._jobs:
            if job.state != "queued":
                continue
            deps = [by_id.get(d) for d in job.depends]
            if any(d and d.state in ("failed", "cancelled") for d in deps):
                job.state, job.detail, job.finished = "failed", "Its engine could not be built", time.time()
                self.log(f"{job.name}: not started, because the engine it needs could not be built.", "danger")
                self._ended.append(job)
                failed = True
                continue
            if all(d is None or d.state == "done" for d in deps):
                found = job
                break
        if failed:
            self._emit({"type": "queue", "queue": self.snapshot()})
        return found

    def _run(self) -> None:
        while True:
            with self._lock:
                job = self._next()
                while job is None and not self._stopping:
                    self._wake.wait()
                    job = self._next()
                if self._stopping:
                    return
                job.state, job.detail, job.started = "running", "Starting", time.time()
            self.changed()
            try:
                self.on_job_start()
                self._run_job(job)
            except Exception as exc:  # a planning or file error: say what happened, keep the queue going
                with self._lock:
                    job.state, job.detail = "failed", str(exc)
                self.log(f"{job.name}: {exc}", "danger")
            finally:
                with self._lock:
                    self._proc = None
                    job.finished = time.time()
                    self._ended.append(job)
                self.changed()
                self._maybe_finished()

    def _maybe_finished(self) -> None:
        """Only a completed run with file jobs can trigger a power action."""
        with self._lock:
            if self._stopping or any(j.state in ACTIVE for j in self._jobs):
                return
            ended, self._ended = self._ended, []
        last_file = next((job for job in reversed(ended) if job.kind == "video"), None)
        if not last_file or last_file.state not in ("done", "failed") or ended[-1].state == "cancelled":
            return
        summary = {state: sum(1 for j in ended if j.state == state) for state in ("done", "failed", "cancelled")}
        try:
            self.on_finished(summary)
        except Exception as exc:  # noqa: BLE001 - a notification must never stop the queue
            self.log(f"Could not act on the queue finishing: {exc}", "warn")

    def _run_job(self, job: Job) -> None:
        ctx = self._context()
        self._low_priority = ctx.settings.get("queue.priority") == "low"
        job.folder = ctx.jobs_dir / f"{self._session}-{job.id}"
        job.folder.mkdir(parents=True, exist_ok=True)
        if self._uses_gpu(job):
            try:
                self.before_gpu()
            except Exception:  # noqa: BLE001 - freeing memory is a courtesy; the job goes ahead either way
                pass
        if job.kind == "engine":
            self._run_engine(job, ctx)
        elif job.kind == "convert":
            self._run_convert(job, ctx)
        elif job.kind == "download":
            self._run_download(job, ctx)
        elif job.kind == "benchmark":
            self._run_benchmark(job, ctx)
        elif job.kind == "encode_benchmark":
            self._run_encode_benchmark(job)
        else:
            self._run_video(job, ctx)

    def _run_engine(self, job: Job, ctx: Context) -> None:
        need = job.need
        assert need is not None
        from .engines import DYNAMIC_MIN

        # A picture smaller than a dynamic engine's smallest size gets an engine of its own size.
        dynamic = (need.dynamic or ctx.settings.get("models.engine_shape") == "dynamic") \
            and min(need.width, need.height) >= DYNAMIC_MIN
        look = ctx.dynamic_engine if need.dynamic and ctx.dynamic_engine else ctx.engine_path
        if look(need.model, need.width, need.height, need.precision):
            job.state, job.progress, job.detail = "done", 100, "Already built"
            return
        m = need.model
        spec = {"kind": "engine", "width": need.width, "height": need.height, "precision": need.precision,
                "cache": str(ctx.engine_cache), "dynamic": dynamic,
                "model": {"id": m.id, "name": m.name, "path": str(m.path), "scale": m.scale,
                          "graph_precision": m.graph_precision, "fp32_islands": m.fp32_islands,
                          "multiple_of": m.multiple_of}}
        job.detail = "Building. This takes a few minutes"
        self.changed()
        if self._spawn(job, spec):
            job.state, job.progress, job.detail = "done", 100, f"Built in {_duration(time.time() - job.started)}"
            self.log(f"Engine ready for {m.name} at {need.width}×{need.height}.", "ok")

    def _run_benchmark(self, job: Job, ctx: Context) -> None:
        need = job.need
        assert need is not None
        engine = ctx.engine_path(need.model, need.width, need.height, need.precision)
        if engine is None:
            raise RuntimeError("Its engine is not built. Build it first (or benchmark again: the build comes first).")
        job.detail = "Measuring"
        self.changed()
        if self._spawn(job, {"kind": "benchmark", "engine": str(engine), "width": need.width, "height": need.height}):
            job.state, job.progress = "done", 100
            job.detail = job.detail if "fps" in job.detail else "Measured"

    def _run_encode_benchmark(self, job: Job) -> None:
        assert job.bench and job.folder
        job.detail = "Preparing frames"
        self.changed()
        try:
            if self._spawn(job, {**job.bench, "kind": "encode_benchmark", "folder": str(job.folder)}):
                job.state, job.progress = "done", 100
                job.detail = job.detail if "fps" in job.detail else "Measured"
        finally:
            # A canceled worker cannot tidy up: its test frames can be gigabytes.
            for name in ("frames.y4m", "encoded.mkv"):
                remove_file(job.folder / name, tries=8)

    def _run_convert(self, job: Job, ctx: Context) -> None:
        assert job.weights
        spec = {"kind": "convert", "weights": str(job.weights), "models": str(ctx.models_folder)}
        job.detail = "Converting"
        self.changed()
        if self._spawn(job, spec):
            job.state, job.progress, job.detail = "done", 100, "Converted. Ready to use"
        else:
            # An ended worker cannot tidy up after itself: remove its unfinished package.
            from .convert import slug

            shutil.rmtree(ctx.models_folder / f".{slug(job.weights.stem)}.partial", ignore_errors=True)

    def _run_download(self, job: Job, ctx: Context) -> None:
        """Download a catalog model, check it, and make it a model: converted if it is weights."""
        from . import catalog, convert, models

        entry = job.download or {}
        folder = paths.cache_dir() / "downloads"
        job.detail = "Downloading"
        self.changed()
        last = [0.0]

        def progress(done: int, total: int) -> None:
            job.progress = 90 * done / max(1, total) if entry.get("kind") == "weights" else 100 * done / max(1, total)
            job.detail = f"Downloading {done / 1e6:.0f} of {total / 1e6:.0f} MB"
            if time.time() - last[0] > 0.5:
                last[0] = time.time()
                self.changed()

        got = catalog.download(entry, folder, progress, lambda: job.id in self._canceled)
        if got is None:
            self._was_canceled(job)
            return
        self.log(f"{job.name}: downloaded and checked ({entry['size'] / 1e6:.0f} MB, SHA-256 matches).")
        extra = catalog.manifest_extra(entry)
        try:
            if entry["kind"] == "onnx":
                models.add_package(ctx.models_folder, got, entry["id"], extra, scale=entry.get("scale") or 0)
            else:
                if not convert.available():
                    raise RuntimeError("Converting weights needs PyTorch, which is not installed. Run the setup "
                                       "script again (it installs the convert extra).")
                job.detail = "Converting"
                self.changed()
                spec = {"kind": "convert", "weights": str(got), "models": str(ctx.models_folder), "extra": extra,
                        "model_id": entry["id"]}
                if not self._spawn(job, spec):
                    shutil.rmtree(ctx.models_folder / f".{entry['id']}.partial", ignore_errors=True)
                    return
        finally:
            got.unlink(missing_ok=True)  # the model has it now (or it was refused)
        job.state, job.progress, job.detail = "done", 100, "Added. Ready to use"
        self.log(f"{job.name}: added to your models. Its engine is built the first time a job needs it.", "ok")

    def _run_video(self, job: Job, ctx: Context) -> None:
        assert job.path and job.recipe is not None
        if not job.path.is_file():
            raise FileNotFoundError(f"The source file is gone: {job.path}")
        info = job.info or probe(job.path, ctx.ffprobe)
        plan = pipeline.plan_job(job.path, info, job.recipe, ctx.settings, ffmpeg=ctx.ffmpeg,
                                 find_model=ctx.find_model, engine_path=ctx.engine_path, name=job.out_name,
                                 title=job.out_title, drop=job.drop, arrangement=job.tracks, measure=ctx.measure,
                                 trim=job.trim, job_dir=job.folder,
                                 plugins=ctx.plugins, index_dir=str(paths.index_dir()),
                                 keyframe=lambda path, stream, at: keyframe_before(path, ctx.ffprobe, stream, at))
        job.plan, job.route = plan, plan.route
        if plan.errors:
            raise RuntimeError(plan.errors[0].message)
        # Where it writes was checked when it was queued (existing files, other sources, other jobs). If the
        # output folder or naming pattern changed while it waited, that check no longer holds.
        if job.target is not None and plan.output.resolve() != job.target.resolve():
            raise RuntimeError(f"Its output would now be {plan.output}, not {job.target.name} as when it was "
                               "queued: the output settings changed. Start it again to check the new place.")
        if plan.route == pipeline.ROUTE_IN_PLACE:
            self._edit_in_place(job, ctx, plan)
            return
        # An output made before may already have the picture (rule 4): keep what can be kept.
        if job.reuse and self._keep_from(job, ctx, info, plan):
            return
        if plan.engines:
            raise RuntimeError("The engine for this job is missing. Start the job again to build it.")
        plan.output.parent.mkdir(parents=True, exist_ok=True)
        plan.partial.unlink(missing_ok=True)
        spec: dict[str, Any] = {"kind": "vapoursynth" if plan.script else "ffmpeg", "ffmpeg": plan.ffmpeg,
                                "frames": plan.frames}
        if plan.script:
            script = job.folder / "job.vpy"
            script.write_text(plan.script, encoding="utf-8")
            spec["script"] = str(script)
        self.log(f"{job.name}: started ({plan.route}).")
        job.detail = "Running"
        self.changed()
        if not self._spawn(job, spec):
            remove_file(plan.partial)
            return

        job.detail = "Checking the output"
        self.changed()
        problem = self._verify(plan.partial, info, ctx.ffprobe, plan.size, plan.keeps, plan.duration)
        if job.id in self._canceled:  # canceled while checking
            self._was_canceled(job)
            return
        if problem:
            raise RuntimeError(f"The output did not pass its check: {problem}. It was kept as {plan.partial.name}.")
        final = plan.output
        if final.exists() and job.existing == "rename":
            final = free_name(final)
        os.replace(plan.partial, final)
        encoded = plan.frames or job.frames if plan.route in (pipeline.ROUTE_VS, pipeline.ROUTE_FFMPEG) else 0
        self._finished(job, ctx, final, f"finished. Output checked and saved as {final.name}.", frames=encoded)

    def _edit_in_place(self, job: Job, ctx: Context, plan: Plan) -> None:
        """Give the file itself new names, languages and flags (the one change to a source, asked for in
        Output, rule 9), then check it has them."""
        assert job.path
        if ctx.mkvpropedit is None:
            raise RuntimeError("Editing files in place needs MKVToolNix, which was not found. Install it, or set "
                               "its folder in Settings > Tools & runtime.")
        before = probe(job.path, ctx.ffprobe)
        was = job.path.stat()
        args = outputs.propedit_args(job.path, plan.expected, before)
        if len(args) == 1:
            self._finished(job, ctx, job.path, "nothing to change: its names and flags are already the ones asked for.",
                           remember=False)
            return
        job.detail = "Editing in place"
        self.changed()
        self.log(f"{job.name}: editing in place: mkvpropedit {' '.join(args[1:])}")
        done = tools.run([ctx.mkvpropedit, *args], timeout=300)
        if done.returncode not in (0, 1):  # 1: done, with warnings
            lines = (done.stdout + done.stderr).strip().splitlines()
            raise RuntimeError(f"mkvpropedit could not edit {job.path.name}: {lines[-1] if lines else 'no reason given'}")
        if not outputs.same_meta(outputs.actual(probe(job.path, ctx.ffprobe)), plan.expected):
            raise RuntimeError(f"{job.path.name} was edited, but its names are still not the ones asked for.")
        if ctx.settings.get("defaults.keep_modified_time"):
            try:
                os.utime(job.path, (was.st_atime, was.st_mtime))  # the file keeps its own time
            except OSError:
                pass
        self._finished(job, ctx, job.path, "edited in place: names and flags changed.", remember=False)

    def _finished(self, job: Job, ctx: Context, final: Path, said: str, remember: bool = True,
                  frames: int = 0) -> None:
        if ctx.settings.get("defaults.keep_modified_time") and job.path:
            try:
                source_time = job.path.stat().st_mtime
                os.utime(final, (final.stat().st_atime, source_time))
            except OSError:
                pass  # a convenience: the output is fine without it
        elapsed = max(0.0, time.time() - job.started) if job.started else 0.0
        avg = frames / elapsed if frames > 0 and elapsed > 0 else 0.0
        job.output = str(final)
        if job.performance and avg > 0:
            job.performance = {**job.performance, "overall": round(avg, 2)}
        job.state, job.progress = "done", 100
        if avg > 0:
            job.fps = round(avg, 2)
            job.detail = f"Finished in {_duration(elapsed)} at {avg:.1f} fps"
        else:
            job.detail = f"Finished in {_duration(elapsed)}"
        self.log(f"{job.name}: {said}", "ok")
        if not remember:
            return
        try:
            self.after_output(job)
        except Exception:  # noqa: BLE001 - remembering the output is a convenience
            pass

    def _keep_from(self, job: Job, ctx: Context, info: MediaInfo, plan: Plan) -> bool:
        """Finish the job from an output made before, if its fingerprint allows (see core/outputs.py). True
        when done that way; False to run the whole job (the earlier output changed, or is gone)."""
        old = Path(str(job.reuse.get("from") or "")) if job.reuse else None
        if old is None or not old.is_file():
            return False
        try:
            existing = probe(old, ctx.ffprobe)
        except ProbeError:
            return False
        route, why, final = outputs.decide(plan.fingerprint, plan.expected, existing, old, plan.output,
                                           remux=plan.route == pipeline.ROUTE_REMUX,
                                           can_edit=ctx.mkvpropedit is not None and old.suffix.lower() == ".mkv")
        same = outputs.same_place(old, final)
        if route == outputs.FULL:
            if outputs.same_place(old, plan.output) and job.existing == "skip":
                raise RuntimeError(f"{old.name} changed since Start was pressed and can no longer be kept, and "
                                   "outputs that exist are being skipped. Start the file again to choose.")
            self.log(f"{job.name}: the earlier output cannot be kept ({why}); making it again.")
            return False
        if route == outputs.DONE:
            job.route = "Up to date"
            self._finished(job, ctx, old, f"nothing to do: {why}.")
            return True
        if route == outputs.RENAME:
            job.route = "Rename"
            move_file(old, final)
            self._finished(job, ctx, final, f"renamed {old.name} to {final.name}; nothing else changed.")
            return True
        if route == outputs.NAMES:
            job.route = "Names updated in place"
            job.detail = "Updating names"
            self.changed()
            args = outputs.propedit_args(old, plan.expected, existing)
            if len(args) == 1:
                raise RuntimeError(f"{old.name} could not be matched track for track with what is asked for. Use "
                                   "Run again to make it afresh.")
            self.log(f"{job.name}: updating names in place: mkvpropedit {' '.join(args[1:])}")
            done = tools.run([ctx.mkvpropedit, *args], timeout=300)
            if done.returncode not in (0, 1):  # 1: done, with warnings
                lines = (done.stdout + done.stderr).strip().splitlines()
                raise RuntimeError(f"mkvpropedit could not edit {old.name}: {lines[-1] if lines else 'no reason given'}")
            after = probe(old, ctx.ffprobe)
            if outputs.classify(plan.fingerprint, plan.expected, after, True)[0] != outputs.DONE:
                raise RuntimeError(f"{old.name} was edited, but its names are still not the ones asked for.")
            if not same:
                move_file(old, final)
            self._finished(job, ctx, final, f"names updated in place in {final.name}; the picture was kept.")
            return True
        # Reuse: a remux takes the video from the earlier output and the tracks from the source. When the job
        # is a remux anyway (Encode off), it remuxes the source itself, which is as quick, and a copied video's
        # trim (from the keyframe before it) stays as the first run made it.
        if plan.route == pipeline.ROUTE_REMUX:
            kept = plan
        else:
            kept = pipeline.plan_job(job.path, info, job.recipe, ctx.settings, ffmpeg=ctx.ffmpeg,
                                     find_model=ctx.find_model, engine_path=ctx.engine_path, name=job.out_name,
                                     title=job.out_title, drop=job.drop, arrangement=job.tracks, trim=job.trim,
                                     measure=ctx.measure, plugins=ctx.plugins, reuse_from=old, job_dir=job.folder)
        job.plan, job.route = kept, kept.route
        kept.partial.unlink(missing_ok=True)
        self.log(f"{job.name}: started ({kept.route}" +
                 (")." if kept is plan else f": the picture comes from {old.name})."))
        job.detail = "Running"
        self.changed()
        if not self._spawn(job, {"kind": "ffmpeg", "ffmpeg": kept.ffmpeg, "frames": kept.frames}):
            remove_file(kept.partial)
            return True
        job.detail = "Checking the output"
        self.changed()
        problem = self._verify(kept.partial, info, ctx.ffprobe, None, kept.keeps, kept.duration)
        if job.id in self._canceled:
            self._was_canceled(job)
            return True
        if problem:
            raise RuntimeError(f"The output did not pass its check: {problem}. It was kept as {kept.partial.name}.")
        # The old name may be the new one in another case (Windows): then it is this file, not one to remove.
        alias = _same_file(old, final)
        move_file(kept.partial, final)
        if not same and not alias:
            remove_file(old)
        said = (f"finished. The source was remuxed again and replaces {old.name}; saved as {final.name}."
                if kept is plan else f"finished. The picture was kept from the earlier output; saved as {final.name}.")
        self._finished(job, ctx, final, said)
        return True

    def _verify(self, path: Path, source: MediaInfo, ffprobe: Path, size: tuple[int, int] | None = None,
                keeps: dict[str, int] | None = None, duration: float | None = None) -> str:
        """Why the output is not good enough to keep, or "" when it is. ``duration`` is the planned length
        when a filter changes it (the user was warned); otherwise the source's length is expected."""
        if not path.is_file() or path.stat().st_size == 0:
            return "no file was written"
        try:
            out = probe(path, ffprobe)
        except ProbeError as exc:
            return str(exc)
        # Both lengths are the video stream's own, so audio running longer cannot hide a short picture.
        if duration is not None:
            if abs(out.duration - duration) > max(1.0, duration * 0.01):
                return f"its video is {out.duration_text} long, not the planned {duration:.1f} seconds"
        elif source.duration and abs(out.duration - source.duration) > max(1.0, source.duration * 0.01):
            return f"its video is {out.duration_text} long, the source's is {source.duration_text}"
        if size and (out.width, out.height) != size:
            return f"its picture is {out.width}×{out.height}, not the planned {size[0]}×{size[1]}"
        # What the plan meant to keep: the source's tracks less any unchecked in Tracks.
        keeps = keeps or pipeline._keeps(source, frozenset())
        for kind in ("Audio", "Subtitles"):
            got = sum(t.kind == kind for t in out.tracks)
            if got != keeps[kind]:
                return f"it has {got} {kind.lower()} track{'s' if got != 1 else ''}, {keeps[kind]} were to be kept"
        if out.covers != keeps["covers"]:
            return f"it has {out.covers} cover pictures, {keeps['covers']} were to be kept"
        if out.attachments != keeps["attachments"]:
            return f"it has {out.attachments} attachments, {keeps['attachments']} were to be kept"
        if keeps["chapters"] >= 0 and bool(out.chapters) != bool(keeps["chapters"]):
            return "its chapters are missing" if keeps["chapters"] else "it has chapters that were to be left out"
        if any(t.kind == "Audio" for t in out.tracks):
            try:
                lead = audio_lead(path, ffprobe)
            except (ProbeError, subprocess.TimeoutExpired) as exc:
                return f"its audio could not be checked ({exc})"
            if lead > AUDIO_LEAD_LIMIT:
                return (f"its audio is stored up to {lead:.0f} seconds ahead of the video, so the sound would cut out "
                        "after seeking")
        return ""

    def _spawn(self, job: Job, spec: dict) -> bool:
        """Run a worker for ``job``. Returns True on success; on failure sets the job's state."""
        assert job.folder
        if self._low_priority and job.kind not in ("benchmark", "encode_benchmark"):
            # Benchmarks measure speed, so they run at normal priority whatever the setting says.
            spec = {**spec, "priority": "low"}
        if job.plan and job.plan.cover_command:
            spec["cover_command"] = job.plan.cover_command
        spec_path = job.folder / "job.json"
        spec_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")
        errors: deque[str] = deque(maxlen=30)
        with self._lock:
            if job.id in self._canceled:
                return self._was_canceled(job)
            # stdin stays open for the worker's life: if this app dies, the worker sees it close and stops.
            self._proc = subprocess.Popen(
                [sys.executable, "-m", "amberkit.core.worker", str(spec_path), "--watch-parent"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=tools.python_env(),
                **tools.popen_group(),
            )
            proc = self._proc
        log_file = (job.folder / "worker.log").open("w", encoding="utf-8")
        try:
            return self._watch(job, proc, log_file, errors)
        except Exception:
            # A message the queue could not read: end the worker rather than leave it running unwatched.
            tools.kill_tree(proc)
            raise
        finally:
            log_file.close()
            if job.plan:
                for path in job.plan.cover_files:
                    if not remove_file(path):
                        self.log(f"Could not remove temporary cover art at {path}.", "warn")

    def _progress(self, job: Job, msg: dict) -> None:
        total, frame = msg.get("total") or 0, msg["frame"]
        job.frames = max(job.frames, frame, total)
        job.progress = min(99.9, 100 * frame / total) if total else 0
        job.fps = msg.get("fps", 0.0)
        left = max(0, total - frame) / job.fps if job.fps else 0
        job.detail = f"{job.fps:.1f} fps · {_duration(left)} left" if left else f"{job.fps:.1f} fps"
        if stats := msg.get("performance"):
            # Keep the last minute for opening the report mid-job and after the worker exits.
            at = stats["seconds"]
            history = [(t, fps) for t, fps in (job.performance or {}).get("history", []) if t > at - 60]
            history.append((at, stats["fps"]))
            elapsed = time.time() - job.started
            overall = round(frame / elapsed, 2) if elapsed > 0 and job.started else stats["average"]
            job.performance = {**stats, "overall": overall, "history": history[-121:], "final": bool(msg.get("final"))}
            if not frame:
                job.detail = "Waiting for the first output frame"
        self._emit({"type": "progress", "job": job.id, "source": job.source, "progress": job.progress,
                    "detail": job.detail, "performance": job.performance})

    def _watch(self, job: Job, proc: subprocess.Popen, log_file: Any, errors: deque[str]) -> bool:

        def read_err() -> None:
            for raw in iter(proc.stderr.readline, b""):
                text = raw.decode("utf-8", errors="replace").rstrip()
                log_file.write(text + "\n")
                if text:
                    errors.append(text)

        reader = threading.Thread(target=read_err, daemon=True)
        reader.start()
        for raw in iter(proc.stdout.readline, b""):
            try:
                msg = json.loads(raw.decode("utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if not isinstance(msg, dict):
                continue
            if msg.get("type") == "progress":
                self._progress(job, msg)
            elif msg.get("type") == "stage":
                job.progress = min(99.9, float(msg.get("percent", 0)))
                job.detail = msg.get("text", "")
                self._emit({"type": "progress", "job": job.id, "source": job.source, "progress": job.progress,
                            "detail": job.detail})
            elif msg.get("type") == "benchmark":
                job.detail = f"{msg.get('fps', 0)} fps"
            elif msg.get("type") == "log":
                job.log.append(msg["text"])
                log_file.write(msg["text"] + "\n")
                if job.kind != "video" or msg.get("level") != "warn":
                    self.log(f"{job.name}: {msg['text']}", msg.get("level", "info"))
        code = proc.wait()
        reader.join(timeout=5)
        if proc.stdin:
            proc.stdin.close()
        if job.id in self._canceled:
            return self._was_canceled(job)
        if code != 0:
            if sys.platform != "win32" and code == -9:
                reason = ("The worker was killed by the system (usually out of memory). "
                          "Try lowering Settings > Queue & performance > Memory limit.")
            elif sys.platform == "win32" and code in worker.WIN_OOM_CODES:
                reason = ("The worker ran out of memory. "
                          "Try lowering Settings > Queue & performance > Memory limit.")
            else:
                reason = errors[-1] if errors else f"the worker stopped with code {code}"
            job.state, job.detail = "failed", reason
            job.log += list(errors)
            self.log(f"{job.name}: failed. {reason} (full log: {job.folder / 'worker.log'})", "danger")
            return False
        return True

    def _was_canceled(self, job: Job) -> bool:
        self._canceled.discard(job.id)
        job.state, job.detail = "cancelled", "Canceled"
        if job.plan and not remove_file(job.plan.partial):
            self.log(f"{job.name}: {job.plan.partial.name} could not be deleted; delete it by hand.", "warn")
        self.log(f"{job.name}: canceled.", "warn")
        return False


def cleanup_jobs_dir(folder: Path, keep_days: int = 7) -> None:
    """Remove job folders older than ``keep_days``: they hold scripts and logs for finished jobs."""
    if not folder.is_dir():
        return
    cutoff = time.time() - keep_days * 86400
    for sub in folder.iterdir():
        if sub.is_dir() and sub.stat().st_mtime < cutoff:
            shutil.rmtree(sub, ignore_errors=True)
