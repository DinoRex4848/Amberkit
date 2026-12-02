# Follow-ups

Known gaps that were found in review but cannot be finished or properly tested yet, in detail. [What's left](roadmap.md) is the overview of all remaining work. When you fix one, delete its entry here and there in the same change.

## Release checks

### Windows: G-Sync drops the monitor to about 50 Hz (milestone 1)

Milestone 0 runs well on Windows. The one problem found: with NVIDIA's "Enable G-SYNC for windowed and full screen mode", the driver treats the Amberkit window as a game, because Chromium draws through DirectX. The monitor then follows the app's frame rate (about 50 Hz) instead of its full refresh rate, and animations look less smooth. Browsers and Electron apps run into the same thing.

To try on the Windows machine, each from a fresh PowerShell window in the Amberkit folder:

1. Turn off Chromium's DirectComposition path:
   ```powershell
   $env:QTWEBENGINE_CHROMIUM_FLAGS="--disable-direct-composition"
   powershell -ExecutionPolicy Bypass -File scripts\run.ps1
   ```
2. Draw Qt with OpenGL instead of Direct3D:
   ```powershell
   $env:QSG_RHI_BACKEND="opengl"
   powershell -ExecutionPolicy Bypass -File scripts\run.ps1
   ```

For each one, check that the monitor stays at its normal refresh rate and that animations feel smooth. Build whichever works into the window's Windows startup (`shell/window.py`, set before `QApplication` is created), and check that the preview and interface still render correctly.

If neither works, users can fix it in the driver: in NVIDIA Control Panel, under Manage 3D settings > Program Settings, add `.venv\Scripts\python.exe` (later the installed `amberkit.exe`) and set Monitor Technology to Fixed Refresh. Put that in the troubleshooting docs.

## Encode

### Check the Advanced allowlist against the pinned FFmpeg (milestone 6)

`core/encode.py: ALLOWED_OPTIONS` plus each encoder's flags from `encoders.toml` is the allowlist for Advanced arguments (it replaced the blocklist in the milestone 1 review). When the installer pins FFmpeg (rule 11), test the list against `ffmpeg -h full` for that build, and consider moving the shared list into a data file (rule 6). Encoder-private options not on the list are refused until added.

### HDR10+ and Dolby Vision

Keep HDR carries HDR10 static metadata (mastering display, content light level). Dynamic metadata is dropped with a warning: HDR10+ needs its JSON extracted from the source and passed to x265 (`dhdr10-info`) or SVT-AV1; Dolby Vision needs its RPU carried through the encode (dovi_tool), which only makes sense for HEVC and AV1 profiles that support it.

## Left from milestone 1

### Variable frame rate sources (before release)

Frames go to FFmpeg as Y4M, which has one frame rate. A variable-frame-rate source (some web and phone recordings) would drift out of sync with its audio. Before release: detect VFR in the probe and warn, or pass the source timestamps to the muxer (an MKV timestamps file through mkvmerge).

### Not wired in milestone 1

- **Jobs at once** (Settings > Queue & performance) is fixed at one job. Two GPU jobs at once rarely helps; an engine build next to an encode could.
- Reordering the queue. (Pause, as "pause after this job", and Run again are wired.)

### Weight conversion

- **Transformers (DAT, HAT, SwinIR, DRCT, ATD…)** cannot be converted: both PyTorch exporters tie their window attention to one picture size. The way through is to export at the engine's exact size when the engine is built (keeping the weights, and needing PyTorch then), or an adapter that rewrites the window partitioning with size-free operators. Static engines fit the first; dynamic engines would need the second.
- **Multi-frame models** (TSPAN video models take 5 frames as 15 channels) need the model layer to feed neighbouring frames; refused for now.
- **ESC** is not known to spandrel 0.4.2: an adapter, or a newer spandrel.
- Tested in milestone 5: ESRGAN, Compact, RCAN, SPAN, PLKSR_Mini and MoSR convert (MoSR with the newer exporter); see models-and-engines.md.
- The installer should fetch the convert extra (about 1 GB) only when someone first adds weights (milestone 6).

### Preview: HDR tone mapping

HDR sources are previewed as their numbers say, so they look washed out on a standard screen. A tone-mapped view (preview only, never the output) would make HDR results easier to judge.

### Preview: the script editor's own picture

The script editor takes the preview's place while it is open. Showing the frame after the layer being edited, beside the script, would make writing filters easier.

## Interface

### Space and the global shortcuts

The global shortcut handler now ignores keys a component already handled (`event.defaultPrevented`). Any new component that uses Space, Enter or arrow keys on a focusable element that is not a native control must call `preventDefault()`, or the shortcut will run too.

### Episode naming needs a major revision (asked for during milestone 4)

DinoRex found renaming episodes too complicated after milestone 4, and wants it reworked later, as one design rather than more pieces. As a first step, Tracks & names was split into Tracks and Metadata, and the episode list (now one list per group, no longer one per track layout) moved to Metadata as it was. Today there are many ways in, each added on its own:

- typing into the Output name and Title boxes, several at once with multi-cursor editing (F2);
- **Link**, which ties names and titles together per group;
- **Names from titles**, **Titles from names** and **Reset** buttons;
- the **Rename…** bar with three tabs: Pattern (`##`, `{name}`, `{title}`, `{season}`, `{episode}`, Start at), List, and Look up titles;
- a separate **Look up titles…** button opening that same bar;
- Settings > Defaults > Output naming pattern, which only knows `{name}`.

Before changing it, ask what the workflow should be (likely: one place that builds names and titles from parts, with lookup feeding it), then replace these rather than add to them. The pattern logic (`frontend/src/lib/rename.ts`, with tests) and title lookup (`core/titles.py`) are the parts worth keeping.

## From the milestone 1 review

Found by the review and left for later, with the reason.

- **Startup work in the app process.** `Session.open_last` probes the last folder inside `create_app`, before the window shows. Fine at today's sizes; for very large folders, probe in the background and show the window first. (VapourSynth is no longer loaded into the app: the runtime check runs in a worker.)
- **Do two TensorRT sessions overlap?** `vs_layers.model` keeps two sessions so copying one frame can overlap with running another. Whether `std.ModifyFrame` actually calls it in parallel was not measured; the pipeline keeps 92% of raw engine speed, so the gain is small either way.
- **Cover pictures** are dropped with a warning. Carrying them means mapping the attached picture into Matroska as an attachment (`cover.jpg`).
- **Windows: a worker whose app is killed** stops itself (it watches its stdin, see `worker._end_with_parent`). A Windows job object would be the belt-and-braces version, if this ever proves unreliable.
- **Tests that need a GPU.** `queue.py`, `worker.py`, `vs_layers.py` and `trt_runtime.py` are covered by the end-to-end test and by hand, not by unit tests; an engine build and a model run in CI need a GPU runner.


## From the milestone 2 review

Found by the review and left for later, with the reason.

- **A closing window sends its last change with `keepalive`,** which browsers cap at 64 KB per request. A project of a few hundred files with long names can be larger; then a change made in the last 700 ms before closing is lost. The shell could ask the page to save before it closes instead.
