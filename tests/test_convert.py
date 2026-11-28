"""Converting weights to ONNX. Skipped when the convert extra (PyTorch, spandrel) is missing."""
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("spandrel")

from amberkit.adapters import plksr_mini  # noqa: E402
from amberkit.core import convert, models  # noqa: E402
from amberkit.core.models import ModelError  # noqa: E402


def plksr_mini_weights():
    """A tiny PLKSR_Mini: RealPLKSR with its norm layers taken out."""
    from spandrel.architectures.PLKSR import RealPLKSR
    from torch import nn

    net = RealPLKSR(dim=16, n_blocks=2, upscaling_factor=2, kernel_size=9, split_ratio=0.25, use_ea=False)
    for block in net.feats[1:3]:
        block.norm = nn.Identity()
    return net.state_dict()


def test_adapter_recognises_plksr_mini_only():
    sd = plksr_mini_weights()
    assert plksr_mini.matches(sd)
    assert not plksr_mini.matches({**sd, "feats.1.norm.weight": sd["feats.0.weight"]})
    built = plksr_mini.build(sd)
    assert (built.arch, built.scale, built.fp32_islands) == ("PLKSR_Mini", 2, "softplus")


def test_convert_plksr_mini_to_a_model_package(tmp_path):
    weights = tmp_path / "My Model_V2.pth"
    torch.save({"params_ema": plksr_mini_weights()}, weights)
    pkg = convert.convert(weights, tmp_path / "models", log=lambda s: None)
    assert (pkg / "model.onnx").is_file() and (pkg / "model.toml").is_file()
    found, problems = models.list_models(tmp_path / "models")
    assert problems == []
    m = found[0]
    assert (m.id, m.name, m.scale, m.graph_precision, m.fp32_islands) == ("my-model-v2", "My Model_V2", 2, "fp32",
                                                                          "softplus")
    import onnx

    ops = {n.op_type for n in onnx.load(str(pkg / "model.onnx")).graph.node}
    assert "ScatterND" not in ops and "DepthToSpace" in ops
    # Converting the same weights again finds the existing package.
    assert convert.convert(weights, tmp_path / "models", log=lambda s: None) == pkg


def test_convert_with_spandrel_and_safetensors(tmp_path):
    from safetensors.torch import save_file
    from spandrel.architectures.Compact import Compact

    net = Compact(num_in_ch=3, num_out_ch=3, num_feat=8, num_conv=2, upscale=2)
    weights = tmp_path / "compact.safetensors"
    save_file({k: v.contiguous() for k, v in net.state_dict().items()}, str(weights))
    pkg = convert.convert(weights, tmp_path / "models", log=lambda s: None)
    m = models.list_models(tmp_path / "models")[0][0]
    assert m.scale == 2 and "Compact" in (pkg / "model.toml").read_text(encoding="utf-8")


def test_unknown_weights_are_refused_in_plain_words(tmp_path):
    weights = tmp_path / "odd.pth"
    torch.save({"something.weight": torch.zeros(3, 3)}, weights)
    with pytest.raises(ModelError, match="does not know this model's architecture"):
        convert.convert(weights, tmp_path / "models", log=lambda s: None)
    folder = tmp_path / "models"
    assert not folder.exists() or not any(folder.iterdir())  # no half-made package left behind


def test_is_weights():
    assert convert.is_weights(Path("a.PTH")) and convert.is_weights(Path("b.safetensors"))
    assert not convert.is_weights(Path("c.onnx"))


def test_old_esrgan_names_are_not_stripped():
    """Old ESRGAN files name their layers model.0, model.1 ...: that prefix is the architecture's, not a wrapper."""
    from spandrel.architectures.ESRGAN.__arch.RRDB import RRDBNet

    sd = RRDBNet(in_nc=3, out_nc=3, num_filters=8, num_blocks=1, scale=2).state_dict()
    assert next(iter(sd)).startswith("model.")
    built = convert.build(sd)
    assert built.scale == 2 and "ESRGAN" in built.arch
    # A wrapper around other weights is still taken off.
    compact = __import__("spandrel.architectures.Compact", fromlist=["Compact"]).Compact(
        num_in_ch=3, num_out_ch=3, num_feat=8, num_conv=2, upscale=2).state_dict()
    assert convert.build({f"module.{k}": v for k, v in compact.items()}).scale == 2
