"""Video layers as VapourSynth functions. Imported by the scripts jobs run.

Every job's script is written out as a plain ``.vpy`` file that calls these
functions (rule 2), so it can be read, and run by hand with ``vspipe``.
"""
from __future__ import annotations

import threading

import numpy as np
import vapoursynth as vs

core = vs.core


_engines: dict[tuple[str, float], object] = {}


def _engine(path: str):
    """A loaded engine, kept for the life of the process: the preview opens a new script on every change to
    the recipe, and loading an engine again each time would take seconds."""
    import os

    from .trt_runtime import load_engine

    key = (path, os.path.getmtime(path))
    if key not in _engines:
        while len(_engines) >= 2:
            _engines.pop(next(iter(_engines)))
        _engines[key] = load_engine(path)
    return _engines[key]


def model(clip: vs.VideoNode, engine_path: str, sessions: int = 2) -> vs.VideoNode:
    """Run an AI model (a TensorRT engine) on every frame of an RGB clip.

    The clip must be planar RGB in the engine's float type (RGBH for a 16-bit
    engine, RGBS for 32-bit) at the engine's input size. Several sessions let
    copying one frame overlap with running another.
    """
    from .trt_runtime import Session

    engine = _engine(engine_path)
    pool = [Session(engine) for _ in range(max(1, sessions))]
    first = pool[0]
    want = vs.RGBH if first.dtype == np.float16 else vs.RGBS
    if clip.format.id != want:
        raise vs.Error(f"model: the clip must be {'RGBH' if want == vs.RGBH else 'RGBS'} for this engine.")
    if (clip.height, clip.width) != first.input_shape[1:]:
        raise vs.Error(f"model: the engine is for {first.input_shape[2]}×{first.input_shape[1]}, "
                       f"the clip is {clip.width}×{clip.height}.")
    free = list(pool)
    available = threading.Condition()
    blank = clip.std.BlankClip(width=first.output_shape[2], height=first.output_shape[1], keep=True)

    def run(n: int, f: list[vs.VideoFrame]) -> vs.VideoFrame:
        with available:
            while not free:
                available.wait()
            session = free.pop()
        try:
            src = f[0]
            for p in range(3):
                session.host_in[p] = np.asarray(src[p])
            session.infer()
            out = f[1].copy()
            for p in range(3):
                np.copyto(np.asarray(out[p]), session.host_out[p])
            return out
        finally:
            with available:
                free.append(session)
                available.notify()

    return blank.std.ModifyFrame(clips=[clip, blank], selector=run)


def recover_detail(result: vs.VideoNode, before: vs.VideoNode, amount: float) -> vs.VideoNode:
    """Mix the brightness of the picture before the model back into the model's result.

    ``a = 0.5 × (amount / 100) ^ 1.5``; brightness = (1 − a) × result + a × before,
    with ``before`` resized to the result's size with bilinear. Colour comes
    from the result. Both clips are planar YUV in the same float format.
    """
    a = 0.5 * (min(max(amount, 0.0), 100.0) / 100) ** 1.5
    if a <= 0:
        return result
    if result.format.color_family != vs.YUV:
        raise vs.Error("Recover Detail needs a YUV picture, and the layer above it gives "
                       f"{result.format.name}. Move Recover Detail up, or convert the picture back to YUV.")
    # A VS filter between the model and here may have changed the format (16-bit whole numbers, say): the
    # picture from before is brought to the same one, or the mix would compare numbers on different scales.
    dither = {"dither_type": "error_diffusion"} if result.format.sample_type == vs.INTEGER else {}
    up = core.resize.Bilinear(before, result.width, result.height, format=result.format.id, **dither)
    return core.std.Expr([result, up], [f"x {1 - a} * y {a} * +", "", ""])


def to_16bit(clip: vs.VideoNode, matrix: str = "709") -> vs.VideoNode:
    """The picture as 16-bit YUV whole numbers, keeping its colour layout: what most VS filters expect.
    Going up from 8 or 10 bits is exact; coming down from 32-bit float (after a model) is dithered. An RGB
    picture becomes 4:4:4 YUV with ``matrix``."""
    fmt = clip.format
    if fmt.color_family == vs.RGB:
        return core.resize.Point(clip, format=vs.YUV444P16, matrix_s=matrix)
    if fmt.sample_type == vs.INTEGER and fmt.bits_per_sample == 16:
        return clip
    target = fmt.replace(sample_type=vs.INTEGER, bits_per_sample=16)
    if fmt.sample_type == vs.INTEGER:
        return core.resize.Point(clip, format=target.id)
    return core.resize.Point(clip, format=target.id, dither_type="error_diffusion")
