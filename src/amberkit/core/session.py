"""One running Amberkit: the open project, the models, the engines and the queue.

The server is a thin layer over this (rule 1): everything the window can do
goes through a ``Session``, so a command line can do it too.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from . import convert, engines, models, paths, pipeline, project, tools
from .models import Model
from .queue import Context, Queue, cleanup_jobs_dir
from .settings import SettingsStore

STATE_FILE = "state.json"


class SessionError(ValueError):
    pass


def _given(names: dict, source_id: str) -> dict:
    """The output name and title set for one file, ignoring anything malformed."""
    given = names.get(source_id)
    if not isinstance(given, dict):
        return {"name": "", "title": None, "drop": []}
    title = given.get("title")
    drop = given.get("drop")
    return {"name": str(given.get("name") or ""), "title": title if isinstance(title, str) else None,
            "drop": [str(d) for d in drop] if isinstance(drop, list) else []}


class Session:
    def __init__(self, store: SettingsStore, emit: Callable[[dict], None] = lambda e: None):
        self.store = store
        self._runtime: dict | None = None
        self._gpu: tuple[str, str] | None = None
        self._hashes: dict[tuple[str, float], str] = {}
        self._last_id = 0
        self.project = project.Project(name="", folder=None, recipe=self.new_recipe())
        self.queue = Queue(self.context, emit)
        cleanup_jobs_dir(self.jobs_dir())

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

    def context(self) -> Context:
        return Context(
            settings=self.settings(), ffmpeg=self.tool("ffmpeg"), ffprobe=self.tool("ffprobe"),
            find_model=lambda model_id: models.find(self.models_folder(), model_id),
            engine_path=self.engine_path, engine_cache=self.engine_cache(), jobs_dir=self.jobs_dir(),
            models_folder=self.models_folder(),
        )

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
        try:
            import vapoursynth as vs

            status["vapoursynth"] = f"R{vs.core.core_version.release_major}"
            if not hasattr(vs.core, "bs"):
                problems.append("The BestSource plugin for VapourSynth is missing. Run the setup script again.")
        except Exception:  # ImportError, or a broken install
            problems.append("VapourSynth is not installed. Run the setup script again (scripts/dev-setup).")
        try:
            status["tensorrt"] = engines.trt_version()
            status["gpu"] = self._gpu_and_trt()[0]
        except Exception as exc:
            problems.append(str(exc) if isinstance(exc, engines.EngineError)
                            else "TensorRT is not installed, so model layers cannot run. Run the setup script again.")
        self._runtime = status
        return status

    def _gpu_and_trt(self) -> tuple[str, str]:
        if self._gpu is None:
            self._gpu = (engines.gpu_name(), engines.trt_version())
        return self._gpu

    def engine_path(self, model: Model, width: int, height: int, precision: str) -> Path | None:
        gpu, trt = self._gpu_and_trt()
        return engines.find(self.engine_cache(), engines.EngineKey(self.model_hash(model), width, height, precision,
                                                                   gpu, trt), model)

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
                 # What a job would use now: this GPU, this TensorRT, the precision Settings ask for.
                 "usable": (e.get("gpu") == gpu and e.get("tensorrt") == trt and e["precision"] == want
                            and e.get("fp32_islands", engines.islands_for(m, want)) == engines.islands_for(m, want))}
                for e in built if e.get("model_sha256") == digest
            ]})
        return {"models": out, "problems": problems, "folder": str(self.models_folder())}

    def add_model(self, path: Path) -> dict[str, Any]:
        """Add an .onnx model, or queue converting .pth / .safetensors weights into one."""
        if convert.is_weights(path):
            if not path.is_file():
                raise SessionError(f"{path.name} is not there any more.")
            if not convert.available():
                raise SessionError("Converting weights needs PyTorch, which is not installed. Run the setup script "
                                   "again (it installs the convert extra).")
            job = self.queue.add_convert(path)
            self.queue.changed()
            return {"converting": job, **self.list_models()}
        model = models.add(self.models_folder(), path)
        return {"added": model.to_dict(), **self.list_models()}

    def build_engine(self, model_id: str, width: int, height: int) -> dict[str, Any]:
        """Queue an engine build by hand, ahead of any job needing it."""
        if not (16 <= width <= 8192 and 16 <= height <= 8192):
            raise SessionError("Choose a picture size between 16 and 8192 pixels.")
        model = models.find(self.models_folder(), model_id)
        values = self.settings()
        precision = "fp16" if model.graph_precision == "fp16" or values.get("models.precision") != "fp32" else "fp32"
        if self.engine_path(model, width, height, precision):
            return {"queued": False, "message": f"The engine for {model.name} at {width}×{height} is already built."}
        self.queue.add_engine(pipeline.EngineNeed(model, width, height, precision))
        self.queue.changed()
        return {"queued": True, "message": ""}

    def new_recipe(self) -> dict[str, Any]:
        values = self.settings()
        try:
            found = models.list_models(self.models_folder())[0]
        except Exception:  # no onnx package yet: start without a model
            found = []
        return project.new_recipe(model=found[0].id if found else "",
                                  encoder_profile=str(values.get("defaults.encoder_profile", "av1-10bit")))

    # ------------------------------------------------------------ project

    def open_last(self) -> None:
        if self.settings().get("general.on_start") != "last":
            return
        last = self._state().get("last_folder")
        if last and Path(last).is_dir():
            try:
                self.open_folder(Path(last))
            except (OSError, tools.ToolError):
                pass

    def open_folder(self, folder: Path) -> dict[str, Any]:
        # Number files after every file seen so far: queued jobs keep pointing at the right source.
        start = max([self._last_id, *(int(s.id[1:]) for s in self.project.sources)]) + 1
        self.project = project.open_folder(folder, self.tool("ffprobe"), self.new_recipe(), start)
        self._last_id = max((int(s.id[1:]) for s in self.project.sources), default=start - 1)
        self._save_state(last_folder=str(folder))
        n = len(self.project.sources)
        self.queue.log(f"Opened {folder.name}: {n} video{'s' if n != 1 else ''}.")
        for s in self.project.sources:
            if s.problem:
                self.queue.log(s.problem, "warn")
        return self.project.to_dict()

    def add_files(self, files: list[Path]) -> dict[str, Any]:
        before = len(self.project.sources)
        if not self.project.name:
            self.project.name = "Loose files"
        project.add_files(self.project, files, self.tool("ffprobe"))
        self._last_id = max([self._last_id, *(int(s.id[1:]) for s in self.project.sources)])
        added = len(self.project.sources) - before
        self.queue.log(f"Added {added} file{'s' if added != 1 else ''}.")
        return self.project.to_dict()

    # ------------------------------------------------------------ jobs

    def _plans(self, source_ids: list[str], recipe: dict,
               names: dict | None = None) -> list[tuple[project.SourceFile, pipeline.Plan]]:
        """Plan each file. ``names`` maps a source id to {"name": …, "title": …, "drop": [track ids]}
        the user set for it in Tracks & names."""
        ctx = self.context()
        names = names or {}
        out = []
        for sid in source_ids:
            try:
                src = self.project.find(sid)
            except KeyError:
                raise SessionError("That file is no longer in the project. Open the folder again.") from None
            if src.info is None:
                continue
            given = _given(names, sid)
            out.append((src, pipeline.plan_job(src.path, src.info, recipe, ctx.settings, ffmpeg=ctx.ffmpeg,
                                               find_model=ctx.find_model, engine_path=self.engine_path,
                                               name=given["name"], title=given["title"],
                                               drop=given["drop"])))
        # Two files must never write the same output.
        seen: dict[Path, str] = {}
        for src, plan in out:
            other = seen.setdefault(plan.output, src.path.name)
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

    def check(self, source_ids: list[str], recipe: dict, names: dict | None = None) -> dict[str, Any]:
        """What starting these jobs involves, for the window to confirm: problems, existing outputs, engines."""
        runtime = self.runtime()
        plans = self._plans(source_ids, recipe, names)
        errors, warnings, existing, engines_needed = [], [], [], {}
        for src, plan in plans:
            problem = self._busy(src, plan)
            if problem:
                errors.append({"file": src.path.name, "message": problem})
                continue
            errors += [{"file": src.path.name, "message": p.message} for p in plan.errors]
            for p in plan.problems:
                if p.level == "warn" and p.message not in warnings:
                    warnings.append(p.message)
            if plan.output.exists():
                existing.append(plan.output.name)
            for need in plan.engines:
                engines_needed[(need.model.name, need.width, need.height)] = (
                    f"{need.model.name} at {need.width}×{need.height}")
        if plans and any(p.route == pipeline.ROUTE_VS for _, p in plans):
            for problem in runtime["problems"]:
                errors.insert(0, {"file": "", "message": problem})
        return {"jobs": len(plans), "errors": errors, "warnings": warnings, "existing": existing,
                "engines": list(engines_needed.values())}

    def start(self, source_ids: list[str], recipe: dict, existing: str = "overwrite",
              names: dict | None = None) -> dict[str, Any]:
        """Queue jobs. Files with problems, or whose output exists when ``existing`` is "skip", are left out."""
        if existing not in ("skip", "overwrite", "rename"):
            raise SessionError("Choose skip, overwrite or rename for outputs that already exist.")
        queued, skipped = 0, []
        names = names or {}
        for src, plan in self._plans(source_ids, recipe, names):
            problem = self._busy(src, plan)
            if problem:
                skipped.append(src.path.name)
                self.queue.log(f"{src.path.name}: not queued. {problem}", "warn")
                continue
            if plan.errors:
                skipped.append(src.path.name)
                self.queue.log(f"{src.path.name}: not queued. {plan.errors[0].message}", "warn")
                continue
            if plan.output.exists() and existing == "skip":
                skipped.append(src.path.name)
                self.queue.log(f"{src.path.name}: skipped, its output already exists.")
                continue
            depends = [self.queue.add_engine(need) for need in plan.engines]
            given = _given(names, src.id)
            self.queue.add_video(src.id, src.path, src.info, recipe, plan.route, depends, existing,
                                 out_name=given["name"], out_title=given["title"],
                                 target=plan.output, drop=given["drop"])
            queued += 1
        self.queue.changed()
        return {"queued": queued, "skipped": skipped, "queue": self.queue.snapshot()}
