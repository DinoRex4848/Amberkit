# Bringing your own model

Amberkit runs upscaling models as ONNX (rule 5), turned into a TensorRT engine for your GPU. You can bring a model three ways.

## 1. Download one from the catalog

**Library > Models > Catalog** lists models whose downloads and licences were checked. Pick one, read its licence, and download it: it is checked, converted if need be, and added. See [The catalog](../how-it-works/models-and-engines.md#the-catalog).

## 2. Add weights from training (`.pth`, `.safetensors`)

**Library > Models > Import** (or the **+** in a Model layer) takes weights straight from a trainer such as neosr or traiNNer. Amberkit rebuilds the network, exports it to ONNX, checks the export against PyTorch, and saves a model package. Most published architectures work (ESRGAN, Compact, RCAN, SPAN, MoSR, PLKSR…); transformers (DAT, HAT, SwinIR) cannot be converted yet. See [Converting weights](../how-it-works/models-and-engines.md#converting-weights) and the [architectures tried](../how-it-works/models-and-engines.md#architectures).

An architecture Amberkit does not know needs an **adapter**: one small Python file that recognises its weights and builds the network. See [Architecture adapters](../how-it-works/models-and-engines.md#architecture-adapters).

## 3. Add an `.onnx` file

An ONNX model is copied into your models folder as it is. Amberkit reads its scale and precision from the graph. If it cannot tell the scale, or the model needs something special (blocks kept in 32-bit, a size rule), put it in a folder with a `model.toml`: see [the manifest](../how-it-works/models-and-engines.md#models). It must take one RGB picture and give one back; multi-frame models are refused.

## Then

- The first job at a picture size builds the model's **engine** (seconds to a few minutes), and checks it against the model run on the CPU. **Right-click > Build engine for** builds one ahead of time; **Benchmark at** a size tells how fast the model runs.
- With many picture sizes in one folder, Settings > Models & engines > **Engine shapes > Dynamic** builds one engine for all of them; **Right-click > Build a dynamic engine** builds one now, whatever the setting.
- **Open…** (or a double-click) shows the model's details: its licence and links, its file, and its engines with their speeds.
- **Rename…** gives a model a name and a description; **Delete** removes it with its engines.

## Sharing your models

A catalog is a TOML file listing models with their download address, size, checksum and licence. Publish one (in a models repository, for example) and anyone can add its address in Settings > Models & engines > Catalog addresses. See [Catalog file format](../how-it-works/models-and-engines.md#catalog-file-format).
