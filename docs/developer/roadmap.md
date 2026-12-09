# What's left

Milestones 0 to 5 are done: Amberkit is feature complete for its first release. What remains is collected here, so work can be picked up from any thread. Milestone 6 (distribution) comes last, once the items in "Before the release" are done.

**Working on an item:** read the pages it links to, and where it says *ask first*, talk the design through with DinoRex before writing code. Follow [AGENTS.md](../../AGENTS.md) as always (docs in the same change, Windows checks added to [windows-checks.md](windows-checks.md)). A larger feature gets a review by a different model before it is called done. When an item is finished, delete it here (and its entry in [follow-ups.md](follow-ups.md), if it has one) in the same change.

Not everything here will be done. The order within each section is a suggestion, not a plan.

## Before the release

DinoRex wants these done before milestone 6.

### Groups in the Library (*ask first*)

The Library's lists are flat today. VS filters carry a fixed `category` (Denoise, Size, Detail…) shown as a tag, and recipes are only marked built-in or yours, so the built-in recipes push your own down the list. Wanted: groups you make yourself, so the built-in recipes can be folded away into one group and your own sorted however you like. Questions to settle:

- **Which tabs:** recipes and VS filters for sure; models and encoder profiles too?
- **Where a group is stored** (rule 6, data files): a `group` field in each item's TOML, a subfolder per group, or a separate file listing the groups. A built-in item's group has to be changeable without editing the shipped file.
- **How it looks and works:** collapsible headings, whether groups remember being folded, how an item is moved (drag, or a right-click "Move to group"), and whether the built-ins start in a folded "Built-in" group.
- **How it fits with today's filter categories:** keep them as the default groups, or replace them.

### Loose ends: settings that do nothing yet

Settings still has options marked NOT WIRED. A public release should not, so each is wired or removed. Agreed with DinoRex (2026-12-09):

- **Wire:** Notify me when the queue finishes (a desktop notification, only when Amberkit is not the window in front; a toggle, on by default), When the queue finishes (sleep or shut down), Process priority (jobs), Keep logs for.
- **Remove:** Portable mode, Data folder and Log folder (the portable release makes them pointless), Jobs at once, GPU memory limit (TensorRT can only cap memory while building an engine, not a running model, so the setting would promise too much), GPU (one NVIDIA GPU is the usual case; add a picker when someone with two asks), Tile size (models run on the whole frame; tiling very large inputs would be a feature of its own), Developer options (nothing was ever defined for it).
- **Milestone 6:** Check for updates (it needs releases to check against).

### Small things DinoRex may add

Room for the "little things here and there" found in use. Add them here as they come up.

## Milestone 6: install and public release

Distribution: a release anyone can download and run on Linux and Windows. Decided so far (design notes in `BrainStorming/amberkit/README.md`, decisions 29 and 34 to 38):

- **Completely portable.** A zip for each system. Everything lives in the extracted folder: settings, data, cache, engines, the Python environment and the tools. Nothing goes to `~/.local`, `~/.config`, AppData or Program Files; project files in working folders stay where they are. `core/paths.py` flips its default (the `AMBERKIT_HOME` mechanism already puts everything under one folder), and AGENTS.md rule 10 is reworded to match. An install folder that cannot be written to (unzipped into Program Files) gets a plain message.
- **A launcher `.exe` on Windows**, so Amberkit starts with a double-click rather than a script.
- **Linux: portable, but in the application menu.** DinoRex wants the extracted folder to stay self-contained and Amberkit to still show up in the desktop's application search. The likely shape: a launcher script in the folder, and on first run an offer ("Add Amberkit to the application menu?") that writes a `.desktop` entry and its icon to `~/.local/share/applications` (and `~/.local/share/icons`), pointing at the folder. Settings gets a way to remove it, and a moved folder updates the entry on the next start. This would be the one thing written outside the folder, and only when asked. An AppImage was the other option considered; it is less of a fit, because Amberkit writes its environment, tools and engines next to itself. To confirm with DinoRex when milestone 6 starts.
- **The Python environment is built on first run with uv**, from the pinned lock file: a small zip, needing the internet once.
- **A dependency manager** on first run fetches what is not shipped, asking first ("You need these, download them?"): **TensorRT and the CUDA libraries**, FFmpeg, MKVToolNix, VapourSynth and its plugins as needed. The convert extra (PyTorch, about 1 GB) is fetched only when someone first adds `.pth` / `.safetensors` weights.
- **Plugins your own VS filters need**: installed from inside the app, see below.
- **A pinned runtime** (rule 11): each release names exact versions of VapourSynth, vs-mlrt, TensorRT and FFmpeg. Settings > Tools & runtime then gets its "Managed FFmpeg" choice (`core/tools.py`, `settings.toml` say it arrives with the installer).
- **Starter recipes** checked, and **docs** for users (installing, first run, troubleshooting).

### Plugins for your own VS filters (decided, decision 38)

DinoRex's own VS filters, made while refining an upscale workflow, use VapourSynth plugins and Python modules that Amberkit does not ship (one needs vsjetpack). They work on the development machine only because the extra packages were installed into its environment by hand. A user should never hit that wall: a filter that needs something missing gets it from inside the app.

What exists today: a filter lists the plugin namespaces it needs (`requires = ["knlm"]`, *Needs plugins* in the script editor), and a job whose plugin is missing is refused before it starts, naming the plugin. The plugins themselves are Python wheels (`vapoursynth-knlmeanscl` and so on) at exact versions in `pyproject.toml`: the `runtime` extra for the built-in filters, and the optional `vsjetpack` extra for Deep Clean.

Decided with DinoRex:

- **A filter names its packages.** Beside `requires` (the namespaces, still checked before a job), a filter lists the Python packages it needs, with versions (`packages = ["vsjetpack==3.0.0", "vapoursynth-vszip==24.0.0"]`). This is the more capable choice: it covers Python modules such as vsjetpack, which are imported rather than loaded as a plugin, as well as plugins. The script editor gets a box for it beside *Needs plugins*.
- **The app asks, then installs.** When a filter is added, imported or opened, or before a job, a missing package gets one prompt (rule 16): "This filter needs vsjetpack, vszip and mvtools. Install them?". They are installed into Amberkit's environment with uv.
- **Added packages are written down.** A data file (in `data/`) records every package a user added and which filters asked for it. Rebuilding the environment from the lock file removes anything not in it, so these are put back after every rebuild or update. They sit outside the pinned set (rule 11), so an update also checks they still load, and says which do not.
- **A plugins folder** in the install folder, for what is not on PyPI: a `.so` / `.dll` (loaded with `core.std.LoadPlugin`) and plain `.py` script modules.
- **Sharing a filter carries its package list,** so whoever imports it is asked the same question and gets the same packages.
- **Deep Clean's `vsjetpack` extra** becomes a download on first use, through the same prompt, like the convert extra.

Still open: where the prompt lives when a package fails to install (no internet, no wheel for this system), and whether a package one filter needs at one version can clash with another filter's.

Release checks:

- Run the whole [Windows checklist](windows-checks.md) on Windows.
- The items marked for the release in [follow-ups.md](follow-ups.md): G-Sync dropping the monitor to about 50 Hz on Windows, checking the Advanced encoder allowlist against the pinned FFmpeg, and variable-frame-rate sources (warn, or keep their timestamps).

## Unfinished in the app

Smaller gaps in what exists. Details in [follow-ups.md](follow-ups.md) where linked.

- **Keyboard shortcuts:** rebinding, clash warnings, export and import. Settings > Keyboard says they are still to come; every shortcut in `data/shortcuts.toml` already works.
- **The queue:** reordering jobs, and **Jobs at once** (fixed at one). See follow-ups, "Not wired in milestone 1".
- **Cover pictures** are dropped with a warning; carry them as a Matroska attachment.
- **Preview:** a tone-mapped view for HDR sources (preview only), and the frame after the layer being edited shown beside the script editor.
- **Saving on close:** a change made in the last moment before closing a very large project can be lost (follow-ups, milestone 2 review).
- **Startup:** the last folder is probed before the window shows; for very large folders, probe in the background.
- **Which side holds a job back, during a job:** the encoder benchmark (right-click Encode) measures the encoder alone, beside each model's benchmark. A job could also show live whether VapourSynth or FFmpeg is waiting on the other.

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
- Groups sharing some recipe parts (say, tracks and metadata) while differing in others.
- Not in scope at all: frame interpolation, video editing, macOS.
