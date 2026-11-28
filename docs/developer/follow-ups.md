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

### Keep HDR (milestone 2)

The Keep HDR switch remembers its state, but `simple_args` does not write any colour arguments yet. Using the switch shows a "not wired" message, and the recipe card no longer says "HDR kept". Wiring it means carrying `-color_primaries`, `-color_trc`, `-colorspace`, mastering display and content light level metadata (and the encoder-specific spellings such as `-x265-params hdr10=1:…` and the SVT-AV1 equivalents) from the probed source. HDR10+ and Dolby Vision dynamic metadata need their own handling (rule 8: never drop them silently).

## Milestone 1 checks to finish

### Compare with the current upscaler

The plan asks milestone 1 to prove the new pipeline against the current upscaler. Speed is checked: the engine is the bottleneck, and the pipeline keeps 92% of its speed (see the decision in the [architecture overview](architecture.md)). Still to do with real episodes: encode the same file with both, at the same settings, and compare the pictures (and PSNR/SSIM between the two outputs). They should match apart from Recover Detail, which the old upscaler does not have (set it to 0 for the comparison).

### One HDR clip through a model

Run one HDR10 clip through a model and look at the result: highlights, banding, and whether the colour tags make players show it correctly. Record the result per model when model manifests arrive (milestone 5).

### Variable frame rate sources

Frames go to FFmpeg as Y4M, which has one frame rate. A variable-frame-rate source (some web and phone recordings) would drift out of sync with its audio. Before release: detect VFR in the probe and warn, or pass the source timestamps to the muxer (an MKV timestamps file through mkvmerge).

### Not wired in milestone 1

- **Jobs at once** (Settings > Queue & performance) is fixed at one job. Two GPU jobs at once rarely helps; an engine build next to an encode could.
- **Pause** and **Run again** on queue items, and reordering the queue.
- **Keep** ticks in Tracks & names: every track is carried across until milestone 4.
- **MP4** output and **video only**: outputs are MKV with all tracks.
- The project is not saved beside the videos yet (milestone 2, with recipes). Reopening the folder starts from the default recipe, and output names and titles typed in Tracks & names are lost.

### Weight conversion

- Tested with PLKSR_Mini (through its adapter), and in the test suite with spandrel's Compact. Try other architectures you use (SPAN, ESRGAN, DAT, SwinIR): spandrel loads them, but some export to ONNX with operators TensorRT handles slowly or not at all. When one fails, the fix is an adapter.
- Transformer models (DAT, SwinIR, HAT) may need a fixed export size or `multiple_of` in their manifest; Amberkit does not set it yet.
- The installer should fetch the convert extra (about 1 GB) only when someone first adds weights (milestone 6).

### Windows

Run a model job on Windows: the TensorRT and CUDA wheels, BestSource, FFmpeg found from `PATH`, the process-tree cancel (`taskkill`), and paths with spaces and non-ASCII characters.

## Interface

### Check the frontend with a real season (milestone 1)

Progress ticks no longer redraw the whole window (see "Keeping it fast" in the [architecture overview](architecture.md)), but this has only been tried with the 8 demo files. When real folders load, try a season of a few hundred files with several jobs running, and profile the Sources list. If it is slow, virtualise the list (render only the visible rows).

### Space and the global shortcuts

The global shortcut handler now ignores keys a component already handled (`event.defaultPrevented`). Any new component that uses Space, Enter or arrow keys on a focusable element that is not a native control must call `preventDefault()`, or the shortcut will run too.

## Server

### Real job events over the WebSocket (milestone 1)

The WebSocket now notices a closed connection straight away and closes promptly when the window closes. When real jobs replace the demo ticker, keep the same shape: one task listening for the disconnect, the event sender cancelled when it ends.

## From the milestone 1 review

Found by the review and left for later, with the reason.

- **Startup work in the app process.** `Session.open_last` probes the last folder inside `create_app`, before the window shows, and `Session.runtime()` imports VapourSynth (loading every plugin), TensorRT and CUDA into the app process. Both are fine at today's sizes; for very large folders, probe in the background and show the window first, and check the runtime in a short-lived subprocess.
- **Do two TensorRT sessions overlap?** `vs_layers.model` keeps two sessions so copying one frame can overlap with running another. Whether `std.ModifyFrame` actually calls it in parallel was not measured; the pipeline keeps 92% of raw engine speed, so the gain is small either way.
- **Cover pictures** are dropped with a warning. Carrying them means mapping the attached picture into Matroska as an attachment (`cover.jpg`).
- **Windows: a worker whose app is killed** stops itself (it watches its stdin, see `worker._end_with_parent`). A Windows job object would be the belt-and-braces version, if this ever proves unreliable.
- **Tests that need a GPU.** `queue.py`, `worker.py`, `vs_layers.py` and `trt_runtime.py` are covered by the end-to-end test and by hand, not by unit tests; an engine build and a model run in CI need a GPU runner.

