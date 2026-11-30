"""Converting model weights (.pth, .safetensors) to ONNX.

Rule 5: ONNX is the model format. Weights from training are converted once
into a model package in the models folder:

    models/<model-id>/model.onnx     32-bit float, any picture size
    models/<model-id>/model.toml     name, scale, fp32 islands, and where it came from

The network is rebuilt from the weights by an architecture adapter
(``amberkit.adapters``) when there is one for it, otherwise by spandrel,
which knows most published upscaling architectures. The export is checked
against PyTorch with ONNX Runtime before the package is saved.

Needs the ``convert`` extra (CPU PyTorch, spandrel, ONNX Runtime); this module
imports them only inside its functions.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any, Callable

import tomli_w

from .models import ModelError, file_hash

WEIGHT_EXTENSIONS = {".pth", ".pt", ".safetensors", ".ckpt"}
OPSET = 17
#: Keys trainers use for the weights inside a checkpoint, in order of preference.
STATE_KEYS = ("params_ema", "params-ema", "params", "state_dict", "model", "net_g")


def is_weights(path: Path) -> bool:
    return path.suffix.lower() in WEIGHT_EXTENSIONS


def available() -> bool:
    try:
        import spandrel  # noqa: F401
        import torch  # noqa: F401
    except ImportError:
        return False
    return True


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "model"


def load_state_dict(path: Path) -> dict[str, Any]:
    import torch

    try:
        if path.suffix.lower() == ".safetensors":
            from safetensors.torch import load_file

            checkpoint: Any = load_file(str(path))
        else:
            # weights_only: a checkpoint is data, never code to run.
            checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    except Exception as exc:  # torch raises many kinds for a bad or unsafe file
        raise ModelError(f"{path.name} could not be read as model weights ({exc}).") from exc
    if isinstance(checkpoint, dict):
        for key in STATE_KEYS:
            value = checkpoint.get(key)
            if isinstance(value, dict) and value:
                checkpoint = value
                break
    if not isinstance(checkpoint, dict):
        raise ModelError(f"{path.name} does not hold a set of weights Amberkit can read.")
    out = {}
    for name, tensor in checkpoint.items():
        if hasattr(tensor, "shape"):
            out[name] = tensor.float() if tensor.is_floating_point() else tensor
    if not out:
        raise ModelError(f"{path.name} holds no weights.")
    return out


def strip_prefixes(state_dict: dict[str, Any]) -> dict[str, Any]:
    """Names without the wrappers training adds (``module.``, ``_orig_mod.``, ``model.``)."""
    return {re.sub(r"^(module\.|model\.|_orig_mod\.)", "", k): v for k, v in state_dict.items()}


def build(state_dict: dict[str, Any]) -> Any:
    """The network for these weights: from an adapter if one matches, else from spandrel.

    Both the names as saved and the names without training wrappers are tried: in old ESRGAN files,
    ``model.0.weight`` is the architecture's own name, not a wrapper.
    """
    from torch import nn

    from ..adapters import Built, find

    stripped = strip_prefixes(state_dict)
    tries = [state_dict] if stripped.keys() == state_dict.keys() else [state_dict, stripped]
    for sd in reversed(tries):
        adapter = find(sd)
        if adapter is not None:
            try:
                return adapter.build(sd)
            except Exception as exc:
                raise ModelError(f"These look like {adapter.NAME} weights, but they do not fit it ({exc}).") from exc

    from spandrel import ModelLoader, UnsupportedModelError

    descriptor = None
    for sd in tries:
        try:
            descriptor = ModelLoader().load_from_state_dict(sd)
            break
        except UnsupportedModelError:
            continue
        except Exception as exc:
            raise ModelError(f"The weights could not be loaded ({exc}).") from exc
    if descriptor is None:
        raise ModelError("Amberkit does not know this model's architecture. Converting it needs an architecture "
                         "adapter (see docs/how-it-works/models-and-engines.md).")
    if descriptor.input_channels != 3 or descriptor.output_channels != 3:
        raise ModelError("Only models that take and give a colour (RGB) picture can be used.")
    model = descriptor.model.eval()
    islands = "softplus" if any(isinstance(m, nn.Mish) for m in model.modules()) else ""
    return Built(model, descriptor.architecture.name, int(descriptor.scale), fp32_islands=islands)


def export(model: Any, target: Path, log: Callable[[str], None]) -> None:
    import warnings

    import torch

    dummy = torch.rand(1, 3, 64, 64)
    axes = {"input": {0: "batch", 2: "height", 3: "width"}, "output": {0: "batch", 2: "height", 3: "width"}}
    with torch.inference_mode(), warnings.catch_warnings():
        warnings.simplefilter("ignore")
        # The TorchScript exporter gives the plain operator set TensorRT parses best.
        torch.onnx.export(model, (dummy,), str(target), export_params=True, opset_version=OPSET,
                          do_constant_folding=True, input_names=["input"], output_names=["output"],
                          dynamic_axes=axes, dynamo=False)
    log(f"Exported to ONNX (opset {OPSET}).")


def export_dynamo(model: Any, target: Path, log: Callable[[str], None]) -> None:
    """Export with PyTorch's newer exporter, which keeps the picture size open where the classic one fixes it
    (some architectures compute sizes in ways the classic tracer bakes in)."""
    import inspect
    import warnings

    import torch

    height = torch.export.Dim("height", min=16, max=8192)
    width = torch.export.Dim("width", min=16, max=8192)
    arg = next(iter(inspect.signature(model.forward).parameters))
    with torch.inference_mode(), warnings.catch_warnings():
        warnings.simplefilter("ignore")
        torch.onnx.export(model, (torch.rand(1, 3, 64, 64),), str(target), dynamo=True, opset_version=max(OPSET, 18),
                          input_names=["input"], output_names=["output"], dynamic_shapes={arg: {2: height, 3: width}},
                          external_data=False)  # one file: Amberkit does not read weights kept beside it
    log("Exported to ONNX with PyTorch's newer exporter.")


#: Architectures whose attention windows tie the export to one picture size (milestone 5 found DAT and HAT).
TRANSFORMERS = ("DAT", "HAT", "SwinIR", "Swin2SR", "DRCT", "ATD", "SRFormer", "RGT", "HMA")


def checked(model: Any, onnx_path: Path, scale: int, log: Callable[[str], None]) -> None:
    """``check``, with whatever ONNX Runtime raises said as a ModelError."""
    try:
        check(model, onnx_path, scale, log)
    except ModelError:
        raise
    except Exception as exc:  # noqa: BLE001 - ONNX Runtime's own errors (a size baked into the export)
        raise ModelError(f"The exported model does not run at another picture size ({str(exc).splitlines()[0][:160]}).")


def check(model: Any, onnx_path: Path, scale: int, log: Callable[[str], None]) -> None:
    """Refuse an export that is malformed or does not compute what PyTorch computes."""
    import numpy as np
    import onnx
    import onnxruntime as ort
    import torch

    graph = onnx.load(str(onnx_path))
    onnx.checker.check_model(graph)
    custom = sorted({n.domain for n in graph.graph.node if n.domain})
    if custom:
        raise ModelError(f"The export uses operators TensorRT cannot run ({', '.join(custom)}).")
    # A size unlike the trace size proves the picture size is free.
    torch.manual_seed(0)
    sample = torch.rand(1, 3, 72, 136)
    with torch.inference_mode():
        reference = model(sample).float().numpy()
    session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    result = session.run(["output"], {"input": sample.numpy()})[0]
    if result.shape != (1, 3, 72 * scale, 136 * scale):
        raise ModelError(f"The exported model gives a {result.shape[3]}×{result.shape[2]} picture from 136×72; "
                         f"a {scale}× model should give {136 * scale}×{72 * scale}.")
    diff = float(np.abs(result - reference).max())
    if not np.isfinite(result).all() or diff > 1e-3:
        raise ModelError(f"The exported model does not match the original (largest difference {diff:.1e}).")
    log(f"Checked against PyTorch: largest difference {diff:.1e}.")


def convert(weights: Path, models_folder: Path, log: Callable[[str], None] = print,
            extra: dict[str, Any] | None = None, model_id: str = "") -> Path:
    """Convert ``weights`` into a model package in ``models_folder``. Returns the package folder. ``extra``
    adds to the manifest's tables (a catalog download's name, author, licence and source), and ``model_id``
    names the package instead of the file."""
    log(f"Reading {weights.name}.")
    state_dict = load_state_dict(weights)
    built = build(state_dict)
    params = sum(p.numel() for p in built.model.parameters())
    log(f"Recognised {built.arch}, {built.scale}×, {params:,} parameters.")

    model_id = model_id or slug(weights.stem)
    target = models_folder / model_id
    digest = file_hash(weights)
    if target.exists():
        manifest = target / "model.toml"
        if manifest.is_file() and digest in manifest.read_text(encoding="utf-8"):
            log("This model is already converted.")
            return target
        raise ModelError(f"A model called {model_id} is already in the models folder. Rename the file or remove "
                         "the old model first.")

    work = models_folder / f".{model_id}.partial"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    try:
        export(built.model, work / "model.onnx", log)
        exporter = {"exporter": "torchscript", "opset": OPSET}
        try:
            checked(built.model, work / "model.onnx", built.scale, log)
        except ModelError as first:
            log(f"{first} Trying PyTorch's newer exporter.")
            try:
                (work / "model.onnx").unlink(missing_ok=True)
                export_dynamo(built.model, work / "model.onnx", log)
                checked(built.model, work / "model.onnx", built.scale, log)
                exporter = {"exporter": "dynamo", "opset": max(OPSET, 18)}
            except Exception as second:  # noqa: BLE001 - said in plain words below
                if built.arch in TRANSFORMERS:
                    raise ModelError(f"{built.arch} is a transformer architecture: its export ties it to one picture "
                                     "size, so Amberkit cannot convert it yet. Use a model of another architecture, "
                                     "or an ONNX export made for one fixed size.") from None
                raise ModelError(f"{first} The newer exporter did not manage either ({str(second).splitlines()[0][:160]}).") from None
        manifest = {
            "model": {"id": model_id, "name": weights.stem, "scale": built.scale, "arch": built.arch},
            "io": {"color": "rgb", "multiple_of": 1},
            "precision": {"default": "fp16", "fp32_islands": built.fp32_islands},
            # How the ONNX was made, so it can be made again (rule 2).
            "source": {"weights": weights.name, "sha256": digest, "converter": "amberkit", **exporter},
        }
        for table, values in (extra or {}).items():
            if isinstance(values, dict):
                manifest.setdefault(table, {}).update(values)
        header = "# Made by Amberkit from model weights. See docs/how-it-works/models-and-engines.md.\n\n"
        (work / "model.toml").write_text(header + tomli_w.dumps(manifest), encoding="utf-8")
        work.rename(target)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    log(f"Saved as the model {manifest['model']['name']}. It is ready to use; its engine is built the first time a job "
        "needs it.")
    return target
