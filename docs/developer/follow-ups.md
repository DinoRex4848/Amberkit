# Follow-ups

Known gaps that were found in review but cannot be finished or properly tested yet. Each one names the milestone where it should be settled. When you fix one, delete its entry in the same change.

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

- Tested with PLKSR_Mini (through its adapter), and in the test suite with spandrel's Compact. Try other architectures you use (SPAN, ESRGAN, DAT, SwinIR): spandrel loads them, but some export to ONNX with operators TensorRT handles slowly or not at all. When one fails, the fix is an adapter.
- Transformer models (DAT, SwinIR, HAT) may need a fixed export size or `multiple_of` in their manifest; Amberkit does not set it yet.
- The installer should fetch the convert extra (about 1 GB) only when someone first adds weights (milestone 6).

### Index files in the background (milestone 3)

BestSource indexes a whole file the first time it opens it, to seek to exact frames: 20–30 seconds for a 24-minute 1080p episode. The index is cached, so later opens are quick. Today that first cost lands on the first job (VS filter Test avoids it by cutting a few frames out with FFmpeg). The preview will need frames the moment a file is clicked, so it should start indexing the opened folder's files in the background (one worker, lowest priority, in list order) and show progress on the file until its index is ready.

## Interface

### Space and the global shortcuts

The global shortcut handler now ignores keys a component already handled (`event.defaultPrevented`). Any new component that uses Space, Enter or arrow keys on a focusable element that is not a native control must call `preventDefault()`, or the shortcut will run too.

## From the milestone 1 review

Found by the review and left for later, with the reason.

- **Startup work in the app process.** `Session.open_last` probes the last folder inside `create_app`, before the window shows. Fine at today's sizes; for very large folders, probe in the background and show the window first. (VapourSynth is no longer loaded into the app: the runtime check runs in a worker.)
- **Do two TensorRT sessions overlap?** `vs_layers.model` keeps two sessions so copying one frame can overlap with running another. Whether `std.ModifyFrame` actually calls it in parallel was not measured; the pipeline keeps 92% of raw engine speed, so the gain is small either way.
- **Cover pictures** are dropped with a warning. Carrying them means mapping the attached picture into Matroska as an attachment (`cover.jpg`).
- **Windows: a worker whose app is killed** stops itself (it watches its stdin, see `worker._end_with_parent`). A Windows job object would be the belt-and-braces version, if this ever proves unreliable.
- **Tests that need a GPU.** `queue.py`, `worker.py`, `vs_layers.py` and `trt_runtime.py` are covered by the end-to-end test and by hand, not by unit tests; an engine build and a model run in CI need a GPU runner.


## From the milestone 2 review

Found by the review and left for later, with the reason.

- **Track ticks are per layout, not per group.** A layout's ticks are shared by every file with those tracks, so unticking a track while editing group A also drops it from the same-layout files in group B, whose editor is not open. Fixing it means keeping layouts per group in the project, in the window and in the project file; until then, files that need different tracks belong in different layouts or the same group. Worth doing with track reordering (milestone 4), which changes the same code.
- **A closing window sends its last change with `keepalive`,** which browsers cap at 64 KB per request. A project of a few hundred files with long names can be larger; then a change made in the last 700 ms before closing is lost. The shell could ask the page to save before it closes instead.
