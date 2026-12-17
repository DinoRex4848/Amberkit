# Amberkit

**An open-source media toolkit for Linux and Windows.** Amberkit upscales video with AI models, applies VapourSynth filters, re-encodes, remuxes and fixes metadata, on single files or whole season folders. Each step works alone or chained with the others.

> **Status: early development.** The first working path (model upscaling with a live queue) is done; recipes, filters and the rest are on the way.

## What it does

- **AI upscaling** with TensorRT through vs-mlrt, including Recover Detail. Models are plain ONNX files; engines are built and cached on your machine automatically.
- **VapourSynth filters** such as denoise, deband, sharpen, resize and deinterlace. You can also write your own scripts in the app and save them as reusable filters.
- **Re-encoding** with FFmpeg, including HDR10 support.
- **Remuxing and metadata.** Choose which audio, subtitle, font and chapter tracks to keep, and set track names, titles and filenames across a whole season at once.
- **Batch everything.** Open a folder, check the files, pick a recipe and queue it.

## How it works: recipes

Every job is a source file plus a **recipe** with five parts, always in this order:

| Part | What it holds |
| --- | --- |
| **Video layers** | A stack of filters, models and custom scripts, in any order you like |
| **Tracks** | Which audio and subtitle tracks to keep, their order, flags, names and languages |
| **Encode** | Codec, quality, bit depth, or raw FFmpeg arguments |
| **Metadata** | Output file names and titles |
| **Output** | Container and destination |

Any part can be switched off. Amberkit picks the lightest way to do the job: an in-place metadata edit before a remux, a remux before a re-encode, and FFmpeg alone before VapourSynth.

## Principles

- **Sources are never modified.** Outputs are written alongside the source, checked, and only then put in place.
- **Nothing is lost silently.** If a job would drop HDR, a track or chapters, Amberkit tells you before it starts.
- **Reproducible.** You can always see the exact VapourSynth script and commands a job will run.
- **It just works.** The app installs and manages its own runtime: VapourSynth, vs-mlrt, TensorRT and FFmpeg.

## Stack

- Python core, with no UI code, so everything is also scriptable
- VapourSynth + BestSource + vs-mlrt (TensorRT), piped to FFmpeg
- Web frontend shown in a PySide6 (Qt WebEngine) window

## Platform support

- Linux and Windows
- NVIDIA GPUs for now; other vendors may come later

## Roadmap

0. App shell: the window, both themes, Settings
1. First working path: model upscale plus encode, run from a live queue
2. Recipes and routes: filters, custom scripts, re-encode and remux
3. Preview: before/after comparison and scrubbing
4. Tracks and metadata editors, plus reusing already-upscaled video
5. Model management and conversion (`.pth` / `.safetensors` to ONNX to engine)
6. Installer and first public release

## Development

Milestones 0 (the app shell), 1 (the first working path), 2 (recipes and routes), 3 (the preview) and 4 (tracks and names) are done: open a folder, add a model (.onnx, or .pth / .safetensors weights converted for you), build a recipe from models, Recover Detail and VS filters (or your own VapourSynth script), encode to MKV or MP4 keeping HDR, save recipes and encoder profiles, split files into groups with their own recipes, see each frame before and after the recipe (and after the encoder, with Preview Encode), trim, arrange tracks and rename whole seasons (with titles looked up online if you like), and run it all from a live queue. Finished files can be renamed or retagged later without making their picture again, or edited in place. Each folder remembers its choices. Engines are built on your machine the first time a model is used. Needs an NVIDIA GPU and FFmpeg (MKVToolNix for in-place edits); see the setup guide.

- [Development setup](docs/developer/setup.md) for Linux and Windows. In short, run `scripts/dev-setup.sh` and then `scripts/run.sh`.
- [Architecture overview](docs/developer/architecture.md)
- [All documentation](docs/README.md)
- [Contributor and AI agent rules](AGENTS.md)

## License

[GPL-3.0](LICENSE)
