from __future__ import annotations

import asyncio
import json
import secrets
from pathlib import Path
from typing import Any, Protocol

from fastapi import Body, FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .. import __version__
from ..core import audio, encode, filters, paths, probe, profiles, recipes, themes, tools
from ..core.catalog import CatalogError
from ..core.models import ModelError
from ..core.preview import save_clipboard_png
from ..core.session import ScriptError, Session, SessionError
from ..core.settings import SettingsError, SettingsStore

TOKEN_HEADER = "x-amberkit-token"
ALLOWED_HOSTS = {"127.0.0.1", "localhost"}

NOT_BUILT = """<!doctype html><meta charset="utf-8"><title>Amberkit</title>
<body style="background:#161616;color:#f0eee9;font:14px sans-serif;padding:40px">
<h2>The interface has not been built yet</h2>
<p>Run <code>npm run build</code> in the <code>frontend</code> folder, or use the
development setup script. See docs/developer/setup.md.</p>"""


class ShellHooks(Protocol):
    """What the desktop window offers the web UI. Absent in browser mode."""

    def pick_folder(self, title: str, start: str) -> str | None: ...

    def pick_files(self, title: str, start: str, filter: str) -> list[str]: ...

    def save_shortcuts(self, text: str) -> str | None: ...

    def reveal(self, path: Path) -> None: ...

    def copy_image(self, data: bytes, path: Path) -> None: ...

    def notify(self, title: str, text: str) -> None: ...

    def quit(self) -> None: ...


class Broadcaster:
    """Sends core events to every open WebSocket, from any thread."""

    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self.queues: set[asyncio.Queue] = set()

    def emit(self, event: dict) -> None:
        loop = self.loop
        if loop is None or loop.is_closed():
            return
        for q in list(self.queues):
            loop.call_soon_threadsafe(q.put_nowait, event)


def default_web_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "web"


def _host_ok(host_header: str | None) -> bool:
    if not host_header:
        return False
    host = host_header.rsplit(":", 1)[0] if not host_header.startswith("[") else host_header
    return host in ALLOWED_HOSTS


def create_app(
    token: str,
    *,
    web_dir: Path | None = None,
    shell: ShellHooks | None = None,
    store: SettingsStore | None = None,
    session: Session | None = None,
) -> FastAPI:
    app = FastAPI(title="Amberkit", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    store = store or SettingsStore()
    web_dir = web_dir or default_web_dir()
    events = Broadcaster()
    session = session or Session(store, events.emit)
    session.queue._emit = events.emit
    if shell is not None:
        session.notify = lambda title, text: shell.notify(title, text)
    session.open_last()

    def plain(fn, *args):
        """Run a core call, turning its plain-language errors into 400 answers."""
        try:
            return fn(*args)
        except (SessionError, ModelError, CatalogError, tools.ToolError, FileNotFoundError, ValueError) as exc:
            raise HTTPException(400, str(exc)) from exc
        except KeyError:
            # A job or file id the window still shows but the core no longer has: send the real queue.
            session.queue.changed()
            raise HTTPException(404, "That item is no longer there. The list has been refreshed.") from None

    def token_ok(value: str | None) -> bool:
        # Compare bytes: compare_digest raises on non-ASCII str, which would be a 500.
        return value is not None and secrets.compare_digest(value.encode(), token.encode())

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # Refuse requests that do not address us by a loopback name: this blocks
        # DNS-rebinding pages from reaching the API through the browser.
        if not _host_ok(request.headers.get("host")):
            return JSONResponse({"detail": "Unknown host."}, status_code=403)
        if request.url.path.startswith("/api/") and not token_ok(request.headers.get(TOKEN_HEADER)):
            return JSONResponse({"detail": "Missing or wrong session token."}, status_code=401)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    def theme_payload() -> dict:
        found, problems = themes.list_themes()
        return {"themes": [t.to_dict() for t in found], "problems": problems}

    @app.get("/api/bootstrap")
    def bootstrap() -> dict[str, Any]:
        return {
            "version": __version__,
            "themes": theme_payload(),
            "schema": store.schema.to_dict(),
            "settings": {"values": store.values(), "problems": store.problems},
            "project": session.project_dict(),
            "profiles": session.profile_list(),
            "filters": session.filter_list(),
            "queue": session.queue.snapshot(),
            "queuePaused": session.queue.paused,
            "log": session.queue.log_lines(),
            "models": session.list_models(),
            "encoders": list(encode.encoders()),
            "audio": audio.window_data(),
            "languages": probe.language_list(),
            "shell": {"native": shell is not None},
            "paths": {"themes": str(paths.user_themes_dir()), "settings": str(store.path)},
        }

    @app.get("/api/themes")
    def get_themes() -> dict:
        return theme_payload()

    @app.post("/api/themes/new")
    def new_theme(base: str = Body(..., embed=True)) -> dict:
        try:
            theme = themes.create_copy(base)
        except themes.ThemeError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"created": theme.to_dict(), "path": str(paths.user_themes_dir() / f"{theme.id}.toml"), **theme_payload()}

    @app.post("/api/encode/simple")
    def encode_simple(settings: dict[str, Any] = Body(..., embed=True)) -> dict:
        """FFmpeg video arguments and card text for Simple-mode encode settings."""
        try:
            args = encode.simple_args(settings)
            title, detail = encode.summary(settings)
        except encode.EncodeError as exc:
            return {"ok": False, "problems": [encode.Problem("", str(exc)).to_dict()]}
        return {"ok": True, "args": args, "text": " ".join(args), "title": title, "summary": detail, "problems": []}

    @app.post("/api/encode/check")
    def encode_check(args: str = Body(..., embed=True)) -> dict:
        """Problems with Advanced-mode FFmpeg video arguments."""
        problems = [p.to_dict() for p in encode.check_video_args(args)]
        return {"ok": not any(p["level"] == "error" for p in problems), "problems": problems}

    @app.post("/api/audio/check")
    def audio_check(args: str = Body(..., embed=True)) -> dict:
        """Problems with an audio track's Advanced FFmpeg arguments."""
        problems = [p.to_dict() for p in audio.check_args(args)]
        return {"ok": not any(p["level"] == "error" for p in problems), "problems": problems}

    @app.put("/api/settings")
    def put_settings(changes: dict[str, Any] = Body(..., embed=True)) -> dict:
        try:
            return {"values": store.update(changes)}
        except SettingsError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/settings/reset")
    def reset_settings(category: str = Body(..., embed=True)) -> dict:
        try:
            return {"values": store.reset(category)}
        except SettingsError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/shortcuts/preview")
    def preview_shortcuts(text: str = Body(..., embed=True)) -> dict:
        return {"changes": plain(store.preview_shortcuts, text)}

    @app.post("/api/shortcuts/export")
    def export_shortcuts() -> dict:
        text = store.export_shortcuts()
        if shell is None:
            return {"text": text}
        return {"path": plain(shell.save_shortcuts, text)}

    @app.post("/api/shell/pick-folder")
    def pick_folder(title: str = Body("Choose a folder", embed=True), start: str = Body("", embed=True)) -> dict:
        if shell is None:
            raise HTTPException(501, "Folder pickers need the Amberkit window. Browser mode cannot open them.")
        return {"path": shell.pick_folder(title, start)}

    @app.post("/api/shell/pick-files")
    def pick_files(title: str = Body("Choose files", embed=True), start: str = Body("", embed=True),
                   kind: str = Body("videos", embed=True)) -> dict:
        if shell is None:
            raise HTTPException(501, "File pickers need the Amberkit window. Browser mode cannot open them.")
        filters = {"videos": "Videos (*.mkv *.mp4 *.m4v *.mov *.avi *.webm *.ts *.m2ts);;All files (*)",
                   "models": "Models (*.onnx *.pth *.pt *.safetensors *.ckpt);;All files (*)",
                   "toml": "Amberkit files (*.toml);;All files (*)"}
        return {"paths": shell.pick_files(title, start, filters.get(kind, "All files (*)"))}

    @app.post("/api/shell/reveal")
    def reveal(target: str = Body(..., embed=True)) -> dict:
        targets = {"themes": paths.user_themes_dir(), "settings": store.directory, "models": session.models_folder(),
                   "engines": session.engine_cache(), "recipes": recipes.store.user_dir,
                   "filters": filters.store.user_dir,
                   "profiles": profiles.store.user_dir}
        if target not in targets:
            raise HTTPException(400, f"Unknown folder {target!r}.")
        folder = targets[target]
        folder.mkdir(parents=True, exist_ok=True)
        if shell is None:
            return {"opened": False, "path": str(folder)}
        shell.reveal(folder)
        return {"opened": True, "path": str(folder)}

    @app.post("/api/shell/quit")
    def quit_app(stop_running: bool = Body(False, embed=True, alias="stopRunning")) -> dict:
        """The window finished saving. Check again in case a job started during the save."""
        if shell is None:
            raise HTTPException(501, "Only the Amberkit window can be closed this way.")
        if not stop_running and any(job["state"] == "running" for job in session.queue.snapshot()):
            return {"closing": False}
        shell.quit()
        return {"closing": True}

    @app.post("/api/shell/copy-image")
    async def copy_image(request: Request, name: str = "frame") -> dict:
        """Put a lossless PNG frame on the native clipboard, both as an image and as a file."""
        if shell is None:
            raise HTTPException(501, "Copying a frame as a file needs the Amberkit window.")
        data = await request.body()

        def _do() -> Path:
            saved = save_clipboard_png(data, name)
            shell.copy_image(data, saved)
            return saved

        try:
            saved = await asyncio.to_thread(_do)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(500, str(exc)) from exc
        return {"copied": True, "path": str(saved)}

    @app.post("/api/shell/show-file")
    def show_file(path: str = Body(..., embed=True)) -> dict:
        """Open the folder holding a finished output, a file in the project, or a model. Nothing else."""
        outputs = {j["output"] for j in session.queue.snapshot() if j["output"]}
        sources = {str(s.path) for s in session.project.sources}
        if path not in outputs and path not in sources and path not in session.model_paths():
            raise HTTPException(400, "Amberkit only opens folders of outputs it wrote, of files in the project and "
                                     "of models.")
        folder = Path(path).parent
        if shell is None:
            return {"opened": False, "path": str(folder)}
        shell.reveal(folder)
        return {"opened": True, "path": str(folder)}

    # ---------------------------------------------------------------- project, models, queue

    @app.post("/api/project/open")
    def open_project(folder: str = Body(..., embed=True)) -> dict:
        return {"project": plain(session.open_folder, Path(folder)), "log": session.queue.log_lines()}

    @app.post("/api/project/add")
    def add_files(files: list[str] = Body(..., embed=True)) -> dict:
        return {"project": plain(session.add_files, [Path(f) for f in files]), "log": session.queue.log_lines()}

    @app.post("/api/project/remove")
    def remove_sources(sources: list[str] = Body(..., embed=True)) -> dict:
        return session.remove_sources(sources)

    @app.get("/api/catalog")
    def model_catalog() -> dict:
        return plain(session.catalog)

    @app.post("/api/catalog/download")
    def catalog_download(model: str = Body(..., embed=True), sha256: str = Body("", embed=True),
                         licence: str = Body("", embed=True)) -> dict:
        return plain(session.download_model, model, sha256, licence)

    @app.post("/api/titles/search")
    def title_search(query: str = Body(..., embed=True)) -> dict:
        return plain(session.title_search, query)

    @app.post("/api/titles/episodes")
    def title_episodes(show: str = Body(..., embed=True), seasons: list[int] = Body([], embed=True),
                       group: str = Body("", embed=True)) -> dict:
        return plain(session.title_episodes, show, seasons, group)

    @app.post("/api/titles/orders")
    def title_orders(show: str = Body(..., embed=True)) -> dict:
        return plain(session.title_orders, show)

    @app.get("/api/titles/key")
    def title_key_state() -> dict:
        return session.title_key()

    @app.post("/api/titles/key")
    def title_key_set(key: str = Body(..., embed=True)) -> dict:
        return plain(session.title_key, key)

    @app.get("/api/project/starts")
    def track_starts() -> dict:
        """Where each layout's files start in Tracks under the current settings (after a change to
        Settings > Tracks)."""
        shown = session.project_dict()
        start = {l["id"]: l["start"] for l in shown["layouts"]}
        # By file: layout ids are numbered afresh each time, so they may not match the window's.
        return {"sources": {s["id"]: start.get(s["layout"], []) for s in shown["sources"]},
                "preferred": shown["preferred"]}

    @app.post("/api/project/save")
    def save_project(groups: list[dict[str, Any]] = Body(..., embed=True),
                     files: dict[str, Any] = Body(..., embed=True)) -> dict:
        return plain(session.save_project, groups, files)

    # ---------------------------------------------------------------- recipes and encoder profiles

    @app.get("/api/recipes")
    def get_recipes() -> dict:
        return {"recipes": session.recipe_list()}

    @app.post("/api/recipes/load")
    def load_recipe(id: str = Body(..., embed=True)) -> dict:
        return {"recipe": plain(session.load_recipe, id)}

    @app.post("/api/recipes/save")
    def save_recipe(recipe: dict[str, Any] = Body(..., embed=True), name: str = Body(..., embed=True),
                    overwrite: bool = Body(False, embed=True), id: str = Body("", embed=True)) -> dict:
        return plain(session.save_recipe, recipe, name, overwrite, id)

    @app.post("/api/recipes/delete")
    def delete_recipe(id: str = Body(..., embed=True)) -> dict:
        return plain(session.delete_recipe, id)

    @app.post("/api/recipes/import")
    def import_recipe(path: str = Body(..., embed=True)) -> dict:
        return plain(session.import_recipe, Path(path))

    @app.get("/api/filters")
    def get_filters() -> dict:
        return session.filter_list()

    @app.post("/api/filters/save")
    def save_filter(layer: dict[str, Any] = Body(..., embed=True), name: str = Body(..., embed=True),
                    category: str = Body("", embed=True), description: str = Body("", embed=True),
                    overwrite: str = Body("", embed=True)) -> dict:
        return plain(session.save_filter, layer, name, category, description, overwrite)

    @app.post("/api/filters/delete")
    def delete_filter(id: str = Body(..., embed=True)) -> dict:
        return plain(session.delete_filter, id)

    @app.post("/api/filters/import")
    def import_filter(path: str = Body(..., embed=True)) -> dict:
        return plain(session.import_filter, Path(path))

    @app.post("/api/filters/test")
    def test_filter(source: str = Body(..., embed=True), recipe: dict[str, Any] = Body(..., embed=True),
                    layer: str = Body(..., embed=True)) -> dict:
        try:
            return {"ok": True, **session.test_layer(source, recipe, layer)}
        except ScriptError as exc:
            # A mistake in the script is an answer, not a failure of the request.
            return {"ok": False, "message": str(exc), "layer": exc.layer, "line": exc.layer_line}
        except (SessionError, tools.ToolError, OSError, ValueError) as exc:
            # So is anything else that stopped the test (no file, FFmpeg could not cut it, a timeout).
            return {"ok": False, "message": str(exc), "layer": "", "line": 0}

    @app.post("/api/filters/trust")
    def trust_script(code: str = Body(..., embed=True)) -> dict:
        return session.trust_script(code)

    @app.post("/api/preview/frame")
    def preview_frame(source: str = Body(..., embed=True), frame: int = Body(0, embed=True),
                      recipe: dict[str, Any] = Body(..., embed=True),
                      encode: bool = Body(False, embed=True)) -> Response:
        """One preview frame: the pictures as plain RGB bytes one after another, and what they are in the
        X-Amberkit-Preview header (JSON). 204 when a newer request overtook this one."""
        ticket = session.preview_worker.ticket()
        try:
            got = session.preview_frame(source, frame, recipe, ticket, encode)
        except (SessionError, tools.ToolError, OSError, ValueError) as exc:
            raise HTTPException(400, str(exc)) from exc
        if got is None:
            return Response(status_code=204)
        parts, meta, offset = [], [], 0
        for name, pic in got["frames"].items():
            meta.append({"name": name, "width": pic["width"], "height": pic["height"], "offset": offset,
                         "length": len(pic["data"])})
            parts.append(pic["data"])
            offset += len(pic["data"])
        header = {k: v for k, v in got.items() if k != "frames"} | {"pictures": meta}
        return Response(content=b"".join(parts), media_type="application/octet-stream",
                        headers={"X-Amberkit-Preview": json.dumps(header, ensure_ascii=True),
                                 "Cache-Control": "no-store"})

    @app.post("/api/queue/update-filter")
    def update_queued_filter(filter: str = Body(..., embed=True)) -> dict:
        return plain(session.update_queued_filter, filter)

    @app.get("/api/profiles")
    def get_profiles() -> dict:
        return {"profiles": session.profile_list()}

    @app.post("/api/profiles/save")
    def save_profile(encode: dict[str, Any] = Body(..., embed=True), name: str = Body(..., embed=True),
                     description: str = Body("", embed=True), overwrite: bool = Body(False, embed=True)) -> dict:
        return plain(session.save_profile, encode, name, description, overwrite)

    @app.post("/api/profiles/delete")
    def delete_profile(id: str = Body(..., embed=True)) -> dict:
        return plain(session.delete_profile, id)

    @app.post("/api/profiles/import")
    def import_profile(path: str = Body(..., embed=True)) -> dict:
        return plain(session.import_profile, Path(path))

    @app.get("/api/models")
    def get_models() -> dict:
        return session.list_models()

    @app.post("/api/models/add")
    def add_model(path: str = Body(..., embed=True)) -> dict:
        return plain(session.add_model, Path(path))

    @app.post("/api/models/engine")
    def build_engine(model: str = Body(..., embed=True), width: int = Body(..., embed=True),
                     height: int = Body(..., embed=True), dynamic: bool = Body(False, embed=True)) -> dict:
        return plain(session.build_engine, model, width, height, dynamic)

    @app.post("/api/models/benchmark")
    def benchmark_model(model: str = Body(..., embed=True), width: int = Body(..., embed=True),
                        height: int = Body(..., embed=True)) -> dict:
        return plain(session.benchmark, model, width, height)

    @app.post("/api/encode/benchmark/info")
    def encode_benchmark_info(source: str = Body(..., embed=True),
                              recipe: dict[str, Any] = Body(..., embed=True)) -> dict:
        return plain(session.encode_benchmark_info, source, recipe)

    @app.post("/api/encode/benchmark")
    def benchmark_encode(source: str = Body(..., embed=True), recipe: dict[str, Any] = Body(..., embed=True)) -> dict:
        return plain(session.benchmark_encode, source, recipe)

    @app.post("/api/models/delete")
    def delete_model(model: str = Body(..., embed=True)) -> dict:
        return plain(session.delete_model, model)

    @app.post("/api/models/delete-engines")
    def delete_engines(model: str = Body(..., embed=True)) -> dict:
        return plain(session.delete_engines, model)

    @app.get("/api/engines")
    def engine_cache() -> dict:
        return session.engine_cache_size()

    @app.post("/api/engines/clear")
    def clear_engines() -> dict:
        return plain(session.clear_engines)

    @app.get("/api/runtime")
    def runtime(refresh: bool = False) -> dict:
        return session.runtime(refresh)

    # One group: sources + recipe (+ names). Several groups, each with its own recipe: batches.
    @app.post("/api/queue/check")
    def check(sources: list[str] = Body([], embed=True), recipe: dict[str, Any] = Body({}, embed=True),
              names: dict[str, Any] = Body({}, embed=True),
              batches: list[dict[str, Any]] | None = Body(None, embed=True)) -> dict:
        return plain(lambda: session.check(sources, recipe, names, batches=batches))

    @app.post("/api/queue/start")
    def start(sources: list[str] = Body([], embed=True), recipe: dict[str, Any] = Body({}, embed=True),
              existing: str = Body("overwrite", embed=True), names: dict[str, Any] = Body({}, embed=True),
              batches: list[dict[str, Any]] | None = Body(None, embed=True)) -> dict:
        return plain(lambda: session.start(sources, recipe, existing, names, batches=batches))

    @app.post("/api/queue/preview")
    def preview(source: str = Body(..., embed=True), recipe: dict[str, Any] = Body(..., embed=True),
                names: dict[str, Any] = Body({}, embed=True)) -> dict:
        return plain(session.preview, source, recipe, names)

    @app.get("/api/library/groups/{tab}")
    def library_groups(tab: str) -> list[dict]:
        return plain(session.library_groups.layout, tab)

    @app.post("/api/library/groups/{tab}")
    def change_library_groups(tab: str, change: dict = Body(...)) -> list[dict]:
        return plain(session.library_groups.layout, tab, change)

    @app.post("/api/library/rename")
    def rename(kind: str = Body(..., embed=True), id: str = Body(..., embed=True), name: str = Body(..., embed=True),
               description: str | None = Body(None, embed=True)) -> dict:
        return plain(session.rename, kind, id, name, description)

    @app.post("/api/queue/pause")
    def pause_queue(paused: bool = Body(..., embed=True)) -> dict:
        session.queue.pause(paused)
        return {"paused": session.queue.paused}

    @app.post("/api/queue/when-done/cancel")
    def cancel_when_done() -> dict:
        """Stop the countdown to sleep or shut down (Settings > General > When the queue finishes)."""
        session.when_done.cancel()
        return session.when_done.state()

    @app.post("/api/queue/rerun")
    def rerun(job: str = Body(..., embed=True), accept_timing: bool = Body(False, alias="acceptTiming")) -> dict:
        return plain(lambda: session.rerun(job, accept_timing=accept_timing))

    @app.post("/api/queue/move")
    def move_job(job: str = Body(..., embed=True), anchor: str = Body(..., embed=True),
                 after: bool = Body(False, embed=True)) -> dict:
        plain(session.queue.move, job, anchor, after)
        return {"queue": session.queue.snapshot()}

    @app.post("/api/queue/cancel")
    def cancel(job: str = Body(..., embed=True)) -> dict:
        plain(session.queue.cancel, job)
        return {"queue": session.queue.snapshot()}

    @app.post("/api/queue/remove")
    def remove(job: str = Body(..., embed=True)) -> dict:
        plain(session.queue.remove, job)
        return {"queue": session.queue.snapshot()}

    @app.post("/api/queue/clear")
    def clear() -> dict:
        session.queue.clear_finished()
        return {"queue": session.queue.snapshot()}

    @app.get("/api/queue/{job}")
    def job_details(job: str) -> dict:
        try:
            return session.queue.details(job)
        except KeyError:
            raise HTTPException(404, "There is no such job.") from None

    @app.websocket("/ws")
    async def ws_events(ws: WebSocket):
        if not _host_ok(ws.headers.get("host")) or not token_ok(ws.query_params.get("token")):
            await ws.close(code=4401)
            return
        await ws.accept()
        events.loop = asyncio.get_running_loop()
        inbox: asyncio.Queue = asyncio.Queue()
        events.queues.add(inbox)
        await ws.send_json({"type": "hello", "version": __version__})
        # The queue as it is now: events sent while the window was connecting, or while a dropped
        # connection was coming back, would otherwise be missed.
        await ws.send_json({"type": "queue", "queue": session.queue.snapshot(), "paused": session.queue.paused})
        # A countdown to sleep or shut down that is running, so a reloaded window still shows its Cancel.
        await ws.send_json(session.when_done.state())

        async def sender() -> None:
            while True:
                await ws.send_json(await inbox.get())

        async def listener() -> None:
            # Notices a closed connection right away, not on the next send.
            while (await ws.receive())["type"] != "websocket.disconnect":
                pass

        tasks = [asyncio.create_task(listener()), asyncio.create_task(sender())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            events.queues.discard(inbox)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    app.state.session = session
    if (web_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=web_dir, html=True), name="web")
    else:
        @app.get("/", response_class=HTMLResponse)
        def not_built() -> str:
            return NOT_BUILT

    return app
