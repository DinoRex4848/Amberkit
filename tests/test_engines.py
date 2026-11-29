import json

import pytest

from amberkit.core import engines, models

onnx = pytest.importorskip("onnx")


def tiny_model(path):
    """A 2× ONNX model: one convolution to 12 channels, then DepthToSpace."""
    from onnx import TensorProto, helper, numpy_helper
    import numpy as np

    w = numpy_helper.from_array(np.zeros((12, 3, 3, 3), np.float32), "w")
    graph = helper.make_graph(
        [helper.make_node("Conv", ["input", "w"], ["c"], pads=[1, 1, 1, 1]),
         helper.make_node("DepthToSpace", ["c"], ["output"], blocksize=2)],
        "tiny",
        [helper.make_tensor_value_info("input", TensorProto.FLOAT, [1, 3, "h", "w"])],
        [helper.make_tensor_value_info("output", TensorProto.FLOAT, [1, 3, "h2", "w2"])],
        [w],
    )
    onnx.save(helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)]), str(path))


def test_engines_are_listed_with_their_model(tmp_path):
    folder = tmp_path / "models"
    folder.mkdir()
    tiny_model(folder / "tiny.onnx")
    model = models.list_models(folder)[0][0]
    cache = tmp_path / "engines"
    cache.mkdir()
    digest = models.file_hash(model.path)
    for name, size, keep in (("a", (1920, 1080), True), ("b", (1280, 720), False)):
        (cache / f"{name}.json").write_text(json.dumps({"model_sha256": digest, "width": size[0], "height": size[1],
                                                        "precision": "fp16", "gpu": "GPU"}), encoding="utf-8")
        if keep:
            (cache / f"{name}.engine").write_bytes(b"x")
    built = engines.list_built(cache)
    # Only engines whose file exists count; the leftover .json without an engine is ignored.
    assert [(e["width"], e["height"]) for e in built] == [(1920, 1080)]
    assert model.scale == 2
