"""TensorRT engines: built from a model's ONNX on this computer, kept as a cache.

Rule 5: engines are a cache. One is built for each model, picture size and
precision a job needs, and kept under a name that also records the GPU and
the TensorRT version, so a GPU or TensorRT change simply builds a new one.
Its ``.json`` also records the fp32 islands and builder level, and an engine
whose record differs from the model's is built again.

TensorRT 11 takes precision from the ONNX graph rather than a build flag. A
16-bit engine from a 32-bit model is made by converting the graph to 16-bit
float, keeping the blocks that overflow in 16-bit (the Mish activations of
PLKSR-style models) in 32-bit float: the model's "fp32 islands".

Building needs TensorRT, so this module imports it only inside the functions
that build, and the rest of the core loads without it.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import paths
from .models import Model, file_hash

#: Builder effort, 0 to 5. Level 5 searches the most kernels: for PLKSR Mini at 1080p it gives
#: engines twice as fast as TensorRT's default of 3 (16 fps against 8 on an RTX 4080 Super).
#: The timing cache keeps later builds quick.
OPTIMIZATION_LEVEL = 5
WORKSPACE_GIB = 8


class EngineError(RuntimeError):
    pass


def cache_dir(setting: str = "") -> Path:
    return Path(setting) if setting else paths.data_dir() / "engines"


@dataclass(frozen=True)
class EngineKey:
    model_hash: str
    width: int
    height: int
    precision: str
    gpu: str
    trt: str

    @property
    def filename(self) -> str:
        gpu = re.sub(r"[^a-z0-9]+", "-", self.gpu.lower()).strip("-")
        return f"{self.model_hash[:16]}_{self.width}x{self.height}_{self.precision}_{gpu}_trt{self.trt}.engine"


def gpu_name() -> str:
    from cuda.bindings import runtime as cr

    err, props = cr.cudaGetDeviceProperties(0)
    if err != cr.cudaError_t.cudaSuccess:
        raise EngineError("No NVIDIA GPU was found. Model layers need an NVIDIA GPU with a current driver.")
    return props.name.decode(errors="replace").strip("\x00 ")


def trt_version() -> str:
    import tensorrt as trt

    return trt.__version__


def key_for(model: Model, width: int, height: int, precision: str) -> EngineKey:
    return EngineKey(file_hash(model.path), width, height, precision, gpu_name(), trt_version())


def list_built(folder: Path) -> list[dict]:
    """What each cached engine was built for, read from the ``.json`` written beside it."""
    out = []
    if not folder.is_dir():
        return out
    for about in folder.glob("*.json"):
        if not about.with_suffix(".engine").is_file():
            continue
        try:
            out.append(json.loads(about.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda e: (e.get("width", 0), e.get("height", 0)))


def islands_for(model: Model, precision: str) -> str:
    """The fp32 islands an engine was built with: only a 16-bit engine from a 32-bit graph has them."""
    return model.fp32_islands if precision == "fp16" and model.graph_precision == "fp32" else ""


def find(folder: Path, key: EngineKey, model: Model | None = None) -> Path | None:
    """The cached engine for ``key``, or None. With ``model``, an engine built with other fp32 islands or a
    different builder level (both written in its ``.json``) does not count: it is built again."""
    path = folder / key.filename
    if not path.is_file():
        return None
    if model is not None:
        try:
            about = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            about = {}
        # Engines from before these were recorded have neither field, and still count.
        if about.get("fp32_islands", islands_for(model, key.precision)) != islands_for(model, key.precision):
            return None
        if about.get("optimization_level", OPTIMIZATION_LEVEL) != OPTIMIZATION_LEVEL:
            return None
    return path


# ------------------------------------------------------------------ graph surgery


def _to_fp16(onnx: Any, tensor: Any) -> None:
    if tensor.data_type != onnx.TensorProto.FLOAT:
        return
    import numpy as np

    tensor.CopyFrom(onnx.numpy_helper.from_array(onnx.numpy_helper.to_array(tensor).astype(np.float16), tensor.name))


def make_fp16(onnx: Any, model: Any, islands: str) -> int:
    """Convert a 32-bit graph to 16-bit float, keeping ``islands`` in 32-bit. Returns the island count."""
    fp16, fp32 = onnx.TensorProto.FLOAT16, onnx.TensorProto.FLOAT
    for value in [*model.graph.input, *model.graph.output]:
        if value.type.tensor_type.elem_type == fp32:
            value.type.tensor_type.elem_type = fp16
    model.graph.ClearField("value_info")  # stale 32-bit annotations; TensorRT infers them again
    for init in model.graph.initializer:
        _to_fp16(onnx, init)
    for node in model.graph.node:
        for attr in node.attribute:
            if attr.type == onnx.AttributeProto.TENSOR:
                _to_fp16(onnx, attr.t)
            elif attr.type == onnx.AttributeProto.TENSORS:
                for t in attr.tensors:
                    _to_fp16(onnx, t)
        # A Cast to 32-bit inside the graph would break the 16-bit chain.
        if node.op_type == "Cast":
            for attr in node.attribute:
                if attr.name == "to" and attr.i == fp32:
                    attr.i = fp16
    if not islands:
        return 0

    consumers: dict[str, list[Any]] = {}
    for node in model.graph.node:
        for name in node.input:
            consumers.setdefault(name, []).append(node)
    before: dict[str, Any] = {}
    after: dict[str, Any] = {}
    count = 0
    for i, sp in enumerate(n for n in list(model.graph.node) if n.op_type == "Softplus"):
        x, sp_out = sp.input[0], sp.output[0]
        x32 = f"{x}__island{i}_fp32"
        before[sp.name or sp_out] = onnx.helper.make_node("Cast", [x], [x32], name=f"Island{i}/In", to=fp32)
        sp.input[0] = x32
        tanh = consumers.get(sp_out, [])
        mul = consumers.get(tanh[0].output[0], []) if len(tanh) == 1 and tanh[0].op_type == "Tanh" else []
        if islands == "mish" and len(mul) == 1 and mul[0].op_type == "Mul" and x in mul[0].input:
            # x * tanh(softplus(x)), all in 32-bit.
            m = mul[0]
            m.input[list(m.input).index(x)] = x32
            out = m.output[0]
            m.output[0] = f"{out}__fp32"
            after[m.name or out] = onnx.helper.make_node("Cast", [m.output[0]], [out], name=f"Island{i}/Out", to=fp16)
        else:
            sp.output[0] = f"{sp_out}__fp32"
            after[sp.name or sp_out] = onnx.helper.make_node("Cast", [sp.output[0]], [sp_out], name=f"Island{i}/Out",
                                                             to=fp16)
        count += 1
    ordered = []
    for node in model.graph.node:
        name = node.name or node.output[0].removesuffix("__fp32")
        if name in before:
            ordered.append(before[name])
        ordered.append(node)
        if name in after:
            ordered.append(after[name])
    model.graph.ClearField("node")
    model.graph.node.extend(ordered)
    return count


def prepare_onnx(model: Model, width: int, height: int, precision: str, log: Callable[[str], None]) -> bytes:
    """The model's graph fixed to one picture size and the requested precision."""
    import onnx

    graph_model = onnx.load(str(model.path))
    dims = graph_model.graph.input[0].type.tensor_type.shape.dim
    if len(dims) != 4:
        raise EngineError(f"{model.name}: the input must be an image tensor (batch, channels, height, width).")
    for dim, value in zip(dims, (1, 3, height, width)):
        dim.ClearField("dim_param")
        dim.dim_value = value
    for dim in graph_model.graph.output[0].type.tensor_type.shape.dim:
        dim.ClearField("dim_param")
        dim.ClearField("dim_value")
    if precision == "fp16" and model.graph_precision == "fp32":
        n = make_fp16(onnx, graph_model, model.fp32_islands)
        log(f"Converted the model to 16-bit float, with {n} block(s) kept in 32-bit." if n
            else "Converted the model to 16-bit float.")
    elif precision != model.graph_precision:
        log(f"The model is {model.graph_precision}; the engine uses that precision.")
    return graph_model.SerializeToString()


# ------------------------------------------------------------------ building


def _monitor(stage: Callable[[str, float], None]) -> Any:
    """A TensorRT progress monitor that reports the build as a phase name and a rough percentage."""
    import tensorrt as trt

    class Monitor(trt.IProgressMonitor):
        def __init__(self) -> None:
            trt.IProgressMonitor.__init__(self)
            self.phases: dict[str, tuple[str | None, int, int]] = {}  # name -> (parent, steps, done)

        def phase_start(self, phase_name, parent_phase, num_steps):  # noqa: D102 (TensorRT callback)
            self.phases[phase_name] = (parent_phase, max(1, num_steps), 0)
            self._report(phase_name)

        def step_complete(self, phase_name, step):  # noqa: D102
            parent, steps, _ = self.phases.get(phase_name, (None, 1, 0))
            self.phases[phase_name] = (parent, steps, step + 1)
            self._report(phase_name)
            return True  # keep building

        def phase_finish(self, phase_name):  # noqa: D102
            self.phases.pop(phase_name, None)

        def _report(self, current: str) -> None:
            # Follow the open phases from the outermost in. Each one's share is its finished steps plus
            # the share of the phase running inside it, so the percentage moves smoothly.
            child = {parent: name for name, (parent, _, _) in self.phases.items()}
            chain, name = [], child.get(None)
            while name is not None and len(chain) < 12:
                chain.append(name)
                name = child.get(name)
            fraction = 0.0
            for name in reversed(chain):
                _, steps, done = self.phases[name]
                fraction = min(1.0, (min(done, steps - 1) + fraction) / steps) if done < steps else 1.0
            label = (chain[min(len(chain) - 1, 3)] if chain else current).strip().capitalize()
            # The longest open phase (timing each layer) says best how far along the slow part is.
            longest = max((self.phases[n] for n in chain), key=lambda v: v[1], default=None)
            if longest and longest[1] >= 20:
                label += f", step {min(longest[2] + 1, longest[1])} of {longest[1]}"
            stage(label, 100 * fraction)

    return Monitor()


def build(model: Model, width: int, height: int, precision: str, folder: Path,
          log: Callable[[str], None] = print, stage: Callable[[str, float], None] | None = None) -> Path:
    """Build, validate and cache an engine. Returns its path. Takes minutes."""
    import tensorrt as trt

    key = key_for(model, width, height, precision)
    target = folder / key.filename
    log(f"Building an engine for {model.name} at {width}×{height} ({precision}) on {key.gpu}. "
        "This takes a few minutes and happens once for this size.")
    data = prepare_onnx(model, width, height, precision, log)

    logger = trt.Logger(trt.Logger.WARNING)
    builder = trt.Builder(logger)
    network = builder.create_network()
    parser = trt.OnnxParser(network, logger)
    if not parser.parse(data):
        errors = "; ".join(str(parser.get_error(i)) for i in range(parser.num_errors))
        raise EngineError(f"TensorRT could not read {model.name}: {errors or 'no details given'}")
    out_shape = tuple(int(v) for v in network.get_output(0).shape)
    if out_shape[2:] != (height * model.scale, width * model.scale):
        raise EngineError(f"{model.name} gave a {out_shape[3]}×{out_shape[2]} picture, not the expected "
                          f"{width * model.scale}×{height * model.scale}. Check its scale.")

    config = builder.create_builder_config()
    config.builder_optimization_level = OPTIMIZATION_LEVEL
    config.set_memory_pool_limit(trt.MemoryPoolType.WORKSPACE, WORKSPACE_GIB << 30)
    if stage is not None:
        config.progress_monitor = _monitor(stage)
    timing_path = folder / f"timing_{key.filename.split('_', 1)[1].rsplit('_', 2)[0]}.cache"
    cache = config.create_timing_cache(timing_path.read_bytes() if timing_path.is_file() else b"")
    if not config.set_timing_cache(cache, ignore_mismatch=False):
        config.set_timing_cache(config.create_timing_cache(b""), ignore_mismatch=False)

    started = time.monotonic()
    serialized = builder.build_serialized_network(network, config)
    if serialized is None:
        raise EngineError(f"TensorRT could not build an engine for {model.name}. The log has its messages.")
    engine_bytes = bytes(serialized)
    log(f"Engine built in {(time.monotonic() - started) / 60:.1f} min. Checking it on a test picture.")
    validate(engine_bytes, width, height)

    folder.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".partial")
    partial.write_bytes(engine_bytes)
    os.replace(partial, target)
    try:
        timing_path.write_bytes(bytes(config.get_timing_cache().serialize()))
    except OSError:
        pass  # the timing cache only speeds up later builds
    about = json.dumps({
        "model": model.name, "model_file": model.path.name, "model_sha256": key.model_hash, "width": width,
        "height": height, "precision": precision, "gpu": key.gpu, "tensorrt": key.trt,
        "fp32_islands": islands_for(model, precision), "optimization_level": OPTIMIZATION_LEVEL,
        "built": time.strftime("%Y-%m-%d %H:%M:%S"),
    }, indent=2)
    target.with_suffix(".json").write_text(about, encoding="utf-8")
    log(f"Engine ready: {target.name}")
    return target


def validate(engine_bytes: bytes, width: int, height: int) -> None:
    """Run a test picture through the engine and refuse it if the result is not finite."""
    import numpy as np
    import tensorrt as trt

    from .trt_runtime import Session

    engine = trt.Runtime(trt.Logger(trt.Logger.ERROR)).deserialize_cuda_engine(engine_bytes)
    if engine is None:
        raise EngineError("TensorRT built an engine it cannot load again.")
    session = Session(engine)
    y, x = np.mgrid[0:height, 0:width]
    test = np.stack([x / width, y / height, np.full((height, width), 0.5)]).astype(session.dtype)
    out = session.run(test)
    if not np.isfinite(out).all():
        raise EngineError("The new engine gives invalid numbers (NaN or infinity). The model may need more blocks "
                          "kept in 32-bit float: set [precision] fp32_islands in its model.toml, or use fp32.")
