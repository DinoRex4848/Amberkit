# Architecture overview

Amberkit is a Python program with a web interface. A Qt window shows the interface; a small server on the same computer connects the interface to the Python core.

```
┌──────────────── Amberkit window (PySide6) ────────────────┐
│  QWebEngineView                                           │
│  ┌─────────────────────────────────────────────────────┐  │
│  │ Web UI (React + TypeScript, built by Vite)          │  │
│  └──────────────┬───────────────────────▲──────────────┘  │
│                 │ HTTP: commands         │ WebSocket:      │
│                 │ (settings, pickers…)   │ progress        │
└─────────────────┼────────────────────────┼─────────────────┘
                  ▼                        │
        ┌────────────────── Loopback server (FastAPI) ─┐
        │ 127.0.0.1 only · session token · host check  │
        └───────────────┬──────────────────────────────┘
                        ▼
        ┌────────────────── Core (no UI code) ─────────┐
        │ settings · themes · paths · (later: recipes,  │
        │ jobs, queue, VapourSynth, FFmpeg, models)     │
        └───────────────┬──────────────────────────────┘
                        ▼
        Data files: themes, settings schema, shortcuts, prompts
```

## The pieces

### Core: `src/amberkit/core`

Everything Amberkit actually does lives here, and none of it knows a window exists (rule 1). A test fails if anything in `core` imports Qt, FastAPI, Uvicorn or the server and shell packages.

So far:

| Module | Does |
| --- | --- |
| `paths.py` | Where files go: per-user config and data folders from `platformdirs`. `AMBERKIT_HOME` redirects everything to one folder (tests now, portable mode later). |
| `themes.py` | Loads theme files from the package and the user's themes folder, checks every token is present and is a colour. Files may be UTF-8 with or without a byte-order mark; a broken file is skipped with a message, never a crash. |
| `settings.py` | Loads the settings schema, reads and writes the user's `settings.toml`, validates every value. A change is kept only if the file was written. |
| `encode.py` | The Encode part: turns Simple-mode choices into FFmpeg video arguments, and checks Advanced-mode arguments for options that touch other streams, inputs or outputs. The check is a blocklist of the usual mistakes, not a guarantee; see [follow-ups](follow-ups.md). |
| `demo.py` | The placeholder project the shell shows in milestone 0. Each milestone replaces part of it. |

### Data files: `src/amberkit/data`

Rule 6: things a user might add or change are data, not code.

| File | Holds |
| --- | --- |
| `themes/*.toml` | One file per colour theme |
| `settings.toml` | Every setting: category, label, kind, options, default, help text, whether it is wired yet |
| `shortcuts.toml` | Every keyboard shortcut |
| `encoders.toml` | The video encoders offered in Simple mode and how their options are written |
| `prompts.toml` | Every question the app can ask about the user's work (rule 16) |

The Settings window is drawn entirely from `settings.toml`, `shortcuts.toml` and `prompts.toml`. Adding a setting means adding an entry there; the interface needs no change unless the setting is a new kind.

### Server: `src/amberkit/server`

A FastAPI app (`app.py`), run by Uvicorn in a background thread (`runner.py`).

- **Loopback only.** It binds to `127.0.0.1`, on a free port picked at start.
- **Session token.** A random token is made at start and handed to the page in its first URL. Every `/api/` call must send it in the `X-Amberkit-Token` header, and the WebSocket in its query. Other programs on the computer, and web pages in a browser, cannot drive Amberkit without it.
- **Host check.** Requests must address the server as `127.0.0.1` or `localhost`. This blocks DNS-rebinding attacks from web pages.
- **Static files.** It serves the built interface from `src/amberkit/web/`.

| Endpoint | Purpose |
| --- | --- |
| `GET /api/bootstrap` | Everything the interface needs at start: themes, settings schema and values, project, whether it runs in the window |
| `GET /api/themes` | Themes again, re-read from disk (Settings calls it each time it opens) |
| `POST /api/themes/new` | Copy a theme into the user's themes folder: `{"base": "amber"}` |
| `POST /api/encode/simple` | FFmpeg video arguments and card text for Simple-mode settings |
| `POST /api/encode/check` | Problems with Advanced-mode FFmpeg video arguments |
| `PUT /api/settings` | Change settings: `{"changes": {"appearance.theme": "dino"}}` |
| `POST /api/settings/reset` | Reset one category to defaults |
| `POST /api/shell/pick-folder` | Native folder picker (window only) |
| `POST /api/shell/reveal` | Open the themes or settings folder in the file manager |
| `WS /ws` | Progress events. In milestone 0 a placeholder job ticks forward to prove the channel. |

### Window: `src/amberkit/shell`

A `QMainWindow` holding a `QWebEngineView`. It starts the server, then loads `http://127.0.0.1:<port>/?token=…`.

- **Native pickers.** The page cannot open a native folder dialog, so it asks the server, and the server asks the window through `ShellHooks`. The dialog runs on the Qt thread; the server thread waits for the answer.
- **Locked down.** A request interceptor blocks anything that is not the loopback server. Links elsewhere open in the system browser. The profile is off the record, and permissions such as camera and screen capture are denied.
- **Qt is optional for the core.** PySide6 is the `desktop` extra and is imported only when the window opens. `amberkit serve` runs without it.

### Interface: `frontend/`

React 19 + TypeScript, built by Vite into the Python package.

| Path | Holds |
| --- | --- |
| `src/App.tsx` | Loads the bootstrap, applies appearance, owns the project state, settings saves, keyboard shortcuts |
| `src/views/` | Work and Library sections |
| `src/components/` | Top bar, panels, recipe cards, preview, Settings, shared controls |
| `src/lib/` | API client, appearance (theme tokens onto CSS variables), shortcuts, toasts, right-click menus, live progress (`progress.tsx`), pointer drags (`pointer.ts`) |
| `src/styles/` | `base.css` (tokens, controls), `layout.css`, `work.css`, `settings.css` |

Themes reach the interface as data: `applyAppearance()` writes each token to a CSS variable on the root (`--accent`, `--panel`, …). Components only ever use those variables.

**Keeping it fast.** Live progress arrives about once a second, so it is kept out of the project state. `ProgressProvider` owns the WebSocket and the percentages, and only the small components that show a percentage (`useProgress()`) re-render on a tick. The big panels (`SourcesPanel`, `PreviewStage`, `RecipePanel`) are memoised and receive stable callbacks, so an edit in one does not redraw the others. Recipe and encode edits are passed as functions of the latest value (`onChange(r => …)`), so a slow reply or two quick clicks never undo each other. Settings saves go to the core one at a time, in order. Every pointer drag goes through `trackPointer()`, which also cleans up when the system cancels the drag.

**Unwired controls.** Many controls in milestone 0 have no feature behind them yet. Using one shows a "Not wired yet" message naming the milestone that brings it, and unwired settings carry a NOT WIRED tag. This keeps a missing feature from looking like a bug.

## Why it is built this way

- **Web UI in a Qt window, not Qt widgets.** The interface needs a before/after wipe, a timeline, drag-to-reorder and theming. A browser engine does these easily. Qt contributes what a page cannot: native file pickers and, later, real file paths on drag and drop. Video is previewed as rendered frames, so the web view's codec support does not matter.
- **A server between UI and core, even in the window.** It keeps rule 1 honest: the window gets no shortcut into the core that a command line could not also use. It also gives a browser mode for free, which makes interface work faster.
- **Settings as a schema file.** One definition drives the Settings window, validation, and later the generated reference docs, so the three cannot drift apart.
