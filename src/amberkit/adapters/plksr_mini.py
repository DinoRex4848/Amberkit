"""PLKSR_Mini: RealPLKSR without normalisation layers and without element-wise attention.

spandrel always adds GroupNorm to RealPLKSR checkpoints that lack LayerNorm,
so it cannot load these. This adapter builds the network from the
checkpoint's own tensor shapes, and replaces the large-kernel block's
in-place slice write (which exports as ScatterND) with split and concat,
the same maths in plain operators TensorRT handles well.
"""
from __future__ import annotations

import math
import re
from typing import Any

NAME = "PLKSR_Mini"


def matches(sd: dict) -> bool:
    has_blocks = "feats.0.weight" in sd and "feats.1.lk.conv.weight" in sd and "feats.1.channel_mixer.0.weight" in sd
    # With GroupNorm or LayerNorm it is ordinary RealPLKSR, which spandrel loads.
    plain = "feats.1.norm.weight" not in sd and "feats.1.layer_norm.weight" not in sd
    return has_blocks and plain


def build(sd: dict) -> Any:
    from torch import nn
    from spandrel.architectures.PLKSR import RealPLKSR

    from . import Built

    if "to_img.init_pos" in sd:
        raise ValueError("This PLKSR model uses DySample upscaling, which TensorRT cannot run well.")
    blocks = sorted({int(m.group(1)) for k in sd if (m := re.match(r"feats\.(\d+)\.lk\.conv\.weight$", k))})
    n_blocks = len(blocks)
    if blocks != list(range(1, n_blocks + 1)):
        raise ValueError(f"Unexpected block layout in the weights: {blocks}.")
    last = f"feats.{n_blocks + 2}.weight"  # feats = [conv, blocks..., dropout, conv]
    if last not in sd:
        raise ValueError("The weights have no final convolution where PLKSR_Mini keeps it.")

    dim = int(sd["feats.0.weight"].shape[0])
    lk = sd["feats.1.lk.conv.weight"]
    out_channels = int(sd[last].shape[0])
    scale = math.isqrt(out_channels // 3)
    if scale * scale * 3 != out_channels:
        raise ValueError(f"Cannot tell the scale from {out_channels} output channels.")
    config = {
        "dim": dim,
        "n_blocks": n_blocks,
        "upscaling_factor": scale,
        "kernel_size": int(lk.shape[2]),
        "split_ratio": lk.shape[0] / dim,
        "use_ea": "feats.1.attn.f.0.weight" in sd,
        "layer_norm": False,
    }
    model = RealPLKSR(**config)
    for block in model.feats[1 : n_blocks + 1]:
        block.norm = nn.Identity()
        block.lk.forward = _split_concat(block.lk)
    model.load_state_dict(sd, strict=True)
    return Built(model.eval(), NAME, scale, fp32_islands="softplus", details=config)


def _split_concat(module: Any) -> Any:
    import torch

    def forward(x: torch.Tensor) -> torch.Tensor:
        x1, x2 = torch.split(x, [module.idx, x.size(1) - module.idx], dim=1)
        return torch.cat([module.conv(x1), x2], dim=1)

    return forward
