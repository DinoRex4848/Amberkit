# Working on Amberkit

Instructions for anyone changing this repo, person or AI. Read this before writing code.

## What this is

Amberkit is an open-source media toolkit for Linux and Windows: AI upscaling (VapourSynth + vs-mlrt/TensorRT), VapourSynth filters, re-encoding, remuxing and metadata, on single files or whole season folders. A Python core, a web UI (React + TypeScript + Vite) shown in a PySide6 Qt WebEngine window, talking over a loopback HTTP + WebSocket server.

Start with [docs/developer/architecture.md](docs/developer/architecture.md) and [docs/developer/setup.md](docs/developer/setup.md). What is left to do, before and for the release, is in [docs/developer/roadmap.md](docs/developer/roadmap.md): pick work from there, and remove an item in the same change that finishes it.

## Rules of the road

1. **The core has no UI code.** `src/amberkit/core` never imports Qt, FastAPI or anything else from a front end. Everything the window can do, a command line can do. A test enforces the imports.
2. **Every job is reproducible.** The app can always show the exact VapourSynth script and commands a job will run.
3. **Every step stands alone.** No step assumes another ran before it. A recipe with one step is as valid as one with all of them.
4. **The lightest route wins.** In-place edit before remux, remux before encode, FFmpeg alone before VapourSynth.
5. **ONNX is the model format. Engines are a cache**, built on the user's machine and rebuilt when the GPU or runtime changes.
6. **Models, filters, recipes, encoder profiles, themes, settings and shortcuts are data files, not code branches.** Adding one means dropping a file into a folder.
7. **Zero means bypass.** An effect at strength 0, or a layer switched off, is left out of the job entirely.
8. **Nothing is lost silently.** If a job would drop HDR, a track, chapters or dynamic metadata, the app says so before it starts.
9. **Sources are never modified.** Outputs are written as `.partial`, verified, then renamed. The one exception is an in-place metadata edit the user asked for.
10. **Linux and Windows parity from the first milestone.** No Unix-only signals, no bare tool names on PATH, UTF-8 on every subprocess and file, no absolute paths in saved files, nothing written into the install folder.
11. **A pinned runtime.** Each release names exact versions of VapourSynth, vs-mlrt, TensorRT and FFmpeg.
12. **Neutral defaults.** Personal workflow choices live in recipes and profiles, not in code. The app is general-purpose, not anime-specific.
13. **Use plain American English.** Write the interface, messages, and documentation in American English. Say what happened and what to do, without jargon or stack traces.
14. **The main window is for the work.** Standing preferences live in Settings, not as extra fields in the main window.
15. **Not done until documented.** A feature is finished when its documentation is written, in the same change as the code.
16. **Ask, don't assume.** When a decision affects the user's work and the app cannot know the answer, it asks. Every prompt can remember its answer, and all prompts are listed in Settings > Prompts (`src/amberkit/data/prompts.toml`).

## Working rules

- **Docs in the same change as code.** Update or add the page under `docs/` that describes what you changed. If a setting, shortcut, theme token or file format changes, its data file and its docs change together.
- **Unwired controls say so.** A control whose feature does not exist yet shows a "not wired" message when used (`notWired()` in the frontend), so a missing feature is never mistaken for a bug.
- **No raw colors in components.** Every color is a theme token (`docs/design-language.md`). Overlays drawn on the video picture (captions, preview messages) are the only exception.
- **Review before a milestone is called done.** A milestone needs a review by a different model than the one that wrote most of it. Windows testing is batched: whenever a change touches something that behaves differently on Windows (paths, processes, file locking, the window, drivers), add what to try to [docs/developer/windows-checks.md](docs/developer/windows-checks.md) in the same change. The whole list is run on Windows before the first release.
- **Tests:** `pytest` for the core and server (run against the core directly, not through the UI). `npm run build` type-checks the frontend, and `npm test` runs `frontend/tests` for logic that lives only in the window.
- **Python environment:** always this repo's `.venv`. If `UV_PROJECT_ENVIRONMENT` is set in your shell for another project, override it (`UV_PROJECT_ENVIRONMENT=.venv uv ...`) or use the scripts in `scripts/`, which do. Running `uv sync` against another project's environment will wipe it.
- **License:** GPL-3.0. Do not copy code from sources with incompatible licenses. Describe features in Amberkit's own terms; nothing from commercial products' binaries or models is referenced or shipped.

## Layout

```
src/amberkit/core      core logic, no UI: settings, themes, project, models, engines, job planning, queue, worker
src/amberkit/adapters  architecture adapters for converting model weights to ONNX
src/amberkit/server    FastAPI loopback server: HTTP API + WebSocket
src/amberkit/shell     PySide6 window around the web UI
src/amberkit/data      shipped data files: themes, settings schema, shortcuts, prompts, encoders
src/amberkit/web       built frontend (generated by `npm run build`, git-ignored)
frontend/              React + TypeScript + Vite source
tests/                 pytest
docs/                  documentation, grown with each milestone
scripts/               development setup and run scripts (Linux .sh, Windows .ps1)
```
