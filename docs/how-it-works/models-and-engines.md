# Models and engines

## Models

A model is an `.onnx` file in your models folder (rule 5: ONNX is the model format). Add one from the **Model** layer's **+** button, from **Library > Models > Add a model**, or by copying the file into the folder. **Open folder** in Library > Models shows where it is; Settings > Models & engines > Models folder moves it.

Weights straight from training (`.pth`, `.pt`, `.safetensors`, `.ckpt`) can be added the same way: they are converted to ONNX first (see [Converting weights](#converting-weights)).

Amberkit reads what it needs from the file itself:

- **Scale**, from the model's last DepthToSpace block or from fixed sizes in the graph.
- **Precision** of the stored model: 16-bit (FP16) or 32-bit (FP32) float.
- **Blocks to keep in 32-bit.** Models with Mish activations, such as PLKSR, overflow in 16-bit float; these blocks are kept in 32-bit automatically.

A model can also live in its own folder with a `model.toml` beside the `.onnx`, which overrides what Amberkit would guess:

```toml
[model]
name = "PLKSR Mini V2"
scale = 2

[precision]
fp32_islands = "mish"   # "softplus" (default for Mish models), "mish", or "" for none

[io]
multiple_of = 1          # width and height must be a multiple of this
```

The model catalog arrives in milestone 5.

## Converting weights

Adding a `.pth`, `.pt`, `.safetensors` or `.ckpt` file queues a **conversion**. It takes a few seconds and runs on the CPU:

1. The weights are read. Checkpoints from trainers such as neosr and traiNNer keep them under `params_ema` or `params`; Amberkit finds them. `.pth` files are read in PyTorch's safe mode, which loads data only and never runs code from the file.
2. The network is rebuilt. An **architecture adapter** handles architectures that need special care; everything else goes through [spandrel](https://github.com/chaiNNer-org/spandrel), which knows most published upscaling architectures (ESRGAN, Compact, SPAN, PLKSR, DAT, SwinIR and many more).
3. It is exported to ONNX (opset 17, 32-bit, any picture size).
4. The export is run through ONNX Runtime and compared with PyTorch on a test picture. One that does not match is refused.
5. It is saved as a model package: a folder in the models folder holding `model.onnx` and a `model.toml` that records the name, scale, the blocks to keep in 32-bit, and which weights file it came from (with its checksum).

Your weights file is only read; it stays where it is.

### Architecture adapters

An adapter is one small Python file in `src/amberkit/adapters` that recognises an architecture from its weights and builds the network. The first is **PLKSR_Mini**: RealPLKSR without normalisation layers or attention. spandrel would add a GroupNorm layer these weights do not have, so it cannot load them. The adapter builds the network from the weights' own shapes, and replaces one in-place step (which exports as an operator TensorRT handles poorly) with an equivalent split and join.

To add an adapter, write a module with `NAME`, `matches(state_dict)` and `build(state_dict)`, and list it in `adapters/__init__.py`. Adapters are tried before spandrel.

## Engines

The GPU does not run the ONNX file directly. TensorRT turns it into an **engine**: a version optimised for your exact GPU, TensorRT version, picture size and precision. Building one takes from a few seconds to a few minutes.

- Engines are a **cache** (rule 5). The first job that needs a model at a picture size queues an engine build ahead of itself; later jobs at that size reuse it. To build one ahead of time, right-click the model in **Library > Models** and choose **Build engine for** a size: the sizes of the open folder's videos are listed, and 1920×1080.
- Engines are built at TensorRT's highest optimisation level, 5. For PLKSR Mini at 1080p this gives an engine twice as fast as the default level (16 fps against 8 on an RTX 4080 Super). The first build takes about a minute; later builds reuse a timing cache and take seconds.
- The engine's file name records the model's checksum, the size, the precision, the GPU and the TensorRT version. A new GPU, a new TensorRT or an edited model simply builds a new engine; nothing has to be cleared by hand. A driver update alone does not need one.
- The `.json` beside each engine also records the fp32 islands it was built with and the builder level. If either no longer matches (say `fp32_islands` was changed in a model's `model.toml`), the engine is built again.
- Every new engine is checked on a test picture before it is used. One that gives invalid numbers (NaN or infinity) is refused, with advice on keeping more blocks in 32-bit.
- Engines are kept apart from models, in Amberkit's data folder under `engines` (on Linux `~/.local/share/Amberkit/engines`, on Windows `%APPDATA%\Amberkit\engines`), or in Settings > Models & engines > Engine cache folder. **Library > Models > Engines folder** opens it. Each engine has a `.json` beside it saying which model, size, GPU and TensorRT it was built for. Deleting them is safe: they are built again when needed.

### Seeing what is built

Converting gives a model; it does not build an engine, because an engine is for one picture size and the size comes from your videos. To see where a model stands:

- **Library > Models**: each model's card lists the sizes it has engines for, or says it has none yet. While a conversion or an engine build runs, a strip at the top shows it with its current step, the time so far and a progress bar.
- **The Model layer** in the recipe: under the model picker, a line says whether the engine for the selected file's size is ready, being built, or not built yet, with a **Build now** button.
- **The queue** shows engine builds like any job, with their phase and time so far. A toast says when an engine is ready.

TensorRT reports its build in phases. The longest is timing each layer of the model, shown as "step N of M"; the progress bar is a rough guide.

### Precision

Settings > Models & engines > Default precision chooses the engine precision for 32-bit models:

- **FP16** (the default): faster, and what most upscaling models are made for. The model is converted to 16-bit float, keeping its overflow-prone blocks in 32-bit.
- **FP32**: slower, for models that misbehave in 16-bit.

A model stored in FP16 always gets an FP16 engine.

## How the model runs

Amberkit runs engines through TensorRT's Python API with the CUDA runtime bindings, from inside the VapourSynth script. Both install from pip on Linux and Windows, so nothing has to be compiled. Two engine sessions work on different frames at once, so copying one frame to the GPU overlaps with running another. On an RTX 4080 Super, PLKSR Mini at 1920×1080 → 3840×2160 runs at about 13.4 fps through the pipeline, about 92% of the engine's own speed.

Why not vs-mlrt: it publishes builds only for Windows, so on Linux it would have to be compiled against TensorRT's headers, and its Windows TensorRT bundle is a 2.7 GB download. The Python route gives the same engines on both systems from one set of pip packages. The model backend sits behind one function (`vs_layers.model`), so another backend can be added later.

## Names and descriptions

Right-click a model in the Library > **Rename…** to change its name and write a description; both are kept in its `model.toml`. The model's id does not change, so recipes keep finding it, and its engines stay valid (they follow the file's contents, not its name). A bare `.onnx` file in the models folder is moved into a folder of its own the first time it is renamed, so it has a `model.toml` to keep them in.

