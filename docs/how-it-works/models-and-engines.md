# Models and engines

## Models

A model is an `.onnx` file in your models folder (rule 5: ONNX is the model format). Add one from the **Model** layer's **+** button, from **Library > Models > Add a model**, or by copying the file into the folder. **Open folder** in Library > Models shows where it is; Settings > Models & engines > Models folder moves it.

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

Converting `.pth` and `.safetensors` weights to ONNX, the model catalog and full model packages arrive in milestone 5.

## Engines

The GPU does not run the ONNX file directly. TensorRT turns it into an **engine**: a version optimised for your exact GPU, TensorRT version, picture size and precision. Building one takes from a few seconds to a few minutes.

- Engines are a **cache** (rule 5). The first job that needs a model at a picture size queues an engine build ahead of itself; later jobs at that size reuse it.
- The engine's file name records the model's checksum, the size, the precision, the GPU and the TensorRT version. A new GPU, driver-bundled TensorRT or edited model simply builds a new engine; nothing has to be cleared by hand.
- Every new engine is checked on a test picture before it is used. One that gives invalid numbers (NaN or infinity) is refused, with advice on keeping more blocks in 32-bit.
- Engines are kept in Amberkit's data folder under `engines`, or in Settings > Models & engines > Engine cache folder. Deleting them is safe.

### Precision

Settings > Models & engines > Default precision chooses the engine precision for 32-bit models:

- **FP16** (the default): faster, and what most upscaling models are made for. The model is converted to 16-bit float, keeping its overflow-prone blocks in 32-bit.
- **FP32**: slower, for models that misbehave in 16-bit.

A model stored in FP16 always gets an FP16 engine.

## How the model runs

Amberkit runs engines through TensorRT's Python API with the CUDA runtime bindings, from inside the VapourSynth script. Both install from pip on Linux and Windows, so nothing has to be compiled. Two engine sessions work on different frames at once, so copying one frame to the GPU overlaps with running another. On an RTX 4080 Super, PLKSR Mini at 1920×1080 → 3840×2160 runs at about 13.4 fps through the pipeline, about 92% of the engine's own speed.

Why not vs-mlrt: it publishes builds only for Windows, so on Linux it would have to be compiled against TensorRT's headers, and its Windows TensorRT bundle is a 2.7 GB download. The Python route gives the same engines on both systems from one set of pip packages. The model backend sits behind one function (`vs_layers.model`), so another backend can be added later.
