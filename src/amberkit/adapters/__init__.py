"""Architecture adapters: how to rebuild a network from its weights, for export to ONNX.

Most architectures load through spandrel. An adapter is for one it cannot
load, or loads wrongly: a small module that recognises the architecture
from a state dict, builds the network, and smooths over its export quirks.

Each adapter module has:

* ``NAME``: shown to the user ("PLKSR_Mini").
* ``matches(state_dict) -> bool``: whether these weights are this architecture.
* ``build(state_dict) -> Built``: the network in eval mode, ready to export.

To add one, drop a module in this folder and list it in ``ADAPTERS``. They are
tried in order, before spandrel.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import plksr_mini

ADAPTERS = [plksr_mini]


@dataclass
class Built:
    model: Any
    arch: str
    scale: int
    #: Blocks to keep in 32-bit float in a 16-bit engine: "softplus", "mish" or "".
    fp32_islands: str = ""
    details: dict = field(default_factory=dict)


def find(state_dict: dict) -> Any | None:
    for adapter in ADAPTERS:
        if adapter.matches(state_dict):
            return adapter
    return None
