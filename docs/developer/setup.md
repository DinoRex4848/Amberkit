# Development setup

Until the installer arrives (milestone 6), Amberkit runs from a development environment set up by a script. The same steps work on Linux and Windows.

## What you need

- **[uv](https://docs.astral.sh/uv/getting-started/installation/)**. It manages Python for the project, so the system's Python does not matter.
- **[Node.js](https://nodejs.org/) 20 or newer**, with npm.
- **Git.**
- **FFmpeg**, installed on the system (`ffmpeg` and `ffprobe`). On Fedora, the RPM Fusion build; on Windows, a build such as gyan.dev's, with its `bin` folder on `PATH` or set in Settings > Tools & runtime. A managed copy arrives with the installer (milestone 6).
- **An NVIDIA GPU with a current driver**, for model layers. No CUDA toolkit is needed: the CUDA and TensorRT libraries come as Python packages. Without one, everything except model layers still works.

## Set up

Linux:

```bash
git clone https://github.com/DinoRex4848/Amberkit.git
cd Amberkit
scripts/dev-setup.sh
```

Windows (PowerShell):

```powershell
git clone https://github.com/DinoRex4848/Amberkit.git
cd Amberkit
powershell -ExecutionPolicy Bypass -File scripts\dev-setup.ps1
```

The script:

1. Creates `.venv` with Python 3.13 and installs Amberkit with the desktop window and the processing runtime (`uv sync --extra desktop --extra runtime --extra convert --extra vsjetpack`). The runtime is VapourSynth, BestSource and the plugins behind the built-in VS filters (KNLMeansCL, zsmooth, akarin, CAS, Bwdif), TensorRT, the CUDA bindings and ONNX, at the exact versions in `pyproject.toml` (rule 11). It is about 3 GB, mostly TensorRT. The `convert` extra adds CPU PyTorch, spandrel and ONNX Runtime (about 1 GB) for converting `.pth` and `.safetensors` weights; PyTorch comes from PyTorch's own CPU package index, set in `pyproject.toml`. The `vsjetpack` extra adds vsjetpack and the plugins behind the Deep Clean filter (about 150 MB); see [VS filters](../how-it-works/vs-filters.md#deep-clean).
2. Installs the frontend packages (`npm ci` in `frontend/`).
3. Builds the interface into `src/amberkit/web/`, where the Python package serves it from.

It is safe to run again whenever dependencies change.

> **If you use `UV_PROJECT_ENVIRONMENT`:** some setups export it globally to point uv at another project's environment. The scripts override it so Amberkit always uses its own `.venv`. When running uv by hand, do the same: `UV_PROJECT_ENVIRONMENT=.venv uv sync`. Otherwise uv will replace that other environment's packages with Amberkit's.

## Run

| | Linux | Windows |
| --- | --- | --- |
| The Amberkit window | `scripts/run.sh` | `scripts\run.ps1` |
| In a browser instead | `scripts/run.sh serve` | `scripts\run.ps1 serve` |

`serve` prints an address with a session key, such as `http://127.0.0.1:8765/?token=…`. Open it in a browser on the same computer. Folder pickers only work in the window.

Settings are saved to your normal per-user config folder. To try things without touching them, point Amberkit at a scratch folder first:

```bash
AMBERKIT_HOME=/tmp/amberkit-scratch scripts/run.sh
```

## Working on the interface

For live reload while editing the frontend, run the core and the Vite dev server side by side:

```bash
scripts/run.sh serve --token dev        # terminal 1: the core on port 8765
cd frontend && npm run dev              # terminal 2: Vite on port 5173
```

Then open <http://127.0.0.1:5173/?token=dev>. Vite forwards `/api` and `/ws` to the core. Edits to `frontend/src` show up immediately.

Run `npm run build` again before using the window, which always serves the built copy.

## Tests

```bash
.venv/bin/python -m pytest          # Linux
.venv\Scripts\python -m pytest      # Windows
cd frontend && npm run typecheck    # frontend types
cd frontend && npm test             # frontend logic (Node's own test runner, Node 22.18 or newer)
```

The tests cover the core (themes, settings, encode arguments, job planning, probing, folder scanning), the server (token, host check, settings API, WebSocket), and two project rules: the core has no UI imports, and every text file is opened as UTF-8. With FFmpeg installed, one test also runs a real encode job end to end through the server, queue and worker. Nothing in the tests needs a GPU. The frontend tests (`frontend/tests/*.test.ts`) cover logic that lives only in the window, such as rename patterns; they need no packages beyond Node.

To try a model job from the command line, run a job script by hand: every job writes its VapourSynth script to its job folder, and the Report tab shows the folder and the command.

## Taking screenshots without a display

The window renders offscreen with `QT_QPA_PLATFORM=offscreen`, which is useful for checking layout from a script. It falls back to software rendering, which is fine for still images.
