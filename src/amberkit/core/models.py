"""AI models: ONNX files in the models folder (rule 5: ONNX is the model format).

A model is either a bare ``.onnx`` file, or a folder holding one ``.onnx``
and a ``model.toml`` manifest that says what the model needs. A bare file
works too: Amberkit reads the graph for its scale and precision. Packages from
the catalog (``catalog.py``) and converted weights (``convert.py``) are folders.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import paths


class ModelError(ValueError):
    pass


@dataclass(frozen=True)
class Model:
    id: str
    name: str
    path: Path
    scale: int
    #: Precision of the ONNX graph's input: "fp32" or "fp16".
    graph_precision: str
    #: Blocks kept in 32-bit float when building a 16-bit engine: "softplus", "mish" or "".
    fp32_islands: str
    #: Width and height must be a multiple of this.
    multiple_of: int = 1
    #: The user's own words about it, from its model.toml; "" when there are none.
    description: str = ""
    #: The architecture, when known (converted models record it).
    arch: str = ""
    #: Who made it and under what license, when its model.toml says (catalog downloads record both).
    author: str = ""
    licence: str = ""
    #: Links from its model.toml: the license text, the model's page, and where it was downloaded from.
    licence_url: str = ""
    page: str = ""
    source_url: str = ""

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "file": self.path.name, "scale": self.scale,
                "precision": self.graph_precision, "islands": self.fp32_islands, "description": self.description,
                "arch": self.arch, "author": self.author, "licence": self.licence,
                "licence_url": self.licence_url, "page": self.page, "source_url": self.source_url,
                "path": str(self.path), "multiple_of": self.multiple_of}


def models_dir(setting: str = "") -> Path:
    return Path(setting) if setting else paths.data_dir() / "models"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "model"


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


_cache: dict[tuple[str, float, str], Model] = {}


def inspect(onnx_path: Path, manifest: dict | None = None) -> Model:
    """Read what Amberkit needs from an ONNX file and its optional manifest."""
    # Keyed on the manifest too, so a packaged model is read once, not on every plan.
    key = (str(onnx_path), onnx_path.stat().st_mtime, json.dumps(manifest, sort_keys=True, default=str))
    if key in _cache:
        return _cache[key]
    import onnx  # the runtime extra; imported here so the core loads without it

    try:
        graph = onnx.load(str(onnx_path), load_external_data=False).graph
    except Exception as exc:  # onnx raises several kinds for a bad file
        raise ModelError(f"{onnx_path.name} is not a readable ONNX model ({exc}).") from exc
    if any(t.data_location == onnx.TensorProto.EXTERNAL for t in graph.initializer):
        raise ModelError(f"{onnx_path.name} keeps its weights in a separate file, which Amberkit cannot use yet. "
                         "Save the model as one .onnx file.")
    if len(graph.input) != 1 or len(graph.output) != 1:
        raise ModelError(f"{onnx_path.name} must have one input and one output (an image in, an image out).")
    shape_in = [d.dim_value for d in graph.input[0].type.tensor_type.shape.dim]
    if len(shape_in) == 4 and shape_in[1] and shape_in[1] != 3:
        frames = f" ({shape_in[1] // 3} frames at once)" if shape_in[1] % 3 == 0 else ""
        raise ModelError(f"{onnx_path.name} takes {shape_in[1]} channels{frames}. Amberkit runs models on one RGB "
                         "frame at a time (3 channels); multi-frame models are not supported yet.")
    elem = graph.input[0].type.tensor_type.elem_type
    precision = {onnx.TensorProto.FLOAT: "fp32", onnx.TensorProto.FLOAT16: "fp16"}.get(elem)
    if precision is None:
        raise ModelError(f"{onnx_path.name}: the input must be 16- or 32-bit float.")

    meta = (manifest or {}).get("model", {})
    scale = int(meta.get("scale") or 0)
    if not scale:
        blocks = [a.i for n in graph.node if n.op_type == "DepthToSpace" for a in n.attribute if a.name == "blocksize"]
        scale = blocks[-1] if blocks else 0
    if not scale:
        # Fixed shapes in the graph give the scale directly.
        dims_in = [d.dim_value for d in graph.input[0].type.tensor_type.shape.dim]
        dims_out = [d.dim_value for d in graph.output[0].type.tensor_type.shape.dim]
        if len(dims_in) == 4 and len(dims_out) == 4 and dims_in[3] and dims_out[3]:
            scale = dims_out[3] // dims_in[3]
    if not scale:
        raise ModelError(f"{onnx_path.name}: Amberkit could not tell the model's scale. "
                         "Put a model.toml beside it with [model] scale = 2.")

    islands = str((manifest or {}).get("precision", {}).get("fp32_islands", ""))
    if not islands and any(n.op_type == "Softplus" for n in graph.node):
        islands = "softplus"  # Mish activations overflow in 16-bit float; keep them in 32-bit.
    io = (manifest or {}).get("io", {})
    model = Model(
        id=_slug(str(meta.get("id") or onnx_path.stem)),
        name=str(meta.get("name") or onnx_path.stem),
        path=onnx_path,
        scale=scale,
        graph_precision=precision,
        fp32_islands=islands,
        multiple_of=int(io.get("multiple_of", 1) or 1),
        description=str(meta.get("description") or ""),
        arch=str(meta.get("arch") or ""),
        author=str(meta.get("author") or ""),
        licence=str(meta.get("license") or meta.get("licence") or ""),
        licence_url=_link(meta.get("license_url") or meta.get("licence_url")),
        page=_link(meta.get("page")),
        source_url=_link(((manifest or {}).get("source") or {}).get("url")),
    )
    _cache[key] = model
    return model


def _link(value: object) -> str:
    """A web link from a model.toml, kept only when it is https (it opens in the browser)."""
    text = str(value or "")
    return text if text.startswith("https://") else ""


def list_models(folder: Path) -> tuple[list[Model], list[str]]:
    """Every usable model in ``folder``, plus plain-language problems with the rest."""
    found: dict[str, Model] = {}
    problems: list[str] = []
    if not folder.is_dir():
        return [], []
    candidates: list[tuple[Path, dict | None]] = [(p, None) for p in sorted(folder.glob("*.onnx"))]
    # Hidden folders are unfinished conversions (".name.partial"), not models.
    for sub in sorted(p for p in folder.iterdir() if p.is_dir() and not p.name.startswith(".")):
        onnx_files = sorted(sub.glob("*.onnx"))
        if not onnx_files:
            continue
        manifest = None
        if (sub / "model.toml").is_file():
            try:
                manifest = tomllib.loads((sub / "model.toml").read_text(encoding="utf-8-sig"))
            except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
                problems.append(f"{sub.name}/model.toml could not be read ({exc}).")
                continue
        candidates.append((onnx_files[0], manifest))
    for path, manifest in candidates:
        try:
            model = inspect(path, manifest)
        except ModelError as exc:
            problems.append(str(exc))
            continue
        found.setdefault(model.id, model)
    return sorted(found.values(), key=lambda m: m.name.lower()), problems


def find(folder: Path, model_id: str) -> Model:
    for m in list_models(folder)[0]:
        if m.id == model_id:
            return m
    raise ModelError(f"The model {model_id!r} is not in the models folder anymore.")


def rename(folder: Path, model_id: str, name: str, description: str | None = None) -> Model:
    """Give a model a new name (and description), kept in its model.toml. Its id stays the same, so recipes
    keep finding it, and its engines stay valid (they follow the file's contents). A bare .onnx file is moved
    into a folder of its own first, so it has somewhere to keep the name."""
    import tomli_w

    model = find(folder, model_id)
    name = name.strip()
    if not name:
        raise ModelError("Give the model a name.")
    path = model.path
    manifest_path = path.parent / "model.toml"
    if path.parent.resolve() == folder.resolve():
        home = folder / model.id
        if home.exists():
            raise ModelError(f"A folder called {model.id} is already in the models folder.")
        home.mkdir(parents=True)
        try:
            path = path.replace(home / path.name)
        except OSError as exc:
            # Windows will not move a file that is open (an engine being built from it): leave no empty folder.
            home.rmdir()
            raise ModelError(f"{path.name} could not be moved into a folder of its own ({exc.strerror}). If an "
                             "engine is being built from it, rename it when that is done.") from exc
        manifest_path = home / "model.toml"
        manifest: dict = {"model": {"id": model.id}}
    else:
        try:
            manifest = tomllib.loads(manifest_path.read_text(encoding="utf-8-sig")) if manifest_path.is_file() else {}
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            raise ModelError(f"{manifest_path} could not be read ({exc}).") from exc
    meta = manifest.setdefault("model", {})
    meta.setdefault("id", model.id)
    meta["name"] = name
    if description is not None:
        meta["description"] = description.strip()
    header = "# Model details for Amberkit. See docs/how-it-works/models-and-engines.md.\n\n"
    partial = manifest_path.with_name("model.toml.partial")
    partial.write_text(header + tomli_w.dumps(manifest), encoding="utf-8")
    partial.replace(manifest_path)
    return inspect(path, tomllib.loads(manifest_path.read_text(encoding="utf-8")))


def add_package(folder: Path, onnx: Path, model_id: str, extra: dict[str, Any], scale: int = 0) -> Path:
    """Make a model package (``<id>/model.onnx`` and its model.toml) from a downloaded ONNX file, which is
    moved into it. ``extra`` is what the manifest records (name, author, license, source); ``scale``, when the
    catalog gives one, is used rather than read from the graph."""
    import tomli_w

    model = inspect(onnx, {"model": {"scale": scale}} if scale else None)  # refuse a broken file before keeping it
    target = folder / model_id
    if target.exists():
        raise ModelError(f"A model called {model_id} is already in the models folder.")
    work = folder / f".{model_id}.partial"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    try:
        shutil.move(str(onnx), str(work / "model.onnx"))
        manifest: dict[str, Any] = {"model": {"id": model_id, "name": model.name, "scale": model.scale},
                                    "precision": {"fp32_islands": model.fp32_islands}}
        for table, values in extra.items():
            if isinstance(values, dict):
                manifest.setdefault(table, {}).update(values)
        header = "# Downloaded by Amberkit from its model catalog. See docs/how-it-works/models-and-engines.md.\n\n"
        (work / "model.toml").write_text(header + tomli_w.dumps(manifest), encoding="utf-8")
        work.rename(target)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    return target


def add(folder: Path, source: Path) -> Model:
    """Copy an ONNX file into the models folder and return it."""
    if source.suffix.lower() != ".onnx":
        raise ModelError("Models must be .onnx files, or .pth / .safetensors weights to convert.")
    inspect(source)  # refuse a broken file before copying it
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / source.name
    if target.exists() and target.resolve() != source.resolve():
        raise ModelError(f"A model called {source.name} is already in the models folder.")
    if not target.exists():
        partial = target.with_name(target.name + ".partial")
        shutil.copyfile(source, partial)
        partial.replace(target)
    return inspect(target)
