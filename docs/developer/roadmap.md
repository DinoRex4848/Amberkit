# What's left

Milestones 0 to 5 are done: Amberkit is feature complete for its first release. What remains is collected here, so work can be picked up from any thread. Milestone 6 (distribution) comes last, once the items in "Before the release" are done.

**Working on an item:** read the pages it links to, and where it says *ask first*, talk the design through with DinoRex before writing code. Follow [AGENTS.md](../../AGENTS.md) as always (docs in the same change, Windows checks added to [windows-checks.md](windows-checks.md)). A larger feature gets a review by a different model before it is called done. When an item is finished, delete it here (and its entry in [follow-ups.md](follow-ups.md), if it has one) in the same change.

Not everything here will be done. The order within each section is a suggestion, not a plan.

## Before the release

DinoRex wants these done before milestone 6.

### Episode naming, redesigned (*ask first*)

Renaming episodes grew piece by piece in milestone 4 and is now too complicated. It is to be redesigned as one workflow, replacing the current pieces rather than adding to them. Ask what the workflow should be before designing anything. What exists today, and what is worth keeping, is in [follow-ups.md: Episode naming needs a major revision](follow-ups.md#episode-naming-needs-a-major-revision-asked-for-during-milestone-4) and [guides/tracks-and-names.md](../guides/tracks-and-names.md).

The original wish (decision 30 in the design notes): renaming as powerful as Dolphin's bulk rename. Select files, type `Jujutsu Kaisen S02E##`, and each `#` run becomes a zero-padded number from a chosen start. Title lookup (TMDB, TVMaze) stays opt-in and off by default.

### Audio conversion in Encode (*ask first*)

Audio is copied as it is today. Decision 33: Encode gets an audio section beside the video one, with Simple and Advanced modes like video encoding, working on the tracks chosen in Tracks & names (which come before Encode for this reason). Questions to settle: which codecs and bitrates, per-track or per-language settings, downmixing, and what the fingerprint (`AMBERKIT_TRACKS`, [existing-outputs.md](../how-it-works/existing-outputs.md)) records so a changed audio setting remuxes rather than re-encodes the picture.

### Small things DinoRex may add

Room for the "little things here and there" found in use. Add them here as they come up.

## Milestone 6: install and public release

Distribution: a release anyone can download and run on Linux and Windows. Decided so far (design notes in `BrainStorming/amberkit/README.md`, decisions 29 and 34 to 37):

- **Completely portable.** A zip for each system. Everything lives in the extracted folder: settings, data, cache, engines, the Python environment and the tools. Nothing goes to `~/.local`, `~/.config`, AppData or Program Files; project files in working folders stay where they are. `core/paths.py` flips its default (the `AMBERKIT_HOME` mechanism already puts everything under one folder), and AGENTS.md rule 10 is reworded to match. An install folder that cannot be written to (unzipped into Program Files) gets a plain message.
- **A launcher `.exe` on Windows**, so Amberkit starts with a double-click rather than a script. (How Linux starts it, a launcher or a `.desktop` file, is still to decide.)
- **The Python environment is built on first run with uv**, from the pinned lock file: a small zip, needing the internet once.
- **A dependency manager** on first run fetches what is not shipped, asking first ("You need these, download them?"): **TensorRT and the CUDA libraries**, FFmpeg, MKVToolNix, VapourSynth and its plugins as needed. The convert extra (PyTorch, about 1 GB) is fetched only when someone first adds `.pth` / `.safetensors` weights.
- **A pinned runtime** (rule 11): each release names exact versions of VapourSynth, vs-mlrt, TensorRT and FFmpeg. Settings > Tools & runtime then gets its "Managed FFmpeg" choice (`core/tools.py`, `settings.toml` say it arrives with the installer).
- **Starter recipes** checked, and **docs** for users (installing, first run, troubleshooting).

Release checks:

- Run the whole [Windows checklist](windows-checks.md) on Windows.
- The items marked for the release in [follow-ups.md](follow-ups.md): G-Sync dropping the monitor to about 50 Hz on Windows, checking the Advanced encoder allowlist against the pinned FFmpeg, and variable-frame-rate sources (warn, or keep their timestamps).

## Unfinished in the app

Smaller gaps in what exists. Details in [follow-ups.md](follow-ups.md) where linked.

- **Keyboard shortcuts:** rebinding, clash warnings, export and import. Settings > Keyboard still says these "arrive in milestone 2" (`frontend/src/components/SettingsPanel.tsx`); they never did. Shortcuts are read from `data/shortcuts.toml`.
- **The queue:** reordering jobs, and **Jobs at once** (fixed at one). See follow-ups, "Not wired in milestone 1".
- **Cover pictures** are dropped with a warning; carry them as a Matroska attachment.
- **Preview:** a tone-mapped view for HDR sources (preview only), and the frame after the layer being edited shown beside the script editor.
- **Saving on close:** a change made in the last moment before closing a very large project can be lost (follow-ups, milestone 2 review).
- **Startup:** the last folder is probed before the window shows; for very large folders, probe in the background.
- **A stale comment:** `core/encode.py` says Keep HDR "is not wired yet (milestone 2)"; it is.

## Models

- **Transformer architectures** (DAT, HAT, SwinIR, DRCT, ATD…) cannot be converted yet; **multi-frame models** (TSPAN video models) are refused; **ESC** is unknown to spandrel. See follow-ups, "Weight conversion".
- **More catalog entries**, and DinoRex's own models in their own repository (decision 11), added through Settings > Catalog addresses or Amberkit's catalog.
- **Adjustable models** in the style of Topaz Proteus: controls fed as extra input planes, declared in `model.toml` (design notes, "Adjustable models later").

## Later

From the design notes' "Later" list, not planned for the first release:

- More VS filters.
- AMD and Intel GPUs (other vs-mlrt backends).
- HDR10+ and Dolby Vision carried through an encode (follow-ups, "HDR10+ and Dolby Vision").
- Recover Detail's second mode: a band-limited source residual added only where a reliability mask says it is safe (design notes; today's mode is in [recover-detail.md](../how-it-works/recover-detail.md)).
- A theme editor in the app (themes are files today, see [guides/themes.md](../guides/themes.md)), and tuning the Amber theme's colours on real screens.
- Groups sharing some recipe parts (say, tracks and names) while differing in others.
- Not in scope at all: frame interpolation, video editing, macOS.
