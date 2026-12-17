# Models and engines

## Models

A model is an `.onnx` file in your models folder (rule 5: ONNX is the model format). Add one from the **Model** layer's **+** button, from **Library > Models > Add a model**, or by copying the file into the folder. **Open folder** in Library > Models shows where it is; Settings > Models & engines > Models folder moves it.

Weights straight from training (`.pth`, `.pt`, `.safetensors`, `.ckpt`) can be added the same way: they are converted to ONNX first (see [Converting weights](#converting-weights)).

Amberkit reads what it needs from the file itself:

- **Scale**, from the model's last DepthToSpace block or from fixed sizes in the graph.
- **Precision** of the stored model: 16-bit (FP16) or 32-bit (FP32) float.
- **Blocks to keep in 32-bit.** Models with Mish activations, such as PLKSR, overflow in 16-bit float; these blocks are kept in 32-bit automatically.

A model can also live in its own folder (a **model package**) with a `model.toml` beside the `.onnx`, which overrides what Amberkit would guess. Converted and downloaded models are packages.

```toml
[model]
id = "plksr-mini-v2"       # the folder's name is used when there is none
name = "PLKSR Mini V2"
scale = 2
description = "Your own words, shown on its card (Rename… edits it)."
author = "DinoRex"         # shown on its card
license = "CC-BY-4.0"      # shown on its card
arch = "PLKSR_Mini"        # recorded by a conversion

[precision]
fp32_islands = "mish"      # "softplus" (default for Mish models), "mish", or "" for none

[io]
multiple_of = 1            # width and height must be a multiple of this

[source]                   # recorded by Amberkit: how the ONNX was made, so it can be made again (rule 2)
weights = "PLKSR_Mini_V2.safetensors"
sha256 = "…"               # of the weights (or of the downloaded file)
catalog = "…"              # for a catalog download: its id and address
```

Every key is optional except where Amberkit cannot tell (the scale of a model whose graph does not show it).

## The catalog

**Library > Models > Catalog** lists models you can download. Nothing in it ships with Amberkit: a model downloads from its author's own release when you ask for it.

1. Pick a model and press **Download…**. Its **license** is shown first, with links to the license and the model's page. Some models are free for non-commercial use only (licenses with NC, such as CC BY-NC-SA); the license is the author's, so read it before using the model. Nothing downloads until you accept.
2. The download shows in the queue. It is saved under the model's id (never a name taken from the address), and checked against the size and SHA-256 the catalog gives; a file that does not match is thrown away. A download that stops early says so, and an address that no longer answers says the catalog needs updating. If the catalog's entry changed between showing its license and the download (a different file or license), the download is refused and the catalog asks to be opened again.
3. Weights (`.pth`, `.safetensors`) are then converted to ONNX, as when you add them yourself (this needs the convert extra); an `.onnx` file is added as it is, with the scale the catalog gives.
4. The model package's `model.toml` records its author, license, page and where it came from (catalog id, address, checksum). The catalog then shows it as **In your models**.

Amberkit's own catalog (`src/amberkit/data/catalog.toml`) starts with models whose licenses and downloads were checked:

| Model | Scale | For | License |
| --- | --- | --- | --- |
| Real-ESRGAN x4plus, x2plus | 4×, 2× | photos and real-world pictures (heavy) | BSD-3-Clause |
| Real-ESRGAN x4plus anime 6B | 4× | anime illustrations and stills | BSD-3-Clause |
| realesr-animevideov3 | 4× | anime video, very fast | BSD-3-Clause |
| realesr-general-x4v3 | 4× | general, fast | BSD-3-Clause |
| 2x-AnimeSharpV4, and its Fast version | 2× | anime | CC BY-NC-SA 4.0 |

**More catalogs.** Settings > Models & engines > **Catalog addresses** takes the addresses (https) of more catalog files, separated by spaces or commas, such as a models repository's. They are read when the catalog opens, following redirects only to https addresses; one that cannot be read (or is not a catalog) is named at the top, and the rest still show. A model id already listed is not listed again.

### Catalog file format

TOML, with one `[[model]]` table per model:

```toml
format = 1

[[model]]
id = "my-model-2x"                 # lower-case letters, digits, . _ - (not ending in a dot, nor a Windows device name
                                   # such as con or nul); the model package's folder and the download's file name
name = "My Model 2x"
author = "Me"
scale = 2                          # 1, 2, 3, 4 or 8; used for an .onnx whose graph does not show it
description = "What it is good for."
license = "CC-BY-4.0"              # required: shown before downloading
license_url = "https://..."        # optional links (https)
page = "https://..."
url = "https://.../my-model.safetensors"   # https; .onnx, or weights (.pth, .pt, .safetensors, .ckpt)
size = 12345678                    # bytes, exactly
sha256 = "64 hexadecimal characters"
```

Amberkit skips entries missing an HTTPS address, a size, a SHA-256 checksum, or a license and explains why. Both catalogs and `model.toml` files can still use the older keys `licence` and `licence_url`.

## Converting weights

Adding a `.pth`, `.pt`, `.safetensors` or `.ckpt` file queues a **conversion**. It takes a few seconds and runs on the CPU:

1. The weights are read. Checkpoints from trainers such as neosr and traiNNer keep them under `params_ema` or `params`; Amberkit finds them. `.pth` files are read in PyTorch's safe mode, which loads data only and never runs code from the file.
2. The network is rebuilt. An **architecture adapter** handles architectures that need special care; everything else goes through [spandrel](https://github.com/chaiNNer-org/spandrel), which knows most published upscaling architectures (ESRGAN, Compact, SPAN, PLKSR, DAT, SwinIR and many more).
3. It is exported to ONNX (opset 17, 32-bit, any picture size). Some architectures compute sizes in a way the classic exporter fixes to the test picture's size; when the check below finds that, PyTorch's newer exporter is tried instead (opset 18), which keeps the size open. The `model.toml` records which exporter and opset were used.
4. The export is run through ONNX Runtime and compared with PyTorch on a test picture. One that does not match is refused.
5. It is saved as a model package: a folder in the models folder holding `model.onnx` and a `model.toml` that records the name, scale, the blocks to keep in 32-bit, and which weights file it came from (with its checksum).

Your weights file is only read; it stays where it is.

### Architectures

Tried in milestone 5, from weights to a checked engine:

| Architecture | Examples | Result |
| --- | --- | --- |
| ESRGAN (RRDBNet) | Real-ESRGAN x4plus, x2plus, x4plus anime 6B | Converts |
| Compact (SRVGGNet) | realesr-animevideov3, realesr-general-x4v3 | Converts |
| RCAN | 2x-AnimeSharpV4 and its Fast version | Converts |
| SPAN | 2xBHI_small_span | Converts |
| PLKSR_Mini | PLKSR Mini V2 | Converts (through its adapter) |
| MoSR | 2xAoMR_mosr | Converts, with the newer exporter |
| DAT, HAT (and other transformers: SwinIR, DRCT, ATD…) | 4xBHI_dat2, 4xBHI_small_hat-l | **Not yet.** Their attention windows tie the export to one picture size; Amberkit says so. |
| ESC | 2xBHI_small_esc | Not known to spandrel 0.4.2: needs an adapter |

Multi-frame models (several frames in, such as TSPAN video models) cannot be used yet, whatever their format.

### Architecture adapters

An adapter is one small Python file in `src/amberkit/adapters` that recognizes an architecture from its weights and builds the network. The first is **PLKSR_Mini**: RealPLKSR without normalization layers or attention. spandrel would add a GroupNorm layer these weights do not have, so it cannot load them. The adapter builds the network from the weights' own shapes, and replaces one in-place step (which exports as an operator TensorRT handles poorly) with an equivalent split and join.

To add an adapter, write a module with `NAME`, `matches(state_dict)` and `build(state_dict)`, and list it in `adapters/__init__.py`. Adapters are tried before spandrel.

## Engines

The GPU does not run the ONNX file directly. TensorRT turns it into an **engine**: a version optimized for your exact GPU, TensorRT version, picture size and precision. Building one takes from a few seconds to a few minutes.

- Engines are a **cache** (rule 5). The first job that needs a model at a picture size queues an engine build ahead of itself; later jobs at that size reuse it. To build one ahead of time, right-click the model in **Library > Models** and choose **Build engine for** a size: the sizes of the open folder's videos are listed, and 1920×1080.
- Engines are built at TensorRT's highest optimization level, 5. For PLKSR Mini at 1080p this gives an engine twice as fast as the default level (16 fps against 8 on an RTX 4080 Super). The first build takes about a minute; later builds reuse a timing cache and take seconds.
- The engine's file name records the model's checksum, the size, the precision, the GPU and the TensorRT version. A new GPU, a new TensorRT or an edited model simply builds a new engine; nothing has to be cleared by hand. A driver update alone does not need one.
- The `.json` beside each engine also records the fp32 islands it was built with and the builder level. If either no longer matches (say `fp32_islands` was changed in a model's `model.toml`), the engine is built again.
- Every new engine is **checked before it is used**. A test picture (gradients, edges and fine detail) goes through it, and a crop of the same picture goes through the model itself, run on the CPU by ONNX Runtime in the model's own precision. The inside of the crop is compared (a model sees past a crop's edges, so its border is left out); the crop keeps the CPU's part to a second or two even for heavy models, and is placed on a 64-pixel grid so models that work in windows (transformers) see the same windows. A working 16-bit engine differs by about 0.001 on average (on a 0 to 1 scale); more than 0.03 means the engine is wrong. The log says how close it came. An engine that gives invalid numbers (NaN or infinity) is refused.
- **Automatic precision fallback.** When a 16-bit engine of a 32-bit model does not match (blocks that overflow in 16-bit, which Amberkit does not know of for that model), it is built again in 32-bit, slower but right, and the log says so. Its `.json` records `built_as = "fp32"`, the model's details list it as FP32, and later engines of that model on the same GPU and TensorRT are built in 32-bit right away. A model that takes only one fixed picture size, or one ONNX Runtime cannot run, is checked for invalid numbers only, and the log says why.
- Engines are kept apart from models, in Amberkit's data folder under `engines` (on Linux `~/.local/share/Amberkit/engines`, on Windows `%APPDATA%\Amberkit\engines`), or in Settings > Models & engines > Engine cache folder. **Library > Models > Engines folder** opens it. Each engine has a `.json` beside it saying which model, size, GPU and TensorRT it was built for. Deleting them is safe: they are built again when needed.

### Seeing what is built

Converting gives a model; it does not build an engine, because an engine is for one picture size and the size comes from your videos. To see where a model stands:

- **Library > Models**: each model's card lists the engines built for it (a size, or *any size up to* one for a dynamic engine), with their benchmark speeds, and its author and license when its `model.toml` says. While a conversion, download or engine build runs, a strip at the top shows it with its current step, the time so far and a progress bar.
- **The Model layer** in the recipe: under the model picker, a line says whether the engine for the selected file's size is ready, being built, or not built yet, with a **Build now** button.
- **The queue** shows engine builds like any job, with their phase and time so far. A toast says when an engine is ready.

TensorRT reports its build in phases. The longest is timing each layer of the model, shown as "step N of M"; the progress bar is a rough guide.

### Dynamic engines

Settings > Models & engines > **Engine shapes**:

- **Static** (the default) builds an engine for each picture size. It is the fastest way, and a folder of one size needs one build.
- **Dynamic** builds one engine per model that takes any size from 64×64 up to 1920×1088, or up to the largest size it is built for if that is bigger (sizes are rounded up to a multiple of 8). A folder of mixed sizes (DVD, 720p and 1080p episodes) then needs one build. It is tuned for the size it was first built for and runs other sizes a little slower. The file name says `dyn1920x1088` instead of one size. A picture with a side under 64 pixels gets an engine of its own size instead.

**Right-click a model > Build a dynamic engine** (or the button in its details) builds one by hand, whatever the setting says: it covers 1920×1088, or the largest open file when that is larger.

A job uses an engine built for exactly its size when there is one, and otherwise a dynamic engine that takes the size (the smallest one that does), whichever Engine shapes is chosen: the setting decides what is built when neither exists. With Dynamic, a size larger than every dynamic engine builds a new one that covers it. To go back to an engine per size after building a dynamic one, delete the model's engines.

### A model's details

**Open…** in a model's right-click menu, or a double-click on its card, shows its details: what it is (scale, architecture, precision), who made it and its license, with links to the license, its page and where it was downloaded from (for catalog downloads), where its file is (**Show in folder**), and the engines built for it on this computer with their benchmark speeds. Engines that a job would not use now (built on another GPU or TensorRT, or at the other precision) are grayed out. Its buttons build a dynamic engine, benchmark it, delete its engines, or rename it.

### Benchmark, deleting, and clearing engines

Right-click a model in **Library > Models**:

- **Benchmark at** a size (the open folder's sizes, and 1920×1080) queues timing the model at that size, building its engine first if needed. It runs a test picture through the engine for a few seconds and reports frames per second, copies to and from the GPU included, through the model alone (decoding, filters and encoding are not counted). The speed shows on the model's card; a dynamic engine keeps one per size. The encoder's side is measured by the encoder benchmark (right-click the Encode card; see [The encoder benchmark](video-pipeline.md#the-encoder-benchmark)), which shows the two side by side.
- **Delete its engines** removes the engines built for that model; they are built again when a job needs them.
- **Delete** removes the model from your models folder (its package folder, or its `.onnx` file) with its engines, after asking. A model a waiting or running job uses cannot be deleted: cancel the job first.

The **Engines** button in Library > Models shows the engine cache's size and clears every engine (and the timing caches), after asking. Clearing waits while an engine build, a benchmark or a job using a model is in the queue, waiting or running.

A file that cannot be removed (on Windows, usually one a program still has open) stops a delete with a message naming it. A model is deleted in one step, so it is either still there whole or gone; engines left behind by a model that is gone are never used, and Engines clears them.

### Precision

Settings > Models & engines > Default precision chooses the engine precision for 32-bit models:

- **FP16** (the default): faster, and what most upscaling models are made for. The model is converted to 16-bit float, keeping its overflow-prone blocks in 32-bit.
- **FP32**: slower, for models that misbehave in 16-bit.

A model stored in FP16 always gets an FP16 engine. A 32-bit model whose 16-bit engine does not match it is built in FP32 by itself (see the check above).

### Models Amberkit cannot run

A model must take one RGB picture (3 channels) and give one back. **Multi-frame** models, which take several frames at once (15 channels for 5 frames, as some video models do), are refused when added, saying so; they are not supported yet.

## How the model runs

Amberkit runs engines through TensorRT's Python API with the CUDA runtime bindings, from inside the VapourSynth script. Both install from pip on Linux and Windows, so nothing has to be compiled. A single TensorRT execution context (`trt_runtime.Runner`) runs inference on a compute stream while copying the previous frame's result back to pinned host memory on a separate transfer stream, using two sets of I/O buffers instead of two execution contexts (roughly half the VRAM, and no GPU contention between contexts). VapourSynth runs one call of a ModifyFrame filter at a time, so the frames are dealt out in turn to one filter per slot (even frames to one, odd to the other) and woven back into order (`vs_layers.model`); each slot allocates its output with `core.create_video_frame` (avoiding a 50 MB copy-on-write of blank zeros at 4K) and waits with blocking CUDA event sync (`cudaEventBlockingSync` / `cudaDeviceScheduleBlockingSync`) so waiting threads sleep at 0% CPU instead of busy-spinning cores away from the encoder or CPU filters. On an RTX 4080 Super, PLKSR Mini V2 at 1920×1080 → 3840×2160 runs at about 15.6 fps through the model and 4K YUV420P10 conversion (~15.1 fps end-to-end with SVT-AV1 preset 4), using under one CPU core and ~1.36 GB of VRAM (against ~2.56 GB with two contexts). A dynamic engine is about 12% slower than a static one for the same model and size (71 against 63 ms a frame).

Why not vs-mlrt: it publishes builds only for Windows, so on Linux it would have to be compiled against TensorRT's headers, and its Windows TensorRT bundle is a 2.7 GB download. The Python route gives the same engines on both systems from one set of pip packages. The model backend sits behind one function (`vs_layers.model`), so another backend can be added later.

## Names and descriptions

Right-click a model in the Library > **Rename…** to change its name and write a description; both are kept in its `model.toml`. The model's id does not change, so recipes keep finding it, and its engines stay valid (they follow the file's contents, not its name). A bare `.onnx` file in the models folder is moved into a folder of its own the first time it is renamed, so it has a `model.toml` to keep them in.

