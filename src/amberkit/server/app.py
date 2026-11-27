from __future__ import annotations

import asyncio
import secrets
from pathlib import Path
from typing import Any, Protocol

from fastapi import Body, FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .. import __version__
from ..core import demo, encode, paths, themes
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

    def reveal(self, path: Path) -> None: ...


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
    demo_ticks: bool = True,
) -> FastAPI:
    app = FastAPI(title="Amberkit", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    store = store or SettingsStore()
    web_dir = web_dir or default_web_dir()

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
            "project": demo.demo_project(),
            "encoders": list(encode.encoders()),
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

    @app.post("/api/shell/pick-folder")
    def pick_folder(title: str = Body("Choose a folder", embed=True), start: str = Body("", embed=True)) -> dict:
        if shell is None:
            raise HTTPException(501, "Folder pickers need the Amberkit window. Browser mode cannot open them.")
        return {"path": shell.pick_folder(title, start)}

    @app.post("/api/shell/reveal")
    def reveal(target: str = Body(..., embed=True)) -> dict:
        targets = {"themes": paths.user_themes_dir(), "settings": store.directory}
        if target not in targets:
            raise HTTPException(400, f"Unknown folder {target!r}.")
        folder = targets[target]
        folder.mkdir(parents=True, exist_ok=True)
        if shell is None:
            return {"opened": False, "path": str(folder)}
        shell.reveal(folder)
        return {"opened": True, "path": str(folder)}

    @app.websocket("/ws")
    async def events(ws: WebSocket):
        if not _host_ok(ws.headers.get("host")) or not token_ok(ws.query_params.get("token")):
            await ws.close(code=4401)
            return
        await ws.accept()
        await ws.send_json({"type": "hello", "version": __version__})

        async def ticker() -> None:
            # Milestone 0: a placeholder job creeps forward so the progress
            # channel is exercised end to end. Real jobs replace this in M1.
            progress = 61.0
            while True:
                await asyncio.sleep(1.0)
                progress = 61.0 if progress >= 99.5 else progress + 0.25
                await ws.send_json({"type": "progress", "job": "q2", "source": "s2", "progress": round(progress, 2)})

        async def listener() -> None:
            # Notices a closed connection right away, not on the next send.
            while (await ws.receive())["type"] != "websocket.disconnect":
                pass

        tasks = [asyncio.create_task(listener())]
        if demo_ticks:
            tasks.append(asyncio.create_task(ticker()))
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    if (web_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=web_dir, html=True), name="web")
    else:
        @app.get("/", response_class=HTMLResponse)
        def not_built() -> str:
            return NOT_BUILT

    return app
