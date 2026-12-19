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
        │ settings · themes · project · models ·        │
        │ engines · pipeline · queue · session          │
        └───────────────┬──────────────────────────────┘
           │ spawns one per job      ▼
           ▼               Data files: themes, settings schema,
   Worker process          shortcuts, prompts, encoders
   (engine build, or VapourSynth → FFmpeg, or FFmpeg alone)
```

## The pieces

### Core: `src/amberkit/core`

Everything Amberkit actually does lives here, and none of it knows a window exists (rule 1). A test fails if anything in `core` imports Qt, FastAPI, Uvicorn or the server and shell packages.

So far:

| Module | Does |
| --- | --- |
| `paths.py` | Where files go: per-user config and data folders from `platformdirs`. `AMBERKIT_HOME` redirects everything to one folder (tests now, portable mode later). |
| `themes.py` | Loads theme files from the package and the user's themes folder, checks every token is present and is a color. Files may be UTF-8 with or without a byte-order mark; a broken file is skipped with a message, never a crash. |
| `settings.py` | Loads the settings schema, reads and writes the user's `settings.toml`, validates every value. A change is kept only if the file was written. |
| `tools.py` | Finds FFmpeg and ffprobe as full paths (rule 10), runs subprocesses with UTF-8 and no console window, ends a process and its children on cancel. |
| `probe.py` | Reads a media file with ffprobe: size, frame rate, frames, color tags, HDR, tracks, attachments, chapters. |
| `project.py` | Opens a folder or adds files, probes them in parallel, groups files with matching tracks into layouts, and gives the interface its project data. Reads and writes the project file (`amberkit-project.json`). |
| `models.py` | Lists `.onnx` models in the models folder and reads their scale, precision and fp32 islands; adds a model by copying it in. |
| `engines.py` | Builds TensorRT engines from ONNX (fixing the size, converting to FP16 with fp32 islands), checks them on a test picture, and keeps them in a cache named by model checksum, size, precision, GPU and TensorRT version. |
| `convert.py` | Converts `.pth` / `.safetensors` weights to an ONNX model package: rebuilds the network with an adapter (`src/amberkit/adapters`) or spandrel, exports it, checks it against PyTorch with ONNX Runtime. |
| `trt_runtime.py` | Runs an engine on pictures with TensorRT's Python API and the CUDA bindings: one execution context, stream and pinned buffers per session. |
| `vs_layers.py` | The video layers as VapourSynth functions (`model`, `recover_detail`, `to_16bit`), imported by job scripts; and `ffmpeg_frames`, which the preview uses to decode frames of a file not indexed yet. |
| `pipeline.py` | Plans a job without running anything: the route, the VapourSynth script, the FFmpeg command, engines needed, and problems to warn about. Pure data, so it is tested without a GPU. |
| `worker.py` | `python -m amberkit.core.worker job.json`: runs one engine build, conversion or job in its own process and reports progress as JSON lines. Also answers questions that need VapourSynth (`runtime`, `measure`, `test`), so VapourSynth and its plugins are never loaded into the app itself: their native libraries (OpenCL, LLVM) can clash with the window's. |
| `performance.py` | Samples FFmpeg progress, times frame delivery from VapourSynth, and reads system CPU and NVIDIA GPU counters in the export worker. See [Live performance](../how-it-works/video-pipeline.md#live-performance). |
| `preview.py` | The preview worker (one process, started on first use, kept running; requests on its stdin, answers on its stdout, pictures as raw RGB files) and the cache of rendered frames. `Session.preview_frame` builds the script from the job's plan (`plan_job(preview=True)`: models without an engine are stood in for). |
| `indexer.py` | Indexes the open project's files with BestSource in the background, one worker at a time, at the lowest priority, waiting while a job runs; finds an index already made (`index_file`). |
| `queue.py` | Runs one job at a time, builds engines before jobs that need them, replans each job before it runs, handles cancellation, verifies outputs and renames them into place. Jobs can run at low priority. Benchmarks always run at normal priority. The queue tells the session when work finishes. |
| `library.py` | A folder pair of TOML data files, the built-in ones and the user's: listing, reading, saving and deleting. Recipes, encoder profiles and VS filters use it. |
| `library_groups.py` | Saves [Library groups](../guides/interface.md#library-groups) using stable item IDs. Each tab has a TOML file in the user's `library-groups` data folder. Each `[[groups]]` entry stores `id`, `name`, `collapsed`, and an ordered `items` array. Group order follows file order. A missing item keeps its place until it returns or is explicitly deleted. |
| `filters.py` | VS filter files: the built-in filters and the user's own; turning a filter into a recipe layer (a copy), saving a layer as a filter with versions, and checking a script's syntax. |
| `recipes.py` | Recipe files: the starter recipes and the user's own; filling in a recipe read from a file (`normalize`) and keeping only the choices when saving (`compact`). |
| `profiles.py` | Encoder profiles: saved Encode parts. |
| `power.py` | Sleeping or shutting down when the queue finishes (Settings > General): a one-minute countdown the window can cancel, then `systemctl` on Linux, `shutdown.exe` or `SetSuspendState` on Windows. |
| `session.py` | One running Amberkit: the open project, models, engines, runtime status and queue, read from Settings. The server is a thin layer over it (rule 1). |
| `encode.py` | The Encode part: turns Simple-mode choices into FFmpeg video arguments, and checks Advanced-mode arguments against an allowlist of video options, refusing anything that touches other streams, inputs, outputs or other files. The option list is in `ALLOWED_OPTIONS`; see [follow-ups](follow-ups.md). |
| `audio.py` | Converting audio tracks in Tracks: the formats and bitrate presets in `data/audio.toml`, one track's FFmpeg arguments (written for its output stream, `-c:a:1`), FLAC in the source's bit depth, and the check of a track's Advanced arguments against an allowlist of audio options (`ALLOWED`). |

### Data files: `src/amberkit/data`

Rule 6: things a user might add or change are data, not code.

| File | Holds |
| --- | --- |
| `themes/*.toml` | One file per color theme |
| `settings.toml` | Every setting: category, label, kind, options, default, help text, whether it is wired yet |
| `shortcuts.toml` | Action IDs, groups, labels and default keys for [customizable shortcuts](../guides/interface.md#keyboard-shortcuts) |
| `encoders.toml` | The video encoders offered in Simple mode and how their options are written |
| `audio.toml` | The audio formats a track can be converted to in Tracks, and their bitrate presets by channel count |
| `prompts.toml` | Every question the app can ask about the user's work (rule 16) |

The Settings window is drawn entirely from `settings.toml`, `shortcuts.toml` and `prompts.toml`. Adding a setting means adding an entry there; the interface needs no change unless the setting is a new kind.

Each shortcut adds a `keyboard.<action id>` setting. As with other settings, the user's `settings.toml` stores only overrides. An exported UTF-8 TOML file contains just the `[keyboard]` table with every action, including defaults. An empty string unassigns an action. An import can also be partial, leaving omitted keys unchanged.

```toml
[keyboard]
rescan = "Ctrl+Shift+R"
trim_clear = ""
```

Use one key with optional `Ctrl`, `Alt`, `Shift` modifiers in that order. The literal space and plus keys are `Space` and `Plus`. Arrow keys use `Left`, `Right`, `Up` and `Down`. The recorder and dispatcher both use the character produced by the keyboard layout. Import checks the complete resulting set before showing a preview. Applying the changes uses one settings update, which checks for conflicts again before saving.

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
| `POST /api/project/open` | Open a folder: `{"folder": "…"}` |
| `POST /api/project/add` | Add files: `{"files": ["…"]}` |
| `GET /api/models`, `POST /api/models/add` | List models; add an `.onnx`, or queue converting weights |
| `POST /api/models/engine` | Queue an engine build by hand: `{"model": "…", "width": 1920, "height": 1080}` |
| `GET /api/runtime` | FFmpeg, VapourSynth, TensorRT and GPU, with plain-language problems |
| `POST /api/queue/check` | What starting jobs involves: problems, warnings, frame timing warnings (`timingWarnings`), existing outputs, engines to build |
| `POST /api/queue/start` | Queue jobs: `{"sources": […], "recipe": {…}, "existing": "skip"}`, or for several groups `{"batches": [{"sources", "recipe", "names"}, …], "existing": …}` |
| `POST /api/queue/cancel`, `/remove`, `/clear` | Change the queue |
| `POST /api/queue/move` | Move a waiting job before or after another by ID, e.g. `{"job": "j4", "anchor": "j2", "after": false}`. The worker and moves share the queue lock. Only waiting rows change places. The window uses each job's `depends` IDs to show legal destinations, and the core checks them again before publishing the new order. |
| `POST /api/project/remove` | Take files out of the project (remembered in the project file) |
| `POST /api/project/save` | Keep the window's choices (groups, recipes, checkbox states, names, unchecked tracks) in the project file |
| `GET /api/recipes`, `POST /api/recipes/load`, `/save`, `/delete`, `/import` | Recipes |
| `GET /api/profiles`, `POST /api/profiles/save`, `/delete`, `/import` | Encoder profiles |
| `GET /api/filters`, `POST /api/filters/save`, `/delete`, `/import`, `/test` | VS filters; `/test` runs one on the selected file |
| `POST /api/queue/update-filter` | Give waiting jobs a filter's new version |
| `POST /api/queue/preview` | The script and commands a job would run for one file, without queuing it |
| `POST /api/preview/frame` | A preview frame: `{"source", "frame", "recipe", "encode"}` (`encode`: Preview Encode, which adds an `encoded` picture and the bitrate). The answer is the pictures as raw RGB bytes, one after another, described by the `X-Amberkit-Preview` header (JSON: sizes, offsets, whether it is exact, stand-ins, a layer's problem). 204 when a newer request overtook it. |
| `GET /api/library/groups/{tab}`, `POST /api/library/groups/{tab}` | Read or change the groups for `recipes`, `filters`, `profiles`, or `models`. Each POST sends one action (`create`, `rename`, `collapse`, `move`, `reorder`, or `remove`) and returns the resulting groups. A move can specify an item ID as an anchor and which side to use. |
| `POST /api/library/rename` | Rename the user's own recipe, VS filter, encoder profile or model (`kind`, `id`, `name`, `description`) |
| `GET /api/queue/{job}` | A job's script, commands, output and log (rule 2) |
| `POST /api/shell/pick-files`, `/show-file` | Native file picker; open the folder of a finished output (window only) |
| `POST /api/queue/when-done/cancel` | Stop the countdown to sleep or shut down |
| `WS /ws` | Events from the core: `queue` (the whole queue when it changes), `progress` (a running job's percent, speed, time left, and optional export performance snapshot), `log` (a new log line), `index` (background indexing of a file: percent, 100 when ready). `when_done` (the countdown to sleep or shut down: its action and when, `at` 0 when none). |

### Window: `src/amberkit/shell`

A `QMainWindow` holding a `QWebEngineView`. It starts the server, then loads `http://127.0.0.1:<port>/?token=…`.

- **Native pickers.** The page cannot open a native folder or file dialog, so it asks the server, and the server asks the window through `ShellHooks`. The dialog runs on the Qt thread; the server thread waits for the answer.
- **Closing the window** calls the page's `__amberkitAskClose` hook. If a job is running, the page asks whether to stop it. The page waits for pending project saves, sends the latest edit with a normal request, and calls `POST /api/shell/quit` once saving succeeds or the user explicitly discards the edit. The server checks again for running work before ending the session. The shell timeout covers only the initial acknowledgment. Browser tabs still use a best-effort `pagehide` save with a 64 KB request limit.
- **Notifications.** When the queue finishes and Amberkit is not the window in front, the taskbar entry asks for attention and a desktop notification is shown: through the freedesktop notification service on Linux (`shell/notify.py`, with `busctl` or `notify-send`, since a Qt tray icon shows nothing on desktops without a tray), and as a tray icon's message on Windows.
- **Locked down.** A request interceptor blocks anything that is not the loopback server. Links elsewhere open in the system browser. The profile is off the record, and permissions such as camera and screen capture are denied.
- **Qt is optional for the core.** PySide6 is the `desktop` extra and is imported only when the window opens. `amberkit serve` runs without it.

### Interface: `frontend/`

React 19 + TypeScript, built by Vite into the Python package.

| Path | Holds |
| --- | --- |
| `src/App.tsx` | Loads the bootstrap, applies appearance, owns the project, queue and log state, settings saves, keyboard shortcuts, opening folders and the start flow |
| `src/views/` | Work and Library sections |
| `src/components/` | Top bar, panels, recipe cards, preview, Settings, shared controls |
| `src/lib/` | API client, appearance (theme tokens onto CSS variables), shortcuts, toasts, right-click menus, the event connection and live progress (`progress.tsx`), pointer drags (`pointer.ts`) |
| `src/styles/` | `base.css` (tokens, controls), `layout.css`, `work.css`, `settings.css` |

Themes reach the interface as data: `applyAppearance()` writes each token to a CSS variable on the root (`--accent`, `--panel`, …). Components only ever use those variables.

**Keeping it fast.** Export progress arrives about twice a second, so it is kept out of the project state. `ProgressProvider` owns the WebSocket and the percentages, and only the small components that show a percentage (`useProgress()`) re-render on a tick. The big panels (`SourcesPanel`, `PreviewStage`, `RecipePanel`) are memoized and receive stable callbacks, so an edit in one does not redraw the others. Recipe and encode edits are passed as functions of the latest value (`onChange(r => …)`), so a slow reply or two quick clicks never undo each other. Settings saves go to the core one at a time, in order. Every pointer drag goes through `trackPointer()`, which also cleans up when the system cancels the drag.

**Unwired controls.** A control with no feature behind it yet says so. Using one shows a "Not wired yet" message, and unwired settings and shortcuts carry a NOT WIRED tag. This keeps a missing feature from looking like a bug.

## Why it is built this way

- **Web UI in a Qt window, not Qt widgets.** The interface needs a before/after wipe, a timeline, drag-to-reorder and theming. A browser engine does these easily. Qt contributes what a page cannot: native file pickers and, later, real file paths on drag and drop. Video is previewed as rendered frames, so the web view's codec support does not matter.
- **A server between UI and core, even in the window.** It keeps rule 1 honest: the window gets no shortcut into the core that a command line could not also use. It also gives a browser mode for free, which makes interface work faster.
- **Jobs in worker processes.** TensorRT, VapourSynth and its plugins run in a child process per job, never in the app. A crash ends one job; canceling is ending a process tree; and the app stays responsive while a GPU is busy.
- **The model backend is TensorRT's Python API, not vs-mlrt** (milestone 1). vs-mlrt publishes only Windows builds, so on Linux it would need compiling against TensorRT's headers, and its Windows TensorRT bundle is a 2.7 GB download. TensorRT, the CUDA bindings, VapourSynth and BestSource all install from pip on both systems. Measured on an RTX 4080 Super with PLKSR Mini at 1080p → 4K: the engine alone runs at 14.6 fps, the full VapourSynth pipeline at 13.4 fps (92%). The model is the bottleneck, not the pipeline. The backend sits behind `vs_layers.model`, so vs-mlrt or another backend can be added later.
- **Frames go to FFmpeg as Y4M through a pipe, from Amberkit's own worker rather than `vspipe`.** The pip VapourSynth's `vspipe` needs a per-user configuration file to find Python; evaluating the script in the worker needs none. The script is still a normal `.vpy` that `vspipe` can run.
- **Settings as a schema file.** One definition drives the Settings window, validation, and later the generated reference docs, so the three cannot drift apart.
