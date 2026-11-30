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
    #: A dynamic engine runs any picture size up to ``width`` × ``height`` (Settings > Models & engines >
    #: Engine shapes); a static one only that size, a little faster.
    dynamic: bool = False

    @property
    def filename(self) -> str:
        gpu = re.sub(r"[^a-z0-9]+", "-", self.gpu.lower()).strip("-")
        shape = f"dyn{self.width}x{self.height}" if self.dynamic else f"{self.width}x{self.height}"
        return f"{self.model_hash[:16]}_{shape}_{self.precision}_{gpu}_trt{self.trt}.engine"


#: The smallest picture a dynamic engine takes, and the size it covers at least, whatever size it is built
#: for first: one engine then serves DVD, 720p and 1080p sources alike.
DYNAMIC_MIN = 64
DYNAMIC_COVER = (1920, 1088)


def dynamic_max(width: int, height: int, multiple_of: int = 1) -> tuple[int, int]:
    """The largest size a dynamic engine built for ``width`` × ``height`` takes."""
    step = max(8, multiple_of)
    up = lambda v: -(-v // step) * step  # noqa: E731
    return up(max(DYNAMIC_COVER[0], width)), up(max(DYNAMIC_COVER[1], height))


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


def find_dynamic(folder: Path, key: EngineKey, model: Model | None = None) -> Path | None:
    """A dynamic engine that takes ``key``'s picture size (the smallest one that does), or None."""
    if not folder.is_dir():
        return None
    tail = EngineKey(key.model_hash, 0, 0, key.precision, key.gpu, key.trt).filename.split("_", 2)[2]
    best = None
    for path in folder.glob(f"{key.model_hash[:16]}_dyn*_{tail}"):
        m = re.match(r"^dyn(\d+)x(\d+)$", path.name.split("_")[1])
        if not m:
            continue
        w, h = int(m.group(1)), int(m.group(2))
        if w < key.width or h < key.height or min(key.width, key.height) < DYNAMIC_MIN:
            continue
        found = find(folder, EngineKey(key.model_hash, w, h, key.precision, key.gpu, key.trt, True), model)
        if found and (best is None or w * h < best[0]):
            best = (w * h, found)
    return best[1] if best else None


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


def prepare_onnx(model: Model, width: int, height: int, precision: str, log: Callable[[str], None],
                 dynamic: bool = False) -> bytes:
    """The model's graph fixed to one picture size (or, ``dynamic``, any height and width) and the
    requested precision."""
    import onnx

    graph_model = onnx.load(str(model.path))
    dims = graph_model.graph.input[0].type.tensor_type.shape.dim
    if len(dims) != 4:
        raise EngineError(f"{model.name}: the input must be an image tensor (batch, channels, height, width).")
    for dim, value, name in zip(dims, (1, 3, height, width), ("", "", "height", "width")):
        dim.ClearField("dim_param")
        if dynamic and name:
            dim.dim_param = name
        else:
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
          log: Callable[[str], None] = print, stage: Callable[[str, float], None] | None = None,
          dynamic: bool = False) -> Path:
    """Build, validate and cache an engine. Returns its path. Takes minutes. ``dynamic`` builds one that
    takes any size up to ``dynamic_max`` (tuned for ``width`` × ``height``)."""
    import tensorrt as trt

    key = key_for(model, width, height, precision)
    top = dynamic_max(width, height, model.multiple_of) if dynamic else (width, height)
    if dynamic:
        key = EngineKey(key.model_hash, top[0], top[1], precision, key.gpu, key.trt, True)
    target = folder / key.filename
    if dynamic:
        log(f"Building a dynamic engine for {model.name}, for any size up to {top[0]}×{top[1]} (tuned for "
            f"{width}×{height}, {precision}) on {key.gpu}. This takes a few minutes and happens once.")
    else:
        log(f"Building an engine for {model.name} at {width}×{height} ({precision}) on {key.gpu}. "
            "This takes a few minutes and happens once for this size.")
    # A model whose 16-bit engine did not match at another size is built in 32-bit straight away.
    first = "fp32" if precision == "fp16" and model.graph_precision == "fp32" and _fell_back(folder, key) else precision
    if first != precision:
        log(f"{model.name} did not work in 16-bit float before, so this engine is built in 32-bit.")
    data = prepare_onnx(model, width, height, first, log, dynamic)

    logger = trt.Logger(trt.Logger.WARNING)
    builder = trt.Builder(logger)
    network = builder.create_network()
    parser = trt.OnnxParser(network, logger)
    if not parser.parse(data):
        errors = "; ".join(str(parser.get_error(i)) for i in range(parser.num_errors))
        raise EngineError(f"TensorRT could not read {model.name}: {errors or 'no details given'}")
    out_shape = tuple(int(v) for v in network.get_output(0).shape)
    if not dynamic and out_shape[2:] != (height * model.scale, width * model.scale):
        raise EngineError(f"{model.name} gave a {out_shape[3]}×{out_shape[2]} picture, not the expected "
                          f"{width * model.scale}×{height * model.scale}. Check its scale.")

    config = builder.create_builder_config()
    if dynamic:
        low = max(DYNAMIC_MIN, model.multiple_of)
        profile = builder.create_optimization_profile()
        profile.set_shape(network.get_input(0).name, (1, 3, low, low), (1, 3, height, width), (1, 3, top[1], top[0]))
        config.add_optimization_profile(profile)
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
    log(f"Engine built in {(time.monotonic() - started) / 60:.1f} min. Checking it against the model run on the "
        "CPU.")
    built_as = first
    try:
        validate(engine_bytes, width, height, model, log)
    except MismatchError as exc:
        if not (first == "fp16" and model.graph_precision == "fp32"):
            raise
        # The model does not work in 16-bit float (blocks that overflow, unknown to Amberkit): built again
        # in 32-bit, slower but right. The engine still serves jobs asking for this precision.
        log(f"{exc} Building it again in 32-bit float, which is slower but right for this model.")
        network = builder.create_network()
        parser = trt.OnnxParser(network, logger)
        if not parser.parse(prepare_onnx(model, width, height, "fp32", log, dynamic)):
            raise EngineError(f"TensorRT could not read {model.name} in 32-bit float.") from None
        serialized = builder.build_serialized_network(network, config)
        if serialized is None:
            raise EngineError(f"TensorRT could not build a 32-bit engine for {model.name}.") from None
        engine_bytes = bytes(serialized)
        validate(engine_bytes, width, height, model, log)
        built_as = "fp32"

    folder.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".partial")
    partial.write_bytes(engine_bytes)
    os.replace(partial, target)
    try:
        timing_path.write_bytes(bytes(config.get_timing_cache().serialize()))
    except OSError:
        pass  # the timing cache only speeds up later builds
    about = json.dumps({
        "model": model.name, "model_file": model.path.name, "model_sha256": key.model_hash, "width": key.width,
        "height": key.height, "precision": precision, "gpu": key.gpu, "tensorrt": key.trt,
        "fp32_islands": islands_for(model, precision), "optimization_level": OPTIMIZATION_LEVEL,
        "built": time.strftime("%Y-%m-%d %H:%M:%S"),
        # "fp32" when a 16-bit build did not match the model and it was built in 32-bit instead.
        **({"built_as": built_as} if built_as != precision else {}),
        # A dynamic engine takes any size up to width × height; it was tuned for "tuned".
        **({"dynamic": True, "tuned": [width, height]} if dynamic else {}),
    }, indent=2)
    target.with_suffix(".json").write_text(about, encoding="utf-8")
    log(f"Engine ready: {target.name}")
    return target


def _fell_back(folder: Path, key: EngineKey) -> bool:
    """Whether an engine of this model, GPU and TensorRT had to be built in 32-bit after a 16-bit one did not
    match the model."""
    for about in folder.glob(f"{key.model_hash[:16]}_*.json") if folder.is_dir() else []:
        try:
            data = json.loads(about.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if (data.get("model_sha256") == key.model_hash and data.get("built_as") == "fp32"
                and data.get("gpu") == key.gpu and data.get("tensorrt") == key.trt):
            return True
    return False


class MismatchError(EngineError):
    """The engine's picture differs from the model's own (run on the CPU) by more than precision explains."""


#: How far a 16-bit engine may stray from the model run in 32-bit on the CPU: the mean difference, on a 0-1
#: scale, over the compared region. 16-bit engines of working models stay far below (about 0.001 to 0.005).
MISMATCH_LIMIT = 0.03


def test_picture(width: int, height: int):
    """A test picture with gradients, edges and fine detail, the same every time."""
    import numpy as np

    y, x = np.mgrid[0:height, 0:width].astype(np.float32)
    rng = np.random.default_rng(7)
    detail = rng.random((height, width), dtype=np.float32)
    edges = ((x // 23 + y // 17) % 2).astype(np.float32)
    return np.stack([x / max(1, width - 1), 0.25 + 0.5 * edges, 0.6 * (y / max(1, height - 1)) + 0.4 * detail])


def reference(model: Model, crop, log: Callable[[str], None] = print):
    """The model's own output for ``crop`` (3×H×W, 0-1), run on the CPU in its stored precision; None when
    it cannot be (ONNX Runtime missing, or the model takes only one fixed size)."""
    import numpy as np

    try:
        import onnxruntime as ort
    except ImportError:
        log("ONNX Runtime is not installed, so the engine is only checked for invalid numbers.")
        return None
    try:
        options = ort.SessionOptions()
        options.log_severity_level = 3
        session = ort.InferenceSession(str(model.path), options, providers=["CPUExecutionProvider"])
        inp = session.get_inputs()[0]
        dtype = np.float16 if "float16" in inp.type else np.float32
        return session.run(None, {inp.name: crop[None].astype(dtype)})[0][0].astype(np.float32)
    except Exception as exc:  # noqa: BLE001 - a model fixed to one size, or one ONNX Runtime cannot run
        log(f"The model could not be run on the CPU to compare with ({str(exc).splitlines()[0][:120]}); the engine "
            "is only checked for invalid numbers.")
        return None


def validate(engine_bytes: bytes, width: int, height: int, model: Model | None = None,
             log: Callable[[str], None] = print) -> float | None:
    """Run a test picture through the engine. Refuse it if the result is not finite, or (with ``model``) if
    it differs from the model run on the CPU over a crop of the picture by more than ``MISMATCH_LIMIT``. A
    crop keeps the CPU's part to a second or two even for heavy models; only its inside is compared, since a
    model sees past a crop's edges. Returns the mean difference, or None when it was not compared."""
    import numpy as np
    import tensorrt as trt

    from .trt_runtime import Session

    engine = trt.Runtime(trt.Logger(trt.Logger.ERROR)).deserialize_cuda_engine(engine_bytes)
    if engine is None:
        raise EngineError("TensorRT built an engine it cannot load again.")
    session = Session(engine, (3, height, width))
    test = test_picture(width, height)
    out = session.run(test.astype(session.dtype)).astype(np.float32)
    if not np.isfinite(out).all():
        raise EngineError("The new engine gives invalid numbers (NaN or infinity). The model may need more blocks "
                          "kept in 32-bit float: set [precision] fp32_islands in its model.toml, or use fp32.")
    if model is None:
        return None
    step = max(1, model.multiple_of)
    size = min(192, width, height) // step * step
    if size < 48:
        return None
    # Aligned to 64 pixels, so models working in windows (transformers) see the same windows.
    x0 = max(0, (width // 2 - size // 2) // 64 * 64)
    y0 = max(0, (height // 2 - size // 2) // 64 * 64)
    x0, y0 = min(x0, width - size), min(y0, height - size)
    ref = reference(model, test[:, y0:y0 + size, x0:x0 + size], log)
    if ref is None:
        return None
    s, m = model.scale, min(24, size // 4) * model.scale
    mine = out[:, y0 * s:(y0 + size) * s, x0 * s:(x0 + size) * s]
    if ref.shape != mine.shape:
        log("The model run on the CPU gave a picture of another size; the engine is only checked for invalid numbers.")
        return None
    diff = float(np.abs(np.clip(mine, 0, 1) - np.clip(ref, 0, 1))[:, m:-m, m:-m].mean())
    if diff > MISMATCH_LIMIT:
        raise MismatchError(f"The new engine's picture differs from the model's own by {diff:.3f} on average "
                            f"(more than {MISMATCH_LIMIT}).")
    log(f"Checked against the model run on the CPU: they match (mean difference {diff:.4f}).")
    return diff
