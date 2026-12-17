"""One running Amberkit: the open project, the models, the engines and the queue.

The server is a thin layer over this (rule 1): everything the window can do
goes through a ``Session``, so a command line can do it too.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Callable

import hashlib
import os
import shlex
import shutil
import subprocess
import sys
import threading

from . import catalog, convert, encode_bench, engines, filters, models, outputs, paths, pipeline, probe, profiles, project, recipes, titles, tools, tracks
from .models import Model
from .indexer import Indexer
from .library_groups import LibraryGroups
from .preview import FrameCache, PreviewBusy, PreviewError, PreviewWorker, script_key
from .power import ACTIONS, WhenDone
from .queue import Context, Queue, cleanup_jobs_dir
from .settings import SettingsStore

STATE_FILE = "state.json"
#: Frames a VS filter Test runs on, from the middle of the file.
SNIPPET_FRAMES = 9


class SessionError(ValueError):
    pass


class ScriptError(SessionError):
    """A VapourSynth script failed. Says which VS filter and which line of its code, where that is known."""

    def __init__(self, text: str, line: int, script: str):
        self.line = line
        self.layer, self.layer_line = _locate(script, line)
        where = f"{self.layer}, line {self.layer_line}: " if self.layer and self.layer_line else (
            f"{self.layer}: " if self.layer else "")
        super().__init__(f"{where}{text}")


def _locate(script: str, line: int) -> tuple[str, int]:
    """Which VS filter a line of a job script belongs to, and its line number within that filter's code
    (see pipeline.filter_lines: a "# VS filter:" comment, then the code inside "def layer_N(...)")."""
    title, start = "", 0
    for n, text in enumerate(script.splitlines()[:line], start=1):
        if text.startswith("# VS filter: "):
            title, start = text[len("# VS filter: "):].split(" (version")[0], 0
        elif title and text.startswith("def layer_"):
            start = n
        elif text.startswith("clip = layer_") and n < line:
            title, start = "", 0  # past that filter
    if title and start and line > start:
        return title, line - start
    return title, 0


def _code_hash(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def _with_source(recipe: dict) -> dict:
    """A complete recipe, keeping the note of which saved recipe it was loaded from."""
    source = recipe.get("source")
    return {**recipes.normalize(recipe), **({"source": source} if isinstance(source, dict) else {})}


def _given(names: dict, source_id: str) -> dict:
    """The output name and title set for one file, ignoring anything malformed."""
    given = names.get(source_id)
    if not isinstance(given, dict):
        return {"name": "", "title": None, "drop": [], "trim": None, "tracks": None}
    title = given.get("title")
    drop = given.get("drop")
    arranged = given.get("tracks")
    return {"name": str(given.get("name") or ""), "title": title if isinstance(title, str) else None,
            "drop": [str(d) for d in drop] if isinstance(drop, list) else [], "trim": project.trim_of(given.get("trim")),
            "tracks": [t for t in arranged if isinstance(t, dict)] if isinstance(arranged, list) else None}


class Session:
    def __init__(self, store: SettingsStore, emit: Callable[[dict], None] = lambda e: None):
        self.store = store
        self.library_groups = LibraryGroups({
            "recipes": self.recipe_list, "filters": self.filter_list,
            "profiles": self.profile_list, "models": self.list_models,
        })
        self._runtime: dict | None = None
        self._gpu: tuple[str, str] | None = None
        self._hashes: dict[tuple[str, float], str] = {}
        self._last_id = 0
        #: Why the open folder's project file must not be written (it could not be read), or "".
        self._save_blocked = ""
        self._project_write_lock = threading.Lock()
        self._warned: set[str] = set()
        #: Scripts read from a project or recipe file that the user has not trusted yet (sha-256 hashes).
        self._untrusted: set[str] = set()
        self._trusted: set[str] | None = None
        self._measured: dict[str, dict] = {}
        self._vs_info: dict | None = None
        self.project = project.Project(name="", folder=None, groups=[project.first_group(self.new_recipe())])
        self.queue = Queue(self.context, emit)
        cleanup_jobs_dir(self.jobs_dir(), int(self.settings().get("storage.log_days") or 7))
        #: Shows a desktop notification ``(title, text)``: set by the window (the server's shell hooks).
        self.notify: Callable[[str, str], None] = lambda title, text: None
        self.when_done = WhenDone(lambda e: self.queue._emit(e), self._queue_busy, self.queue.log)
        self.queue.on_finished = self._queue_finished
        self.queue.on_job_start = lambda: self.when_done.cancel("not done, because the queue has work again.")
        # Events go through the queue's sender, which the server may replace after this.
        self.indexer = Indexer(lambda e: self.queue._emit(e), self.queue.running_video)
        self.preview_worker = PreviewWorker()
        # A model's engine needs a lot of GPU memory, and the preview worker keeps its own loaded: it is
        # stopped when a job starts, and the preview shows models as plain enlargements until the job ends.
        self.queue.before_gpu = self.preview_worker.stop
        self.queue.after_output = self._note_output
        # A model is not loaded while a job has the GPU, even by a frame planned just before it started.
        self.preview_worker.gate = lambda script: not ("= model(" in script and self.queue.running_gpu())
        self._frames = FrameCache(int(self.settings().get("preview.cache_mb") or 1024) * 1024 * 1024)

    def close(self) -> None:
        """The app is closing: stop the queue (and its running job), the indexing and the preview."""
        self.when_done.cancel("Amberkit was closed.")
        self.queue.stop()
        self.indexer.stop()
        self.preview_worker.stop()

    # ------------------------------------------------------------ when the queue finishes

    def _queue_busy(self) -> bool:
        return any(j["state"] in ("queued", "running") for j in self.queue.snapshot())

    def _queue_finished(self, summary: dict) -> None:
        """The queue ran out of work: say so, notify (Settings > General), then sleep or shut down if asked."""
        done, failed, canceled = summary.get("done", 0), summary.get("failed", 0), summary.get("cancelled", 0)
        parts = [f"{done} done"] + ([f"{failed} failed"] if failed else []) + ([f"{canceled} canceled"] if canceled else [])
        said = ", ".join(parts) + "."
        self.queue.log(f"Queue finished: {said}", "danger" if failed else "ok")
        values = self.settings()
        action = str(values.get("general.when_done") or "nothing")
        if values.get("general.notify_when_done"):
            text = said + (f" {ACTIONS[action]} in a minute unless you cancel it." if action in ACTIONS else "")
            self.notify("Amberkit: the queue has finished", text)
        if action in ACTIONS:
            self.when_done.start(action)

    # ------------------------------------------------------------ settings and places

    def settings(self) -> dict[str, Any]:
        return self.store.values()

    def models_folder(self) -> Path:
        return models.models_dir(str(self.settings().get("models.models_folder") or ""))

    def engine_cache(self) -> Path:
        return engines.cache_dir(str(self.settings().get("models.engine_cache") or ""))

    def jobs_dir(self) -> Path:
        temp = str(self.settings().get("storage.temp_folder") or "")
        return Path(temp) / "Amberkit jobs" if temp else paths.data_dir() / "jobs"

    def tool(self, name: str) -> Path:
        """FFmpeg and ffprobe. "Managed" copies arrive with the installer; until then the system's are used."""
        values = self.settings()
        folder = str(values.get("runtime.ffmpeg_path") or "") if values.get("runtime.ffmpeg") == "system" else ""
        return tools.find(name, folder or None)

    def mkvpropedit(self) -> Path | None:
        """MKVToolNix's mkvpropedit, for editing an output's names in place; None when it cannot be found
        (Amberkit then remuxes instead, keeping the picture)."""
        values = self.settings()
        folder = str(values.get("runtime.mkvtoolnix_path") or "") if values.get("runtime.mkvtoolnix") == "system" else ""
        try:
            return tools.find("mkvpropedit", folder or None)
        except tools.ToolError:
            pass
        if sys.platform == "win32" and not folder:
            for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
                candidate = Path(base or "") / "MKVToolNix" / "mkvpropedit.exe"
                if base and candidate.is_file():
                    return candidate
        return None

    def context(self) -> Context:
        return Context(
            settings=self.settings(), ffmpeg=self.tool("ffmpeg"), ffprobe=self.tool("ffprobe"),
            find_model=lambda model_id: models.find(self.models_folder(), model_id),
            engine_path=self.engine_path, dynamic_engine=self.dynamic_engine, engine_cache=self.engine_cache(),
            jobs_dir=self.jobs_dir(),
            models_folder=self.models_folder(), measure=self.measure, plugins=self.plugins(),
            mkvpropedit=self.mkvpropedit(),
        )

    # ------------------------------------------------------------ running VapourSynth scripts for answers

    def _vapoursynth(self) -> dict:
        """VapourSynth's version and plugins, asked of a worker once: never loaded into the app itself."""
        if self._vs_info is None:
            try:
                self._vs_info = self._run_script("runtime", "")
            except SessionError:
                self._vs_info = {}
        return self._vs_info

    def plugins(self) -> set[str] | None:
        """The VapourSynth plugins installed (by namespace), or None if VapourSynth itself is missing."""
        info = self._vapoursynth()
        return set(info["plugins"]) if "plugins" in info else None

    def _run_script(self, kind: str, script: str, frame: int = 0) -> dict:
        """Run ``script`` in a worker (a crash in a plugin stays there) and return what it reports."""
        folder = self.jobs_dir() / "checks"
        folder.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(script.encode("utf-8")).hexdigest()[:16]
        path = folder / f"{kind}-{digest}.vpy"
        path.write_text(script, encoding="utf-8")
        spec = folder / f"{kind}-{digest}.json"
        spec.write_text(json.dumps({"kind": kind, "script": str(path), "frame": frame}), encoding="utf-8")
        try:
            result = subprocess.run([sys.executable, "-m", "amberkit.core.worker", str(spec)], capture_output=True,
                                    timeout=120, env=tools.python_env(), creationflags=tools.CREATE_FLAGS)
        except subprocess.TimeoutExpired:
            raise SessionError("The script took more than two minutes to start, so it was stopped.") from None
        report: dict = {}
        for raw in result.stdout.decode("utf-8", errors="replace").splitlines():
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if isinstance(msg, dict):
                report = msg
        if report.get("type") == "error":
            raise ScriptError(str(report.get("text") or "The script failed."), int(report.get("line") or 0), script)
        if report.get("type") not in ("measure", "runtime"):
            tail = result.stderr.decode("utf-8", errors="replace").strip().splitlines()
            raise SessionError(tail[-1] if tail else "The script stopped without saying why.")
        return report

    def measure(self, script: str) -> dict:
        """The size, length and frame rate a script gives (see pipeline.plan_job). Remembered per script."""
        if script not in self._measured:
            self._measured[script] = self._run_script("measure", script)
        return self._measured[script]

    def _state(self) -> dict:
        try:
            return json.loads((paths.data_dir() / STATE_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_state(self, **changes: Any) -> None:
        state = {**self._state(), **changes}
        target = paths.data_dir() / STATE_FILE
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(state, indent=2), encoding="utf-8")
        except OSError:
            pass  # only a convenience: the next start opens nothing

    # ------------------------------------------------------------ runtime

    def runtime(self, refresh: bool = False) -> dict[str, Any]:
        """Which parts of the processing runtime are present, in plain words."""
        if self._runtime is not None and not refresh:
            return self._runtime
        status: dict[str, Any] = {"ffmpeg": "", "vapoursynth": "", "tensorrt": "", "gpu": "", "problems": []}
        problems: list[str] = status["problems"]
        try:
            ffmpeg = self.tool("ffmpeg")
            first = tools.run([ffmpeg, "-version"], timeout=10).stdout.splitlines()[:1]
            status["ffmpeg"] = first[0].split(" Copyright")[0].replace("ffmpeg version ", "") if first else "found"
        except (tools.ToolError, OSError) as exc:
            problems.append(str(exc))
        if refresh:
            self._vs_info = None
        vs_info = self._vapoursynth()
        if vs_info.get("vapoursynth"):
            status["vapoursynth"] = vs_info["vapoursynth"]
            if "bs" not in vs_info.get("plugins", []):
                problems.append("The BestSource plugin for VapourSynth is missing. Run the setup script again.")
        else:
            problems.append("VapourSynth is not installed. Run the setup script again (scripts/dev-setup).")
        try:
            status["tensorrt"] = engines.trt_version()
            status["gpu"] = self._gpu_and_trt()[0]
        except Exception as exc:
            problems.append(str(exc) if isinstance(exc, (engines.EngineError, SessionError))
                            else "TensorRT is not installed, so model layers cannot run. Run the setup script again.")
        self._runtime = status
        return status

    def _gpu_and_trt(self) -> tuple[str, str]:
        if self._gpu is None:
            try:
                self._gpu = (engines.gpu_name(), engines.trt_version())
            except engines.EngineError as exc:
                raise SessionError(str(exc)) from None
            except ImportError:
                raise SessionError("Model layers need TensorRT and an NVIDIA GPU, and TensorRT is not installed. "
                                   "Run the setup script again (it installs the runtime extra).") from None
        return self._gpu

    def engine_path(self, model: Model, width: int, height: int, precision: str) -> Path | None:
        """The engine a job at this size would use: one built for exactly this size (the fastest), or else a
        dynamic engine that takes it. Settings > Engine shapes decides which kind is built when there is neither;
        a dynamic engine already built is used whatever it says."""
        gpu, trt = self._gpu_and_trt()
        key = engines.EngineKey(self.model_hash(model), width, height, precision, gpu, trt)
        return engines.find(self.engine_cache(), key, model) or engines.find_dynamic(self.engine_cache(), key, model)

    def dynamic_engine(self, model: Model, width: int, height: int, precision: str) -> Path | None:
        """A dynamic engine that takes this size, ignoring engines built for exactly it."""
        gpu, trt = self._gpu_and_trt()
        key = engines.EngineKey(self.model_hash(model), width, height, precision, gpu, trt)
        return engines.find_dynamic(self.engine_cache(), key, model)

    # ------------------------------------------------------------ models

    def model_hash(self, model: Model) -> str:
        stat = model.path.stat()
        key = (str(model.path), stat.st_mtime)
        if key not in self._hashes:
            self._hashes[key] = models.file_hash(model.path)
        return self._hashes[key]

    def list_models(self) -> dict[str, Any]:
        """Models, each with the engines already built for it on this computer."""
        found, problems = models.list_models(self.models_folder())
        built = engines.list_built(self.engine_cache())
        try:
            gpu, trt = self._gpu_and_trt()
        except Exception:  # no GPU or TensorRT: nothing is usable, but the list still shows
            gpu, trt = "", ""
        setting = self.settings().get("models.precision")
        out = []
        for m in found:
            digest = self.model_hash(m)
            want = "fp16" if m.graph_precision == "fp16" or setting != "fp32" else "fp32"
            out.append({**m.to_dict(), "engines": [
                {"width": e["width"], "height": e["height"], "precision": e["precision"], "gpu": e["gpu"],
                 "fps": e.get("benchmark_fps"), "dynamic": bool(e.get("dynamic")),
                 "built_as": e.get("built_as") or e["precision"],
                 "benchmarks": e.get("benchmarks") if isinstance(e.get("benchmarks"), dict) else {},
                 # What a job would use now: this GPU, this TensorRT, the precision Settings ask for.
                 "usable": (e.get("gpu") == gpu and e.get("tensorrt") == trt and e["precision"] == want
                            and e.get("fp32_islands", engines.islands_for(m, want)) == engines.islands_for(m, want))}
                for e in built if e.get("model_sha256") == digest
            ]})
        self.library_groups.observe("models", out)
        return {"models": out, "problems": problems, "folder": str(self.models_folder())}

    def model_paths(self) -> set[str]:
        """The .onnx files of the models in the models folder (whose folders the window may open)."""
        try:
            return {str(m.path) for m in models.list_models(self.models_folder())[0]}
        except Exception:  # no models folder
            return set()

    def add_model(self, path: Path) -> dict[str, Any]:
        """Add an .onnx model, or queue converting .pth / .safetensors weights into one."""
        if convert.is_weights(path):
            if not path.is_file():
                raise SessionError(f"{path.name} is not there anymore.")
            if not convert.available():
                raise SessionError("Converting weights needs PyTorch, which is not installed. Run the setup script "
                                   "again (it installs the convert extra).")
            job = self.queue.add_convert(path)
            self.queue.changed()
            return {"converting": job, **self.list_models()}
        model = models.add(self.models_folder(), path)
        return {"added": model.to_dict(), **self.list_models()}

    def benchmark(self, model_id: str, width: int, height: int) -> dict[str, Any]:
        """Queue timing a model at a picture size, building its engine first if it is not built."""
        if not (16 <= width <= 8192 and 16 <= height <= 8192):
            raise SessionError("Choose a picture size between 16 and 8192 pixels.")
        model = models.find(self.models_folder(), model_id)
        precision = "fp16" if model.graph_precision == "fp16" or self.settings().get("models.precision") != "fp32" \
            else "fp32"
        need = pipeline.EngineNeed(model, width, height, precision)
        depends = [] if self.engine_path(model, width, height, precision) else [self.queue.add_engine(need)]
        self.queue.add_benchmark(need, depends)
        self.queue.changed()
        return {"queued": True}

    def _model_busy(self, model_id: str | None) -> str:
        """Why a model (with None, any model) cannot be deleted, or its engines removed, now: a waiting or
        running job needs it."""
        for j in self.queue.jobs():
            if j.state not in ("queued", "running"):
                continue
            if j.need is not None and model_id in (None, j.need.model.id):
                return f"{j.name} is in the queue. Cancel it first, or wait for it."
            layers = (j.recipe or {}).get("video", {}).get("layers", []) if j.kind == "video" else []
            if any(l.get("type") == "model" and l.get("enabled", True) and model_id in (None, l.get("model"))
                   for l in layers):
                return f"{j.name} in the queue uses {'this' if model_id else 'a'} model. Cancel it first, or wait for it."
        return ""

    @staticmethod
    def _cannot(what: str, exc: OSError) -> SessionError:
        """A file that could not be removed, in words (on Windows, usually one a program still has open)."""
        name = Path(exc.filename).name if exc.filename else "a file"
        return SessionError(f"{what}: {name} could not be removed ({exc.strerror or exc}). If a program has it open, "
                            "close it and try again.")

    def _engines_of(self, model: Model) -> list[Path]:
        digest = self.model_hash(model)
        out = []
        for about in self.engine_cache().glob("*.json"):
            try:
                if json.loads(about.read_text(encoding="utf-8")).get("model_sha256") == digest:
                    out.append(about.with_suffix(".engine"))
            except (OSError, ValueError):
                continue
        return out

    @staticmethod
    def _remove_engine(engine: Path) -> None:
        for path in (engine, engine.with_suffix(".json")):
            path.unlink(missing_ok=True)

    def delete_engines(self, model_id: str) -> dict[str, Any]:
        """Remove the engines built for one model (they are built again when needed)."""
        why = self._model_busy(model_id)
        if why:
            raise SessionError(why)
        model = models.find(self.models_folder(), model_id)
        found = self._engines_of(model)
        try:
            for engine in found:
                self._remove_engine(engine)
        except OSError as exc:
            raise self._cannot(f"Not every engine of {model.name} was removed", exc) from None
        self.queue.log(f"Removed {len(found)} engine{'s' if len(found) != 1 else ''} of {model.name}.")
        return {"removed": len(found), **self.list_models()}

    def delete_model(self, model_id: str) -> dict[str, Any]:
        """Delete a model (its package folder, or its .onnx file) and the engines built for it."""
        why = self._model_busy(model_id)
        if why:
            raise SessionError(why)
        folder = self.models_folder()
        model = models.find(folder, model_id)
        package = model.path.parent
        is_package = package.resolve() != folder.resolve() and package.parent.resolve() == folder.resolve()
        built = self._engines_of(model)  # found by the model's checksum, so before it goes
        # The model goes first, in one step: a package is moved to a hidden name (no longer a model) and then
        # removed, so a file another program holds leaves either the whole model or none of it.
        try:
            if is_package:
                hidden = package.with_name(f".{package.name}.deleting")
                if hidden.exists():
                    shutil.rmtree(hidden, ignore_errors=True)
                package.rename(hidden)
                shutil.rmtree(hidden, ignore_errors=True)
            else:
                model.path.unlink()
        except OSError as exc:
            raise self._cannot(f"{model.name} was not deleted", exc) from None
        try:
            for engine in built:
                self._remove_engine(engine)
        except OSError:
            pass  # engines of a model that is gone are never used; Engines > clear removes them
        self.queue.log(f"Deleted the model {model.name}.")
        self.library_groups.forget("models", model_id)
        return {"deleted": model.name, **self.list_models()}

    def engine_cache_size(self) -> dict[str, Any]:
        cache = self.engine_cache()
        files = [p for p in cache.glob("*") if p.is_file()] if cache.is_dir() else []
        return {"bytes": sum(p.stat().st_size for p in files), "engines": sum(1 for p in files if p.suffix == ".engine"),
                "folder": str(cache)}

    def clear_engines(self) -> dict[str, Any]:
        """Remove every built engine (they are built again when a job needs them)."""
        why = self._model_busy(None)
        if why:
            raise SessionError(why)
        cache = self.engine_cache()
        removed = 0
        try:
            for engine in cache.glob("*.engine") if cache.is_dir() else []:
                self._remove_engine(engine)
                removed += 1
            for timing in cache.glob("timing_*.cache") if cache.is_dir() else []:
                timing.unlink(missing_ok=True)
        except OSError as exc:
            raise self._cannot(f"{removed} engines were removed, then it stopped", exc) from None
        self.queue.log(f"Cleared the engine cache: {removed} engine{'s' if removed != 1 else ''} removed.")
        return {"removed": removed, **self.engine_cache_size(), **self.list_models()}

    def catalog(self) -> dict[str, Any]:
        """The models that can be downloaded (Amberkit's catalog and any added in Settings), each saying
        whether it is installed or being downloaded, and problems reading the catalogs."""
        found, problems = catalog.entries(catalog.addresses(self.settings().get("models.catalogs")))
        ids, sums = catalog.installed(self.models_folder())
        busy = {j.download["id"] for j in self.queue.jobs() if j.kind == "download" and j.download
                and j.state in ("queued", "running")}
        for e in found:
            e["installed"] = e["id"] in ids or e["sha256"] in sums
            e["downloading"] = e["id"] in busy
        return {"models": found, "problems": problems, "convert": convert.available()}

    def download_model(self, model_id: str, sha256: str = "", licence: str = "") -> dict[str, Any]:
        """Queue downloading a catalog model (its license was shown and accepted in the window). With
        ``sha256`` and ``licence``, the file and license must still be the ones the window showed."""
        found = {e["id"]: e for e in self.catalog()["models"]}
        entry = found.get(model_id)
        if entry is None:
            raise SessionError("That model is not in the catalog anymore. Open the catalog again.")
        if (sha256 and sha256 != entry["sha256"]) or (licence and licence != entry["licence"]):
            raise SessionError(f"The catalog's entry for {entry['name']} has changed since it was shown. Open the "
                               "catalog again to see its license.")
        if entry["installed"]:
            raise SessionError(f"{entry['name']} is already in your models.")
        if entry["kind"] == "weights" and not convert.available():
            raise SessionError(f"{entry['name']} comes as weights, and converting them needs PyTorch, which is not "
                               "installed. Run the setup script again (it installs the convert extra).")
        job = self.queue.add_download(entry)
        self.queue.changed()
        return {"queued": job}

    def build_engine(self, model_id: str, width: int, height: int, dynamic: bool = False) -> dict[str, Any]:
        """Queue an engine build by hand, ahead of any job needing it. ``dynamic`` builds one engine for any
        size up to the cover size (or ``width``×``height``, when larger), whatever Settings > Engine shapes says."""
        if not (16 <= width <= 8192 and 16 <= height <= 8192):
            raise SessionError("Choose a picture size between 16 and 8192 pixels.")
        model = models.find(self.models_folder(), model_id)
        values = self.settings()
        precision = "fp16" if model.graph_precision == "fp16" or values.get("models.precision") != "fp32" else "fp32"
        if dynamic and self.dynamic_engine(model, width, height, precision):
            return {"queued": False, "message": f"{model.name} already has a dynamic engine that takes {width}×{height}."}
        if not dynamic and self.engine_path(model, width, height, precision):
            return {"queued": False, "message": f"The engine for {model.name} at {width}×{height} is already built."}
        self.queue.add_engine(pipeline.EngineNeed(model, width, height, precision, dynamic=dynamic))
        self.queue.changed()
        return {"queued": True, "message": ""}

    def _first_model(self) -> str:
        try:
            found = models.list_models(self.models_folder())[0]
        except Exception:  # no models folder yet: start without a model
            found = []
        return found[0].id if found else ""

    def new_recipe(self) -> dict[str, Any]:
        """The recipe a new project starts with: Settings > Defaults > Recipe for new projects."""
        recipe_id = str(self.settings().get("defaults.new_project_recipe") or project.DEFAULT_RECIPE)
        return project.new_recipe(model=self._first_model(), recipe_id=recipe_id)

    # ------------------------------------------------------------ recipes and encoder profiles

    def recipe_list(self) -> list[dict[str, Any]]:
        """Every recipe with its contents, so the window can tell when the one in use has been changed."""
        items, _ = recipes.list_recipes()
        out = []
        for item in items:
            try:
                out.append({**item.to_dict(), "recipe": recipes.normalize(item.data, name=item.name)})
            except Exception:  # a file with values Amberkit cannot use: list it without contents
                out.append(item.to_dict())
        self.library_groups.observe("recipes", out)
        return out

    def load_recipe(self, recipe_id: str) -> dict[str, Any]:
        recipe = recipes.load(recipe_id)
        self._flag_scripts(recipe)
        recipe = self._mark_scripts(recipe)
        first = self._first_model()
        for layer in recipe["video"]["layers"]:
            if layer["type"] == "model" and not layer.get("model"):
                layer["model"] = first
        return recipe

    def save_recipe(self, recipe: dict[str, Any], name: str, overwrite: bool = False,
                    recipe_id: str = "") -> dict[str, Any]:
        """Save a recipe under ``name``; with ``recipe_id``, over that one of the user's (it keeps its file
        even when it was renamed)."""
        self._keep_scripts([recipe])
        if recipe_id and recipes.store.find(recipe_id).builtin:
            raise SessionError("Built-in recipes stay as they are. Save your own copy with Save as.")
        item = recipes.save(recipe, name, overwrite=overwrite or bool(recipe_id), item_id=recipe_id)
        saved = recipes.load(item.id)
        return {"recipe": saved, "recipes": self.recipe_list()}

    def delete_recipe(self, recipe_id: str) -> dict[str, Any]:
        recipes.delete(recipe_id)
        self.library_groups.forget("recipes", recipe_id)
        return {"recipes": self.recipe_list()}

    def import_recipe(self, path: Path) -> dict[str, Any]:
        item = recipes.import_file(path)
        return {"imported": item.name, "recipes": self.recipe_list()}

    def profile_list(self) -> list[dict[str, Any]]:
        found, problems = profiles.list_profiles()
        self._warn_once(problems)
        self.library_groups.observe("profiles", found)
        return found

    def _warn_once(self, problems: list[str]) -> None:
        """Say once in the log that a data file cannot be used, instead of on every refresh."""
        for problem in problems:
            if problem not in self._warned:
                self._warned.add(problem)
                self.queue.log(problem, "warn")

    # ------------------------------------------------------------ scripts that came in a file

    # A VS filter layer is Python. Scripts in the user's filters, and ones typed or saved in this window, are
    # theirs. A script that arrives inside a project file or a recipe file (a season folder from someone
    # else, a shared recipe) is not run, measured or tested until the user has read it and trusted it.

    @staticmethod
    def _filter_layers(recipe: dict[str, Any]) -> list[dict[str, Any]]:
        return [l for l in (recipe.get("video") or {}).get("layers", [])
                if isinstance(l, dict) and l.get("type") == "filter" and l.get("code")]

    def _trusted_scripts(self) -> set[str]:
        if self._trusted is None:
            self._trusted = {str(h) for h in self._state().get("trusted_scripts", []) if isinstance(h, str)}
            self._trusted |= self._filter_hashes()
        return self._trusted

    def _flag_scripts(self, recipe: dict[str, Any]) -> None:
        """Remember the scripts in a recipe read from a file that the user has not trusted yet."""
        trusted = self._trusted_scripts()
        for layer in self._filter_layers(recipe):
            h = _code_hash(str(layer["code"]))
            if h not in trusted:
                self._untrusted.add(h)

    def _keep_scripts(self, recipes_: list[dict[str, Any]]) -> None:
        """Scripts the window sends that did not come from a file are the user's own: trust them for good, so
        the project file or recipe they are saved in opens without asking."""
        fresh = {_code_hash(str(l["code"])) for r in recipes_ for l in self._filter_layers(r)}
        fresh -= self._untrusted
        if fresh - self._trusted_scripts():
            self._trusted_scripts().update(fresh)
            self._save_state(trusted_scripts=sorted(h for h in self._trusted_scripts()
                                                    if h not in self._filter_hashes()))

    @staticmethod
    def _filter_hashes() -> set[str]:
        """The scripts of the built-in and the user's own filters, and the new Custom script placeholder."""
        codes = [str((i.data.get("script") or {}).get("code") or "").strip("\n") for i in filters.store.items()[0]]
        codes.extend(filters.legacy_scripts())
        return {_code_hash(c) for c in codes if c} | {_code_hash(filters.custom_layer()["code"])}

    def _untrusted_layers(self, recipe: dict[str, Any]) -> list[str]:
        return [str(l.get("title") or "Custom script") for l in self._filter_layers(recipe)
                if l.get("enabled", True) and _code_hash(str(l["code"])) in self._untrusted]

    def _refuse_untrusted(self, recipe: dict[str, Any]) -> None:
        titles = self._untrusted_layers(recipe)
        if titles:
            raise SessionError(
                f"{', '.join(titles)} {'runs a script' if len(titles) == 1 else 'run scripts'} that came in a "
                f"project or recipe file and {'has' if len(titles) == 1 else 'have'} not been run on this computer. "
                "A script can do anything your account can: open the layer, read it, and press Trust this script.")

    def _mark_scripts(self, recipe: dict[str, Any]) -> dict[str, Any]:
        """A copy of the recipe whose untrusted layers say so, for the window to show."""
        out = copy.deepcopy(recipe)
        for layer in self._filter_layers(out):
            if _code_hash(str(layer["code"])) in self._untrusted:
                layer["untrusted"] = True
            else:
                layer.pop("untrusted", None)
        return out

    def trust_script(self, code: str) -> dict[str, Any]:
        """The user read a script that came in a file and chose to run it."""
        h = _code_hash(code)
        self._untrusted.discard(h)
        self._trusted_scripts().add(h)
        self._save_state(trusted_scripts=sorted(h for h in self._trusted_scripts()
                                                if h not in self._filter_hashes()))
        return {"trusted": True}

    def save_profile(self, part: dict[str, Any], name: str, description: str = "",
                     overwrite: bool = False) -> dict[str, Any]:
        profiles.save(part, name, description, overwrite=overwrite)
        return {"profiles": self.profile_list()}

    def delete_profile(self, profile_id: str) -> dict[str, Any]:
        profiles.store.delete(profile_id)
        self.library_groups.forget("profiles", profile_id)
        return {"profiles": self.profile_list()}

    def import_profile(self, path: Path) -> dict[str, Any]:
        item = profiles.import_file(path)
        return {"imported": item.name, "profiles": self.profile_list()}

    # ------------------------------------------------------------ episode titles (opt-in)

    def _title_service(self) -> str:
        service = str(self.settings().get("metadata.title_service") or "none")
        if service not in titles.SERVICES:
            raise SessionError("Title lookup is off. Turn it on in Settings > Metadata (TVMaze or TMDB).")
        return service

    def title_search(self, query: str) -> dict[str, Any]:
        service = self._title_service()
        try:
            return {"service": service, "shows": titles.search(service, query, titles.read_key(service))[:20]}
        except titles.TitleError as exc:
            raise SessionError(str(exc)) from None

    def title_episodes(self, show: str, seasons: list[int], group: str = "") -> dict[str, Any]:
        service = self._title_service()
        try:
            return {"episodes": titles.episodes(service, show, seasons, titles.read_key(service), group)}
        except titles.TitleError as exc:
            raise SessionError(str(exc)) from None

    def title_orders(self, show: str) -> dict[str, Any]:
        service = self._title_service()
        try:
            return titles.orders(service, show, titles.read_key(service))
        except titles.TitleError as exc:
            raise SessionError(str(exc)) from None

    def title_key(self, key: str | None = None) -> dict[str, Any]:
        """Whether a TMDB key is kept; with ``key``, keep that one ("" forgets it)."""
        if key is not None:
            titles.write_key("tmdb", key)
        return {"set": bool(titles.read_key("tmdb")), "file": str(titles.keys_file())}

    def project_dict(self) -> dict[str, Any]:
        out = self.project.to_dict(self.recipe_list(), tracks.rules_from(self.settings()))
        out["groups"] = [{**g, "recipe": self._mark_scripts(g["recipe"])} for g in out["groups"]]
        out["filterUpdates"] = self.filter_updates()
        for s in out["sources"]:
            s["index"] = self.indexer.state.get(s["id"], -1)
        return out

    def _index_project(self) -> None:
        """Index the project's readable files in the background, in list order (see core/indexer.py)."""
        self.indexer.set_files([(s.id, s.path, s.info.video_index) for s in self.project.sources
                                if s.info is not None and not s.removed])

    # ------------------------------------------------------------ VS filters

    def filter_list(self) -> dict[str, Any]:
        found, problems = filters.list_filters()
        self.library_groups.observe("filters", found)
        return {"filters": found, "problems": problems}

    def filter_updates(self) -> list[dict[str, Any]]:
        """Filter layers in this project whose saved filter has a newer version (prompt "filter_updated")."""
        out = []
        for group in self.project.groups:
            for layer in group["recipe"]["video"]["layers"]:
                item = filters.newer(layer) if layer.get("type") == "filter" else None
                if item:
                    out.append({"group": group["id"], "layer": layer["id"], "filter": item.id, "name": item.name,
                                "version": int(item.data.get("version", 1))})
        return out

    def save_filter(self, layer: dict[str, Any], name: str, category: str = "", description: str = "",
                    overwrite: str = "") -> dict[str, Any]:
        """Save a layer's script as a VS filter, or update the user's own (``overwrite`` = its id)."""
        self._refuse_untrusted({"video": {"layers": [{**layer, "enabled": True}]}})
        item = filters.save(layer, name, category=category, description=description, overwrite_id=overwrite)
        return {"layer": filters.layer_from(item), "waiting": self.queue.uses_filter(item.id) if overwrite else 0,
                **self.filter_list()}

    def delete_filter(self, filter_id: str) -> dict[str, Any]:
        filters.store.delete(filter_id)
        self.library_groups.forget("filters", filter_id)
        return self.filter_list()

    def import_filter(self, path: Path) -> dict[str, Any]:
        item = filters.import_file(path)
        return {"imported": item.name, **self.filter_list()}

    def update_queued_filter(self, filter_id: str) -> dict[str, Any]:
        """Give waiting jobs that use a filter its newest version (after "queue_uses_edit" was answered yes)."""
        item = filters.store.find(filter_id)
        return {"updated": self.queue.update_filter(filters.layer_from(item))}

    def test_layer(self, source_id: str, recipe: dict[str, Any], layer_id: str) -> dict[str, Any]:
        """Run the recipe's filters up to and including one layer on the real file, and render one frame from
        the middle: finds mistakes in a VS filter before a job does. Models are stood in for by a plain
        enlargement, so this is quick and needs no engine."""
        try:
            src = self.project.find(source_id)
        except KeyError:
            raise SessionError("Select a file first: the test runs on it.") from None
        layers = recipe.get("video", {}).get("layers", [])
        target = next((l for l in layers if l.get("id") == layer_id), None)
        if target is None or target.get("type") != "filter":
            raise SessionError("That layer is not a VS filter.")
        self._refuse_untrusted(recipe)
        mistake = filters.check_code(str(target.get("code") or ""))
        if mistake:
            raise ScriptError(mistake.split(": ", 1)[-1], 0, "")
        # A few frames from the middle, cut out with FFmpeg, which jumps straight there: opening the whole
        # file would make BestSource index all of it first (half a minute for an episode).
        snippet = self._snippet(src)
        mem_gb = max(0, int(self.settings().get("queue.memory_limit") or 0))
        cache_lines = [f"core.max_cache_size = min(core.max_cache_size, {mem_gb * 1024})"] if mem_gb else []
        matrix = pipeline.matrix_of(src.info) if src.info else "709"
        lines = ["import vapoursynth as vs", "from amberkit.core.vs_layers import to_16bit", "core = vs.core",
                 *cache_lines, "before = None", pipeline.source_line(snippet, str(snippet.parent)),
                 *pipeline.source_color_lines(src.info), "original = clip"]
        for n, layer in enumerate(layers, start=1):
            if layer is not target and not (layer.get("enabled") and layer in pipeline.active_layers(recipe)):
                continue
            if layer.get("type") == "filter":
                lines += ["", *pipeline.filter_lines(layer, n, matrix)]
            elif layer.get("type") == "model":
                try:
                    scale = models.find(self.models_folder(), str(layer.get("model") or "")).scale
                except Exception:  # no model chosen: the test is about the filter, so skip it
                    continue
                lines += pipeline.model_stand_in(scale, matrix)
            if layer is target:
                break
        frames = src.info.frames if src.info else 1
        report = self._run_script("test", "\n".join(lines) + "\n", frame=SNIPPET_FRAMES // 2)
        return {"width": report["width"], "height": report["height"], "frames": frames,
                "format": report.get("format", ""), "frame": frames // 2}

    def _snippet(self, src: project.SourceFile) -> Path:
        """``SNIPPET_FRAMES`` frames from the middle of a file, losslessly, for testing VS filters. Filters that
        look at neighboring frames still have them. Only the latest one is kept."""
        folder = self.jobs_dir() / "checks"
        folder.mkdir(parents=True, exist_ok=True)
        stat = src.path.stat()
        # FFV1 cannot store XYZ. Keep the original cinema frames for the same conversion as a job.
        codec = "copy" if src.info and src.info.pix_fmt in pipeline.XYZ12 else "ffv1"
        digest = hashlib.sha256(f"{src.path}|{stat.st_size}|{stat.st_mtime}|{codec}".encode()).hexdigest()[:16]
        target = folder / f"snippet-{digest}.mkv"
        if target.is_file():
            return target
        for old in folder.glob("snippet-*"):
            old.unlink(missing_ok=True)
        middle = max(0.0, (src.info.duration if src.info else 0) / 2 - 0.2)
        partial = target.with_name(target.stem + ".partial.mkv")
        result = tools.run([self.tool("ffmpeg"), "-v", "error", "-nostdin", "-y", "-ss", f"{middle:.3f}", "-i", src.path,
                            "-map", f"0:{src.info.video_index if src.info else 0}", "-frames:v", str(SNIPPET_FRAMES),
                            "-c:v", codec, "-an", "-sn", "-f", "matroska", partial], timeout=60)
        if result.returncode != 0 or not partial.is_file():
            raise SessionError(f"Could not read frames from {src.path.name} to test on: "
                               f"{result.stderr.strip().splitlines()[-1] if result.stderr.strip() else 'FFmpeg failed'}")
        partial.replace(target)
        return target

    # ------------------------------------------------------------ preview

    #: Frames decoded at a time for the preview of a file not indexed yet: a block of this many, with a few
    #: more on each side for filters that look at neighboring frames.
    PREVIEW_BLOCK = 12
    PREVIEW_MARGIN = 4

    def preview_frame(self, source_id: str, frame: int, recipe: dict[str, Any],
                      ticket: int | None = None, encode: bool = False, retry: bool = False) -> dict[str, Any] | None:
        """One frame of a file as the preview shows it: the source, and the result of ``recipe`` (what the
        encoder would get), as 8-bit RGB. None when a newer request overtook this one.

        A file already indexed is opened as a job opens it, so the frame is exact. Until then FFmpeg decodes
        a block of frames around it straight into the preview worker (a fraction of a second; ``approx``: found
        by time, a frame can be one off), and the file is moved to the front of the indexing.

        ``encode`` (Preview Encode) also encodes about a second around the frame with the recipe's encoder
        settings and adds the decoded frame as "encoded", with the stretch's bitrate (``encodeStats``).
        A newer request gives up on a Preview Encode still running, which then returns None."""
        if not retry:
            self.preview_worker.cancel_encode()
        try:
            src = self.project.find(source_id)
        except KeyError:
            raise SessionError("That file is no longer in the project.") from None
        if src.info is None:
            raise SessionError(src.problem or f"{src.path.name} could not be read.")
        info = src.info
        total = max(1, info.frames)
        frame = max(0, min(int(frame), total - 1))
        values = self.settings()
        scale = {"half": 2, "quarter": 4}.get(str(values.get("preview.resolution")), 1)
        exact = self.indexer.ready(source_id)
        if not exact:
            self.indexer.first(source_id)

        # The script's opening: the real file, or a block decoded around the frame. Preview Encode needs
        # about half a second on each side of the frame, so the encoder works as it does in a whole file.
        fps = info.fps or 24
        half = max(1, round(float(fps) / 2))
        if exact:
            opening, at = [pipeline.source_line(src.path, str(paths.index_dir()))], frame
            stretch = (max(0, frame - half), min(total, frame + half + 1))
        else:
            if encode:
                start, count = max(0, frame - half), 2 * half + 1
            else:
                start = max(0, (frame // self.PREVIEW_BLOCK) * self.PREVIEW_BLOCK - self.PREVIEW_MARGIN)
                count = self.PREVIEW_BLOCK + 2 * self.PREVIEW_MARGIN
            fmt = "XYZ12" if info.pix_fmt in pipeline.XYZ12 else pipeline.vs_format(info.pix_fmt)
            opening = [f"clip = ffmpeg_frames({str(self.tool('ffmpeg'))!r}, {str(src.path)!r}, "
                       f"{float(info.video_start + start / fps):.6f}, {count}, "
                       f"{info.video_index}, {info.width}, {info.height}, {fmt!r}, "
                       f"{fps.numerator}, {fps.denominator})"]
            at = frame - start
            stretch = (0, count)
        opening += pipeline.source_color_lines(info)

        message, stand_ins, layers, display, enc = "", [], [], [], None
        result_size = None
        source_corrected = False
        gpu_busy = self.queue.running_gpu()
        try:
            self._refuse_untrusted(recipe)
            plan = pipeline.plan_job(src.path, info, recipe, values, ffmpeg=self.tool("ffmpeg"),
                                     find_model=lambda m: models.find(self.models_folder(), m),
                                     engine_path=(lambda *a: None) if gpu_busy else self.engine_path,
                                     measure=self.measure, plugins=self.plugins(),
                                     index_dir=str(paths.index_dir()), preview=True)
            problems = [p.message for p in plan.errors if not p.message.startswith(("The output", "Its output"))]
            if problems:
                message = problems[0]
            elif plan.route == pipeline.ROUTE_VS:
                layers, display, stand_ins = plan.script_layers, plan.display_lines, plan.stand_ins
                result_size = plan.size
                source_corrected = plan.source_corrected
            if encode and not problems:
                enc = plan.encode_preview
        except SessionError as exc:
            message = str(exc)

        def script(with_layers: bool) -> str:
            lines = ["import vapoursynth as vs",
                     "from amberkit.core.vs_layers import ffmpeg_frames, model, recover_detail, to_16bit",
                     "core = vs.core", "before = None", *opening, "original = clip", "source = clip"]
            if with_layers and enc:
                # What the encoder gets, kept before it is turned into RGB for the screen.
                if not layers:
                    lines.append("clip = source")
                lines += [*layers, enc["to_encoder"], "encoder_input = clip"]
                if layers:
                    lines += [*display[1:], "result = clip"]
            elif with_layers:
                lines += [*layers, *display, "result = clip"]
            if with_layers and source_corrected and not enc:
                lines.append("source = _preview_source")
            lines.append(pipeline.display_source_line(info))
            if not with_layers or not layers:
                lines.append("result = source")  # no video layers: the picture is the source's
            if scale > 1:
                for name in ("source", "result"):
                    lines.append(f"{name} = core.resize.Bicubic({name}, width=max(2, {name}.width // {scale}), "
                                 f"height=max(2, {name}.height // {scale}))")
            return "\n".join(lines) + "\n"

        text = script(not message)
        request = None
        if enc:
            request = {"start": stretch[0], "end": stretch[1], "target": at, "scale": scale,
                       "matrix": enc["matrix"], "range": enc["range"],
                       "cmd": [str(self.tool("ffmpeg")), "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
                               "-f", "yuv4mpegpipe", "-i", "-", *enc["video_args"], "-an", "-f", "matroska", "{out}"]}
        try:
            rendered = self._render(text, at, ticket, request)
        except PreviewBusy:
            # A job took the GPU after this frame was planned: plan it again, with stand-ins for models.
            if gpu_busy or retry:
                raise SessionError("The preview was stopped for a job. Try the frame again.") from None
            return self.preview_frame(source_id, frame, recipe, ticket, encode, retry=True)
        except PreviewError as exc:
            if message or not layers:
                raise SessionError(str(exc)) from None
            message = str(ScriptError(str(exc), exc.line, text))
            text = script(False)
            try:
                rendered = self._render(text, at, ticket)
            except PreviewError as again:
                raise SessionError(str(again)) from None
        if rendered is None:
            return None
        stats = None
        if rendered.get("encode"):
            seconds = rendered["encode"]["frames"] / float(fps)
            kbps = rendered["encode"]["bytes"] * 8 / 1000 / max(seconds, 1e-6)
            stats = {"kbps": round(kbps), "estimate": round(kbps * 1000 / 8 * total / float(fps))}
        return {"frames": rendered["frames"], "frame": frame, "total": total, "approx": not exact,
                "encodeStats": stats, "sourceRect": rendered.get("source_rect"),
                "sourceCorrected": source_corrected and not message and not enc,
                "resultSize": result_size if layers and not message else (info.width, info.height),
                "message": message, "standIns": stand_ins, "index": self.indexer.state.get(source_id, -1),
                "scale": scale, "gpuBusy": gpu_busy and bool(stand_ins)}

    def _render(self, script: str, frame: int, ticket: int | None, encode: dict | None = None) -> dict | None:
        key = (script_key(script), frame, json.dumps(encode, sort_keys=True) if encode else "")
        cached = self._frames.get(key)
        if cached is not None:
            return cached
        # With Preview Encode, the result before encoding stands beside the encoded one; the source is not sent.
        outputs = ["result"] if encode else ["source", "result"]
        mem_gb = max(0, int(self.settings().get("queue.memory_limit") or 0))
        rendered = self.preview_worker.render(script, frame, outputs, 1, ticket, encode=encode, memory_limit=mem_gb)
        if rendered is not None:
            self._frames.limit = int(self.settings().get("preview.cache_mb") or 1024) * 1024 * 1024
            self._frames.put(key, rendered)
        return rendered

    # ------------------------------------------------------------ encoding benchmark

    def _encode_bench_plan(self, source_id: str, recipe: dict) -> tuple[project.SourceFile, dict, list[dict]]:
        """What the encoding benchmark needs for one file and recipe: the source, the encoder's part of the
        plan (arguments, format, the size FFmpeg is handed) and each model's measured speed at its size."""
        try:
            src = self.project.find(source_id)
        except KeyError:
            raise SessionError("That file is no longer in the project. Open the folder again.") from None
        if src.info is None:
            raise SessionError(f"{src.path.name} could not be read, so it cannot be used for the benchmark.")
        if not (recipe.get("encode") or {}).get("enabled"):
            raise SessionError("Encode is off, so the video is copied and there is no encoder to time. "
                               "Turn Encode on first.")
        self._refuse_untrusted(recipe)
        used: list[tuple[Model, int, int, Path | None]] = []

        def engine(model: Model, width: int, height: int, precision: str) -> Path | None:
            try:
                found = self.engine_path(model, width, height, precision)
            except Exception:  # no GPU or TensorRT: no engine, and no speed to show
                found = None
            used.append((model, width, height, found))
            return found

        plan = pipeline.plan_job(src.path, src.info, recipe, self.settings(), ffmpeg=self.tool("ffmpeg"),
                                 find_model=lambda m: models.find(self.models_folder(), m), engine_path=engine,
                                 measure=self.measure, plugins=self.plugins(), index_dir=str(paths.index_dir()),
                                 preview=True)
        errors = [p.message for p in plan.errors if not p.message.startswith(("The output", "Its output"))]
        if errors:
            raise SessionError(errors[0])
        if plan.encode_preview is None:
            raise SessionError("This recipe does not encode the video, so there is no encoder to time.")
        rates = []
        for model, width, height, found in used:
            fps = None
            if found is not None:
                try:
                    about = json.loads(found.with_suffix(".json").read_text(encoding="utf-8"))
                    by_size = about.get("benchmarks") if isinstance(about.get("benchmarks"), dict) else {}
                    fps = by_size.get(f"{width}x{height}") or (None if about.get("dynamic")
                                                               else about.get("benchmark_fps"))
                except (OSError, ValueError):
                    pass
            rates.append({"model": model.id, "name": model.name, "width": width, "height": height,
                          "fps": fps, "engine": found is not None})
        return src, plan.encode_preview, rates

    def encode_benchmark_info(self, source_id: str, recipe: dict) -> dict[str, Any]:
        """What Encode > Benchmark the encoder shows: the size and settings it would time, the last result for
        exactly those, and the speed of each model in the recipe (from their own benchmarks)."""
        src, enc, rates = self._encode_bench_plan(source_id, recipe)
        quote = subprocess.list2cmdline if sys.platform == "win32" else shlex.join
        k = encode_bench.key(enc["video_args"], enc["width"], enc["height"], enc["format"])
        count = encode_bench.frame_count(enc["width"], enc["height"], enc["format"], src.info.fps, src.info.frames)
        return {"file": src.path.name, "width": enc["width"], "height": enc["height"], "format": enc["format"],
                "args": quote(enc["video_args"]), "key": k, "frames": count,
                "result": encode_bench.load().get(k), "models": rates}

    def benchmark_encode(self, source_id: str, recipe: dict) -> dict[str, Any]:
        """Queue timing the recipe's encoder at the output size, on a few seconds from the middle of the file."""
        src, enc, _ = self._encode_bench_plan(source_id, recipe)
        info = src.info
        width, height, fmt = enc["width"], enc["height"], enc["format"]
        count = encode_bench.frame_count(width, height, fmt, info.fps, info.frames)
        start = max(0, info.frames // 2 - count // 2)
        k = encode_bench.key(enc["video_args"], width, height, fmt)
        bench = {"key": k, "format": fmt, "video_args": enc["video_args"], "ffmpeg": str(self.tool("ffmpeg")),
                 "results": str(encode_bench.results_path()), "source_name": src.path.name,
                 "script": encode_bench.script(src.path, info, width, height, fmt, enc["matrix"], enc["range"],
                                               start, count, str(paths.index_dir()), bool(enc.get("rgb")))}
        job = self.queue.add_encode_benchmark(bench, f"Encoder benchmark: {width}×{height}")
        self.queue.changed()
        return {"queued": True, "job": job, "key": k}

    # ------------------------------------------------------------ project

    def open_last(self) -> None:
        if self.settings().get("general.on_start") != "last":
            return
        last = self._state().get("last_folder")
        if last and Path(last).is_dir():
            try:
                self.open_folder(Path(last))
            except Exception as exc:  # noqa: BLE001 - whatever went wrong, the window must still start
                self.queue.log(f"The last folder, {Path(last).name}, could not be opened again: {exc}", "warn")

    def open_folder(self, folder: Path) -> dict[str, Any]:
        # Number files after every file seen so far: queued jobs keep pointing at the right source.
        start = max([self._last_id, *(int(s.id[1:]) for s in self.project.sources)]) + 1
        # Build the new project on the side: if anything below fails, the open one stays open.
        opened = project.open_folder(folder, self.tool("ffprobe"), self.new_recipe(), start)
        saved = project.project_file(folder, str(self.settings().get("storage.project_files") or "beside"))
        state = project.read_state(saved) if saved else None
        blocked = ""
        if state:
            try:
                project.apply_state(opened, state, recipes.normalize)
            except Exception as exc:  # noqa: BLE001 - a damaged or newer project file
                # Open with the defaults, but leave the file alone: saving over it would lose the user's work.
                opened = project.open_folder(folder, self.tool("ffprobe"), self.new_recipe(), start)
                state = None
                blocked = (f"{saved.name} in {folder.name} could not be read ({exc}), so the folder opened with "
                           f"the default recipe and the file is left as it is. Changes are not saved until you "
                           f"move it away.")
                self.queue.log(blocked, "warn")
        # Where each file's last output went is kept when the same folder is read again (F5), even when
        # project files are off and so cannot carry it.
        if self.project.folder is not None and self.project.folder == opened.folder:
            before = {s.path: s.last_output for s in self.project.sources if s.last_output}
            for s in opened.sources:
                if not s.last_output and s.path in before:
                    s.last_output = before[s.path]
        self.project = opened
        self._save_blocked = blocked
        for g in self.project.groups:
            self._flag_scripts(g["recipe"])
        self._last_id = max((int(s.id[1:]) for s in self.project.sources), default=start - 1)
        self._save_state(last_folder=str(folder))
        self._index_project()
        n = len(self.project.sources)
        self.queue.log(f"Opened {folder.name}: {n} video{'s' if n != 1 else ''}"
                       f"{', with its saved recipe and choices' if state else ''}.")
        for s in self.project.sources:
            if s.problem:
                self.queue.log(s.problem, "warn")
        return self.project_dict()

    def _project_file(self) -> Path | None:
        if self.project.folder is None:
            return None
        return project.project_file(self.project.folder, str(self.settings().get("storage.project_files") or "beside"))

    def _write_project(self, target: Path) -> None:
        # A job can finish as the window saves. Serialize both the snapshot and its .partial file.
        current = self.project
        with self._project_write_lock:
            project.write_state(target, project.state_of(current, recipes.compact))

    def save_project(self, groups: list[dict], files: dict[str, dict]) -> dict[str, Any]:
        """Take the window's choices (groups with their recipes; per file: group, checkbox state, names, unchecked tracks)
        and keep them in the project file. Returns where it went, or why it could not be saved."""
        if groups:
            self._keep_scripts([g.get("recipe") or {} for g in groups if isinstance(g, dict)])
            self.project.groups = [{"id": str(g.get("id") or "A"), "kind": str(g.get("kind") or "video"),
                                    "recipe": _with_source(g.get("recipe") or {})}
                                   for g in groups if isinstance(g, dict)]
        by_id = {s.id: s for s in self.project.sources}
        for source_id, choice in (files or {}).items():
            src = by_id.get(source_id)
            if src is None or not isinstance(choice, dict):
                continue
            src.group = str(choice.get("group") or self.project.groups[0]["id"])
            src.ticked = bool(choice.get("ticked", True))
            src.out_name = str(choice.get("name") or "")
            src.out_title = choice.get("title") if isinstance(choice.get("title"), str) else None
            src.drop = [str(d) for d in choice.get("drop", []) if isinstance(d, str)]
            src.tracks = project.tracks_of(choice.get("tracks"))
            src.trim = project.trim_of(choice.get("trim"))
        target = self._project_file()
        if target is None:
            return {"saved": "", "message": "" if self.project.folder is None else "Project files are off."}
        if self._save_blocked:
            return {"saved": "", "message": self._save_blocked}
        try:
            self._write_project(target)
        except OSError as exc:
            return {"saved": "", "message": f"The project could not be saved in {target.parent} ({exc.strerror}). "
                                            "Settings > Storage > Project files can keep it in Amberkit's data "
                                            "folder instead."}
        return {"saved": str(target), "message": ""}

    def remove_sources(self, source_ids: list[str]) -> dict[str, Any]:
        """Take files out of the project (the files themselves are not touched). Remembered in the project
        file; adding a file again brings it back."""
        ids = set(source_ids)
        removed = [s for s in self.project.sources if s.id in ids and not s.removed]
        for s in removed:
            s.removed = True
        if removed:
            self._index_project()
        target = self._project_file()
        if removed and target is not None and not self._save_blocked:
            try:
                self._write_project(target)
            except OSError:
                pass  # the window already says when the project cannot be saved
        if removed:
            self.queue.log(f"Removed {len(removed)} file{'s' if len(removed) != 1 else ''} from the project. "
                           "The files themselves are untouched.")
        return {"removed": [s.id for s in removed]}

    def add_files(self, files: list[Path]) -> dict[str, Any]:
        before = len(self.project.sources)
        if not self.project.name:
            self.project.name = "Loose files"
        project.add_files(self.project, files, self.tool("ffprobe"))
        self._last_id = max([self._last_id, *(int(s.id[1:]) for s in self.project.sources)])
        added = len(self.project.sources) - before
        self.queue.log(f"Added {added} file{'s' if added != 1 else ''}.")
        self._index_project()
        return self.project_dict()

    # ------------------------------------------------------------ jobs

    @staticmethod
    def _batches(source_ids: list[str] | None, recipe: dict | None, names: dict | None,
                 batches: list[dict] | None) -> list[dict]:
        """Files to plan, as groups that each have their own recipe: ``batches`` from the window, or one
        group made of ``source_ids`` and ``recipe``."""
        if batches is None:
            batches = [{"sources": source_ids or [], "recipe": recipe or {}, "names": names or {}}]
        return [b for b in batches if isinstance(b, dict) and isinstance(b.get("recipe"), dict)]

    def _plans(self, batches: list[dict]) -> list[tuple[project.SourceFile, pipeline.Plan, dict, dict]]:
        """Plan each file with its group's recipe. A batch's ``names`` maps a source id to
        {"name": …, "title": …, "drop": [track ids]} the user set for it in Tracks and Metadata."""
        ctx = self.context()
        out = []
        for batch in batches:
            if batch.get("sources"):
                self._refuse_untrusted(batch["recipe"])
            names = batch.get("names") if isinstance(batch.get("names"), dict) else {}
            for sid in batch.get("sources", []):
                try:
                    src = self.project.find(sid)
                except KeyError:
                    raise SessionError("That file is no longer in the project. Open the folder again.") from None
                if src.info is None:
                    continue
                given = _given(names, sid)
                plan = pipeline.plan_job(src.path, src.info, batch["recipe"], ctx.settings, ffmpeg=ctx.ffmpeg,
                                         find_model=ctx.find_model, engine_path=self.engine_path,
                                         name=given["name"], title=given["title"], drop=given["drop"],
                                         arrangement=given["tracks"],
                                         trim=given["trim"],
                                         measure=self.measure, plugins=self.plugins(),
                                         index_dir=str(paths.index_dir()),
                                         keyframe=lambda path, stream, at: probe.keyframe_before(
                                             path, ctx.ffprobe, stream, at))
                out.append((src, plan, batch["recipe"], given))
        # Two files must never write the same output, in one group or across groups, and no output may land on
        # a source: one in the project (ep1 named "ep2" beside ep2.mkv) or one a queued job still reads.
        seen: dict[Path, str] = {}
        sources = {s.path.resolve(): s.path.name for s in self.project.sources}
        sources.update({p: p.name for p in self.queue.active_files()[0]})
        for src, plan, _, _ in out:
            target = plan.output.resolve()
            if target in sources and target != src.path.resolve():
                plan.problems.append(pipeline.Problem(
                    "error", f"Its output, {plan.output.name}, would replace the source {sources[target]}. Give "
                             "it another name, or choose another output folder."))
            other = seen.setdefault(target, src.path.name)
            if other != src.path.name:
                plan.problems.append(pipeline.Problem(
                    "error", f"Its output name, {plan.output.name}, is the same as {other}'s. Give one another name."))
        return out

    def _busy(self, src: project.SourceFile, plan: pipeline.Plan) -> str:
        """Why this file cannot be queued now because of jobs already queued, or ""."""
        sources, outputs = self.queue.active_files()
        if src.path.resolve() in sources:
            return "Already in the queue."
        if plan.output.resolve() in outputs:
            return f"A job in the queue already writes {plan.output.name}. Give this file another output name."
        return ""

    def preview(self, source_id: str, recipe: dict, names: dict | None = None) -> dict[str, Any]:
        """The exact script and commands a job would run for one file, without queuing it (rule 2)."""
        plans = self._plans([{"sources": [source_id], "recipe": recipe, "names": names or {}}])
        if not plans:
            raise SessionError("That file could not be read, so there is no command to show.")
        src, plan, recipe, given = plans[0]
        quote = subprocess.list2cmdline if sys.platform == "win32" else shlex.join
        route, script, commands = plan.route, plan.script, plan.commands_text("job.vpy")
        if plan.route == pipeline.ROUTE_IN_PLACE and src.info is not None:
            args = outputs.propedit_args(src.path, plan.expected, src.info)
            commands = quote(["mkvpropedit", *args]) if len(args) > 1 else \
                f"# {src.path.name} already has these names and flags: nothing to run."
        else:
            # An output made before whose picture is kept: what the job will do with it instead.
            earlier = self._earlier(src, plan)
            if earlier and earlier[0] != outputs.FULL:
                kind, why, old, final = earlier
                script = ""
                if kind == outputs.DONE:
                    route, commands = "Up to date", f"# {old.name} is up to date: nothing to run."
                elif kind == outputs.RENAME:
                    route, commands = "Rename", f"# Rename {old} to {final}: nothing else changes."
                elif kind == outputs.NAMES:
                    existing = probe.probe(old, self.tool("ffprobe"))
                    route = "Names updated in place"
                    commands = quote(["mkvpropedit", *outputs.propedit_args(old, plan.expected, existing)])
                    if not outputs.same_place(old, final):
                        commands += f"\n# then rename it to {final.name}"
                elif plan.route == pipeline.ROUTE_REMUX:
                    route, commands = plan.route, plan.commands_text()
                else:
                    ctx = self.context()
                    kept = pipeline.plan_job(src.path, src.info, recipe, ctx.settings, ffmpeg=ctx.ffmpeg,
                                             find_model=ctx.find_model, engine_path=self.engine_path,
                                             name=given["name"], title=given["title"], drop=given["drop"],
                                             arrangement=given["tracks"], trim=given["trim"], reuse_from=old)
                    route, commands = kept.route, kept.commands_text()
                commands = f"# The output made before is kept ({why}).\n{commands}"
        return {"file": src.path.name, "route": route, "script": script, "commands": commands,
                "output": str(plan.output), "problems": [p.to_dict() for p in plan.problems]}

    def rename(self, kind: str, item_id: str, name: str, description: str | None = None) -> dict[str, Any]:
        """Rename one of the user's own recipes, VS filters, encoder profiles or models."""
        if kind == "recipe":
            recipes.store.rename(item_id, name, description)
            return {"recipes": self.recipe_list()}
        if kind == "filter":
            filters.store.rename(item_id, name, description)
            return self.filter_list()
        if kind == "profile":
            profiles.store.rename(item_id, name, description)
            return {"profiles": self.profile_list()}
        if kind == "model":
            models.rename(self.models_folder(), item_id, name, description)
            return self.list_models()
        raise SessionError(f"Amberkit cannot rename a {kind}.")

    def _timing_warning(self, src: project.SourceFile, uses_vs: bool, trim: list[int] | None) -> str:
        info = src.info
        if not info or not (uses_vs or (trim and trim != [0, info.frames - 1])):
            return ""
        variable = probe.variable_frame_rate(info, self.tool("ffprobe"))
        if variable is False:
            return ""
        reason = ("appears to have a variable frame rate" if variable else
                  "could not be checked for a variable frame rate")
        if uses_vs:
            risk = ("Video layers use a fixed frame rate, so audio or subtitles may go out of sync. "
                    "Use a copy with a constant frame rate to keep them in sync.")
        else:
            risk = ("Trim points use the average frame rate and may miss the frames you selected. "
                    "Clear the trim or use a copy with a constant frame rate.")
        return f"{src.path.name} {reason}. {risk}"

    def rerun(self, job_id: str, *, accept_timing: bool = False) -> dict[str, Any]:
        """Queue a finished, failed or canceled job again, with the recipe and names it had."""
        job = self.queue.job(job_id)
        if job.kind == "encode_benchmark" and job.bench:
            if job.state in ("queued", "running"):
                raise SessionError("That benchmark is already in the queue.")
            self.queue.add_encode_benchmark(job.bench, job.name)
            self.queue.changed()
            return {"queued": 1, "skipped": []}
        if job.kind != "video" or job.recipe is None or job.path is None:
            raise SessionError("Only file jobs can be run again. Engine builds and conversions are queued when needed.")
        if job.state in ("queued", "running"):
            raise SessionError("That job is already in the queue.")
        src = next((s for s in self.project.sources if s.path == job.path and not s.removed), None)
        if src is None:
            raise SessionError(f"{job.path.name} is not in the open project anymore. Open its folder again.")
        if not accept_timing and self.settings().get("prompts.variable_frame_rate") != "continue":
            warning = self._timing_warning(src, bool(pipeline.active_layers(job.recipe)), job.trim)
            if warning:
                return {"queued": 0, "skipped": [], "timingWarning": warning}
        names = {src.id: {"name": job.out_name, "title": job.out_title, "drop": job.drop, "trim": job.trim,
                          "tracks": job.tracks}}
        # It was asked for by name, so it runs again in full, and an output it wrote last time is replaced:
        # the way to remake an output that is up to date (new model weights, a changed filter file...).
        return self.start(batches=[{"sources": [src.id], "recipe": job.recipe, "names": names}],
                          existing="overwrite" if job.state == "done" else job.existing, force=True)

    def _earlier(self, src: project.SourceFile, plan: pipeline.Plan) -> tuple[str, str, Path, Path] | None:
        """An output made before for this file, and what can be kept of it (see core/outputs.py): (route,
        why, its path, where the result goes). Both the file's own last output and whatever is where this
        job writes are looked at, and the one needing less work is kept: the last output may be stale (the
        picture changed since), and the place this job writes may hold another file's output."""
        last = self._last_output(src)
        here = plan.output if plan.output.is_file() else None
        candidates = [p for p in (last, here) if p is not None]
        if last is not None and here is not None and outputs.same_place(last, here):
            candidates = [last]
        edit = self.mkvpropedit() is not None
        best = None
        for old in candidates:
            try:
                existing = probe.probe(old, self.tool("ffprobe"))
            except (probe.ProbeError, tools.ToolError, subprocess.TimeoutExpired):
                continue
            route, why, final = outputs.decide(plan.fingerprint, plan.expected, existing, old, plan.output,
                                               remux=plan.route == pipeline.ROUTE_REMUX,
                                               can_edit=edit and old.suffix.lower() == ".mkv")
            if best is None or outputs.RANK[route] < outputs.RANK[best[0]]:
                best = (route, why, old, final)
        return best

    def _last_output(self, src: project.SourceFile) -> Path | None:
        if not src.last_output:
            return None
        path = Path(src.last_output)
        if not path.is_absolute() and self.project.folder is not None:
            path = self.project.folder / path
        return path if path.is_file() and path.suffix.lower() in (".mkv", ".mp4") else None

    def _note_output(self, job: Any) -> None:
        """A file job wrote its output: remember it for the file, so renaming it later can keep its picture."""
        if not job.output or job.path is None:
            return
        src = next((s for s in self.project.sources if s.path == job.path), None)
        if src is None:
            return
        out = Path(job.output)
        if self.project.folder is not None:
            try:
                out = Path(os.path.relpath(out, self.project.folder))
            except ValueError:
                return  # another drive (Windows): not kept, since saved paths are never absolute (rule 10)
        src.last_output = out.as_posix()
        target = self._project_file()
        if target is not None and not self._save_blocked and self.project.folder is not None:
            try:
                self._write_project(target)
            except OSError:
                pass

    def check(self, source_ids: list[str] | None = None, recipe: dict | None = None, names: dict | None = None,
              *, batches: list[dict] | None = None) -> dict[str, Any]:
        """What starting these jobs involves, for the window to confirm: problems, existing outputs, engines.
        ``batches`` plans several groups at once, each with its own recipe."""
        runtime = self.runtime()
        plans = self._plans(self._batches(source_ids, recipe, names, batches))
        errors, warnings, existing, engines_needed = [], [], [], {}
        kept: list[dict[str, str]] = []
        in_place: list[str] = []
        timing_warnings: list[str] = []
        for src, plan, _, given in plans:
            problem = self._busy(src, plan)
            if problem:
                errors.append({"file": src.path.name, "message": problem})
                continue
            errors += [{"file": src.path.name, "message": p.message} for p in plan.errors]
            for p in plan.problems:
                if p.level == "warn" and p.message not in warnings:
                    warnings.append(p.message)
            if plan.route == pipeline.ROUTE_IN_PLACE:
                if not plan.errors:
                    in_place.append(src.path.name)
                continue
            earlier = self._earlier(src, plan)
            if earlier and earlier[0] != outputs.FULL:
                kept.append({"file": src.path.name, "output": earlier[2].name, "route": earlier[0], "why": earlier[1]})
                continue  # nothing to build or ask: the picture is kept
            if not plan.errors:
                warning = self._timing_warning(src, plan.route == pipeline.ROUTE_VS, given["trim"])
                if warning:
                    timing_warnings.append(warning)
            if plan.output.exists():
                existing.append(plan.output.name)
            for need in plan.engines:
                engines_needed[(need.model.name, need.width, need.height)] = (
                    f"{need.model.name} at {need.width}×{need.height}")
        if plans and any(p.route == pipeline.ROUTE_VS for _, p, _, _ in plans):
            for problem in runtime["problems"]:
                errors.insert(0, {"file": "", "message": problem})
        return {"jobs": len(plans), "errors": errors, "warnings": warnings, "existing": existing,
                "engines": list(engines_needed.values()), "kept": kept, "inPlace": in_place,
                "timingWarnings": timing_warnings}

    def start(self, source_ids: list[str] | None = None, recipe: dict | None = None, existing: str = "overwrite",
              names: dict | None = None, *, batches: list[dict] | None = None, force: bool = False) -> dict[str, Any]:
        """Queue jobs. Files with problems, or whose output exists when ``existing`` is "skip", are left out.
        ``force`` runs each job in full, keeping nothing of an output made before (Run again)."""
        if existing not in ("skip", "overwrite", "rename"):
            raise SessionError("Choose skip, overwrite or rename for outputs that already exist.")
        queued, skipped = 0, []

        def skip(why: str, level: str = "info") -> None:
            # Said in the window as it is, and in the log.
            skipped.append({"file": src.path.name, "why": why})
            self.queue.log(f"{src.path.name}: not started. {why}", level)

        for src, plan, recipe, given in self._plans(self._batches(source_ids, recipe, names, batches)):
            problem = self._busy(src, plan)
            if problem:
                skip(problem, "warn")
                continue
            if plan.errors:
                skip(plan.errors[0].message, "warn")
                continue
            earlier = None if plan.route == pipeline.ROUTE_IN_PLACE or force else self._earlier(src, plan)
            if earlier and earlier[0] == outputs.DONE:
                skip(f"Nothing changed: its output {earlier[2].name} is already up to date.")
                continue
            reuse = ({"from": str(earlier[2]), "route": earlier[0], "to": str(earlier[3])}
                     if earlier and earlier[0] != outputs.FULL else None)
            if reuse is None and plan.route != pipeline.ROUTE_IN_PLACE and plan.output.exists() and existing == "skip":
                skip(f"Its output {plan.output.name} already exists, and existing outputs are skipped.")
                continue
            depends = [] if reuse else [self.queue.add_engine(need) for need in plan.engines]
            # A kept output is replaced by its update; ``existing`` still holds if it must be made again.
            self.queue.add_video(src.id, src.path, src.info, recipe, plan.route, depends, existing,
                                 out_name=given["name"], out_title=given["title"], trim=given["trim"],
                                 target=plan.output, drop=given["drop"], tracks=plan.arrangement or given["tracks"],
                                 reuse=reuse)
            queued += 1
        self.queue.changed()
        return {"queued": queued, "skipped": skipped, "queue": self.queue.snapshot()}
