"""Planning a job: which route it takes, the script and commands it runs, and what to warn about.

A job is one source file plus a recipe. The plan is pure data: nothing runs
here, so the window can show the exact script and commands before a job
starts (rule 2), and tests can check them without a GPU.

Routes (rule 4, the lightest route wins):

* active video layers: VapourSynth → FFmpeg encode and mux, one pass
* no layers, encode on: FFmpeg alone
* no layers, encode off: stream-copy remux
"""
from __future__ import annotations

import shlex
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import encode
from .models import Model
from .probe import MediaInfo

ROUTE_VS = "VapourSynth → encode → mux"
ROUTE_FFMPEG = "Encode → mux"
ROUTE_REMUX = "Remux"

#: ffprobe colour names → zimg (VapourSynth resize) names.
MATRIX = {"bt709": "709", "bt470bg": "470bg", "smpte170m": "170m", "smpte240m": "240m", "bt2020nc": "2020ncl",
          "bt2020c": "2020cl", "fcc": "fcc"}
UNKNOWN = {"", "unknown", "unspecified", "reserved"}
#: zimg matrix names → the tag FFmpeg writes for them.
MATRIX_TAG = {v: k for k, v in MATRIX.items()}
#: Subtitle formats Matroska cannot hold as they are, and what they become.
SUBTITLE_CONVERT = {"mov_text": "srt", "tx3g": "srt"}
INTERLACED = {"tt", "bb", "tb", "bt"}


@dataclass
class Problem:
    level: str  # "error" stops the job; "warn" needs the user's go-ahead (prompt "would_lose")
    message: str

    def to_dict(self) -> dict:
        return {"level": self.level, "message": self.message}


@dataclass
class EngineNeed:
    model: Model
    width: int
    height: int
    precision: str


@dataclass
class Plan:
    route: str
    output: Path
    partial: Path
    script: str = ""
    ffmpeg: list[str] = field(default_factory=list)
    frames: int = 0
    engines: list[EngineNeed] = field(default_factory=list)
    #: The picture size the output should have, when Amberkit knows it (no -vf that could change it).
    size: tuple[int, int] | None = None
    #: What the output should hold: audio and subtitle counts, attachments, and whether it has chapters.
    keeps: dict[str, int] = field(default_factory=dict)
    problems: list[Problem] = field(default_factory=list)

    @property
    def errors(self) -> list[Problem]:
        return [p for p in self.problems if p.level == "error"]

    def commands_text(self, script_path: str = "job.vpy") -> str:
        """The commands as a person would type them (rule 2)."""
        quote = subprocess.list2cmdline if sys.platform == "win32" else shlex.join
        if self.script:
            return f"{quote(['vspipe', '-c', 'y4m', script_path, '-'])} | {quote(self.ffmpeg)}"
        return quote(self.ffmpeg)


def matrix_of(info: MediaInfo) -> str:
    if info.color_space in UNKNOWN or info.color_space == "gbr":
        return "709" if info.height >= 720 else "170m"
    return MATRIX.get(info.color_space, "709")


def clean_name(name: str) -> str:
    """A file name safe on Windows and Linux: no path separators or reserved characters, no trailing dots."""
    name = "".join(c for c in name if c not in '<>:"/\\|?*' and ord(c) >= 32)
    return name.strip().rstrip(".").strip()


def output_path(source: Path, recipe: dict, settings: dict, name: str = "") -> Path:
    """Where a job's output goes. ``name`` (without extension) replaces the naming pattern for this file."""
    folder = str(recipe.get("output", {}).get("folder") or settings.get("general.output_folder") or "")
    base = Path(folder) if folder else source.parent / "Amberkit"
    if not clean_name(name):
        pattern = str(settings.get("defaults.output_name") or "{name}")
        try:
            name = pattern.format(name=source.stem)
        except (KeyError, IndexError, ValueError):
            name = source.stem
    name = clean_name(name).removesuffix(".mkv") or source.stem
    return base / f"{name}.mkv"


def partial_of(output: Path) -> Path:
    return output.with_name(f"{output.stem}.partial{output.suffix}")


def active_layers(recipe: dict) -> list[dict]:
    """Layers that take part in the job. Off, or at strength 0, means left out (rule 7)."""
    video = recipe.get("video", {})
    if not video.get("enabled"):
        return []
    out = []
    for layer in video.get("layers", []):
        if not layer.get("enabled"):
            continue
        values = [s.get("value") for s in layer.get("settings", [])]
        if layer.get("type") in ("recover", "filter") and values and all(v == 0 for v in values):
            continue
        out.append(layer)
    return out


def _video_args(recipe: dict, problems: list[Problem]) -> tuple[list[str], int]:
    """Encoder arguments and the bit depth the picture should arrive in."""
    part = recipe.get("encode", {})
    if part.get("mode") == "advanced":
        found = encode.check_video_args(part.get("advanced", ""))
        problems += [Problem(p.level, f"Encode: {p.token + ' ' if p.token else ''}{p.message}") for p in found]
        args = encode.split_args(part.get("advanced", "")) if not any(p.level == "error" for p in found) else []
        depth = 10
        if "-pix_fmt" in args[:-1]:
            fmt = args[args.index("-pix_fmt") + 1]
            depth = 12 if "12" in fmt else 10 if "10" in fmt else 8
        return args, depth
    simple = part.get("simple", {})
    try:
        args = encode.simple_args(simple)
    except encode.EncodeError as exc:
        problems.append(Problem("error", f"Encode: {exc}"))
        return [], 10
    return args, int(simple.get("depth", 10))


def is_rgb(info: MediaInfo) -> bool:
    return info.color_space == "gbr" or info.pix_fmt.startswith(("gbr", "rgb", "bgr"))


def _colour_tags(info: MediaInfo, video_args: list[str], matrix: str = "") -> list[str]:
    """Colour tags for the output. ``matrix`` is the one a VapourSynth job converted with: the output says so,
    so a picture that grew from SD to HD is not read with the HD default instead."""
    tags: list[str] = []
    # An RGB source becomes YUV on the way out: its "gbr" tag would be wrong, and the matrix is BT.709.
    space = MATRIX_TAG.get(matrix, "bt709") if matrix else "bt709" if is_rgb(info) else info.color_space
    for flag, value in (("-color_primaries", info.color_primaries), ("-color_trc", info.color_transfer),
                        ("-colorspace", space)):
        if value not in UNKNOWN and flag not in video_args:
            tags += [flag, value]
    if "-color_range" not in video_args:
        tags += ["-color_range", "pc" if info.color_range == "pc" and not is_rgb(info) else "tv"]
    return tags


#: The muxer may let one stream run at most this far ahead of another (microseconds).
INTERLEAVE_DELTA = "1000000"


def _source_inputs(source: Path) -> list[str]:
    """The source opened twice more: once for audio, once for subtitles, fonts and chapters.

    Two things keep audio next to its video in the file, so seeking works:

    * Separate inputs. Read from one input, a long gap between subtitles holds the
      audio back, then it all arrives at once.
    * ``-max_interleave_delta 1s`` (see ``INTERLEAVE_DELTA``). By default FFmpeg lets
      copied audio run up to 10 seconds ahead of video that arrives slowly (from a
      model, or a slow encoder). A player that seeks to a keyframe then finds that
      moment's audio already passed, and stays silent until it catches up.

    This is what Dino Compile's compile step does, which is known to give files
    that seek correctly. ``+genpts`` regenerates audio timestamps the source lacks.
    """
    return ["-fflags", "+genpts", "-i", str(source), "-i", str(source)]


def track_id(kind: str, n: int) -> str:
    """The id Tracks & names gives a track: ``a1`` for Audio 1, ``s2`` for Subtitles 2."""
    return f"{kind[0].lower()}{n}"


def _carry_streams(audio: int, other: int, info: MediaInfo | None = None, drop: frozenset[str] = frozenset()) -> list[str]:
    """Everything but the video, copied from the source, less the tracks unticked in Tracks & names.

    ``drop`` holds track ids (``a2``, ``s1``), ``f`` for every attachment and ``c`` for chapters.
    Subtitles Matroska cannot hold (MP4's text subtitles) are converted to SRT, keeping their text and timing.
    """
    tracks = info.tracks if info else []
    args: list[str] = []
    for kind, letter, inp in (("Audio", "a", audio), ("Subtitles", "s", other)):
        mine = [t for t in tracks if t.kind == kind]
        if not any(track_id(kind, t.n) in drop for t in mine):
            args += ["-map", f"{inp}:{letter}?"]
        else:
            args += [a for t in mine if track_id(kind, t.n) not in drop for a in ("-map", f"{inp}:{letter}:{t.n - 1}")]
    if "f" not in drop:
        args += ["-map", f"{other}:t?"]
    args += ["-map_chapters", "-1" if "c" in drop else str(other), "-map_metadata", str(other),
             "-c:a", "copy", "-c:s", "copy", "-c:t", "copy"]
    kept_subs = [t for t in tracks if t.kind == "Subtitles" and track_id("Subtitles", t.n) not in drop]
    for n, track in enumerate(kept_subs):
        if track.codec in SUBTITLE_CONVERT:
            args += [f"-c:s:{n}", SUBTITLE_CONVERT[track.codec]]
    return args


def _keeps(info: MediaInfo, drop: frozenset[str]) -> dict[str, int]:
    count = {k: sum(1 for t in info.tracks if t.kind == k and track_id(k, t.n) not in drop)
             for k in ("Audio", "Subtitles")}
    return {**count, "attachments": 0 if "f" in drop else info.attachments,
            "chapters": 0 if "c" in drop else int(bool(info.chapters))}


def plan_job(
    source: Path,
    info: MediaInfo,
    recipe: dict,
    settings: dict,
    *,
    ffmpeg: Path,
    find_model: Any,
    engine_path: Any,
    name: str = "",
    title: str | None = None,
    drop: frozenset[str] | set[str] | list[str] = frozenset(),
) -> Plan:
    """Plan one job.

    ``find_model(id) -> Model`` and ``engine_path(model, w, h, precision) -> Path | None``
    are passed in, so planning needs neither the models folder nor a GPU in tests.
    ``drop`` names the tracks unticked in Tracks & names (see ``_carry_streams``).
    """
    drop = frozenset(drop)
    output = output_path(source, recipe, settings, name)
    plan = Plan(route=ROUTE_REMUX, output=output, partial=partial_of(output), frames=info.frames,
                keeps=_keeps(info, drop))
    problems = plan.problems
    if output.resolve() == source.resolve():
        problems.append(Problem("error", "The output would replace the source. Choose another output folder."))

    layers = active_layers(recipe)
    encode_on = bool(recipe.get("encode", {}).get("enabled"))
    if layers and not encode_on:
        problems.append(Problem("error", "Video layers change the picture, so Encode must be on."))
    video_args, depth = _video_args(recipe, problems) if encode_on else (["-c:v", "copy"], 0)
    precision = "fp32" if settings.get("models.precision") == "fp32" else "fp16"

    head = [str(ffmpeg), "-hide_banner", "-nostdin", "-loglevel", "warning", "-y"]
    rest = []
    if title is not None:
        # The file's title, which players show. After -map_metadata, so it replaces the source's.
        rest += ["-metadata", f"title={title}"]
    rest += ["-max_interleave_delta", INTERLEAVE_DELTA, "-f", "matroska", str(plan.partial)]
    tail = [*_colour_tags(info, video_args), *rest] if encode_on else rest

    if info.covers:
        problems.append(Problem("warn", f"{source.name} has a cover picture, which is not carried into the output."))
    if info.hdr and encode_on:
        problems.append(Problem("warn", f"{source.name} is {info.hdr}. Its colour tags are kept, but the mastering "
                                        "and brightness metadata are not carried yet (Keep HDR arrives in "
                                        "milestone 2)."))
    for kind in info.dynamic_hdr if encode_on else []:
        problems.append(Problem("warn", f"{source.name} has {kind} metadata, which will be dropped. The HDR10 "
                                        "base picture is kept where the file has one."))

    resizes = any(a.split(":")[0] in ("-vf", "-filter") for a in video_args)
    if not layers:
        plan.size = None if resizes else (info.width, info.height)
        plan.route = ROUTE_FFMPEG if encode_on else ROUTE_REMUX
        plan.ffmpeg = [*head, "-progress", "pipe:1", "-i", str(source), *_source_inputs(source),
                       "-map", f"0:{info.video_index}", *_carry_streams(1, 2, info, drop), *video_args, *tail]
        return plan

    plan.route = ROUTE_VS
    lines = [
        f"# Amberkit job script for {source.name}",
        "# Run it by hand with:  vspipe -c y4m <this file> - | ffmpeg -i - ...",
        "import vapoursynth as vs",
        "from amberkit.core.vs_layers import model, recover_detail",
        "core = vs.core",
        "",
        f"clip = core.bs.VideoSource({str(source)!r})",
    ]
    matrix = matrix_of(info)
    rgb_source = is_rgb(info)
    rng = "full" if info.color_range == "pc" and not rgb_source else "limited"
    width, height = info.width, info.height
    before: str | None = None
    in_yuv_float = False
    n_model = 0
    for layer in layers:
        kind = layer.get("type")
        if kind == "model":
            model_id = layer.get("model") or ""
            if not model_id:
                problems.append(Problem("error", "The Model layer has no model chosen."))
                continue
            try:
                m = find_model(model_id)
            except Exception as exc:  # ModelError, or the models folder is gone
                problems.append(Problem("error", str(exc)))
                continue
            if width % m.multiple_of or height % m.multiple_of:
                problems.append(Problem("error", f"{m.name} needs a picture size that is a multiple of "
                                                 f"{m.multiple_of}; this one is {width}×{height}."))
                continue
            # A 16-bit model always gives a 16-bit engine; a 32-bit one follows Settings.
            effective = "fp16" if m.graph_precision == "fp16" else precision
            try:
                engine = engine_path(m, width, height, effective)
            except Exception as exc:  # no GPU or no TensorRT: say so instead of failing the plan
                problems.append(Problem("error", str(exc) if str(exc) else "TensorRT is not available."))
                continue
            if engine is None:
                plan.engines.append(EngineNeed(m, width, height, effective))
                engine_text = f"<engine for {m.name} at {width}×{height}, built before the job>"
            else:
                engine_text = str(engine)
            n_model += 1
            rgb_fmt = "vs.RGBH" if effective == "fp16" else "vs.RGBS"
            lines += ["", f"# Model: {m.name} ({m.scale}×)"]
            if in_yuv_float:
                lines += ["before = clip", f"rgb = core.resize.Bicubic(clip, format={rgb_fmt}, matrix_in_s={matrix!r})"]
            else:
                # The first model reads the source; float YUV is used between layers after it.
                if rgb_source:
                    lines += [f"before = core.resize.Bicubic(clip, format=vs.YUV444PS, matrix_s={matrix!r})",
                              f"rgb = core.resize.Bicubic(clip, format={rgb_fmt})"]
                else:
                    lines += [f"before = core.resize.Bicubic(clip, format=vs.YUV444PS, range_in_s={rng!r})",
                              f"rgb = core.resize.Bicubic(clip, format={rgb_fmt}, matrix_in_s={matrix!r}, "
                              f"range_in_s={rng!r})"]
            lines += [f"up = model(rgb, {engine_text!r})",
                      f"clip = core.resize.Bicubic(up, format=vs.YUV444PS, matrix_s={matrix!r})"]
            before = "before"
            in_yuv_float = True
            width, height = width * m.scale, height * m.scale
        elif kind == "recover":
            amount = next((s.get("value", 0) for s in layer.get("settings", []) if s.get("id") == "amount"), 0)
            if before is None:
                problems.append(Problem("error", "Recover Detail needs a Model layer above it."))
                continue
            lines += ["", f"# Recover Detail: {amount}", f"clip = recover_detail(clip, before, {float(amount)!r})"]
        else:
            problems.append(Problem("error", f"The {layer.get('title', kind)} layer arrives in milestone 2. "
                                             "Switch it off to run this recipe now."))
    if n_model == 0 and not any(p.level == "error" for p in problems):
        problems.append(Problem("error", "Recover Detail needs a Model layer above it."))
    if info.field_order in INTERLACED and n_model:
        problems.append(Problem("warn", f"{source.name} is interlaced. Models expect whole frames, so combing "
                                        "may be enlarged too (Deinterlace arrives with VS filters in milestone 2)."))
    if width % 2 or height % 2:
        problems.append(Problem("error", f"The result would be {width}×{height}. The encoder needs an even width "
                                         "and height; choose a 2× or 4× model, or crop the source."))
    if info.hdr and n_model:
        problems.append(Problem("warn", "Models are trained on standard-range pictures. Running one on HDR is "
                                        "experimental: check the result."))

    out_fmt = {8: "vs.YUV420P8", 12: "vs.YUV420P12"}.get(depth, "vs.YUV420P10")
    lines += ["", "# To the encoder", f"clip = core.resize.Bicubic(clip, format={out_fmt}, range_s={rng!r}, "
              "dither_type='error_diffusion')", "clip.set_output()", ""]
    plan.size = None if resizes else (width, height)
    plan.script = "\n".join(lines)
    # The picture from VapourSynth starts at 0. Where the source's video starts after its audio, it is
    # moved by the same amount, so the copied audio stays in sync.
    offset = ["-itsoffset", f"{info.video_start:.6f}"] if info.video_start > 0.0005 else []
    # The pipe carries no pixel shape, so a source with non-square pixels (DVD, some TV) is given its
    # display shape again.
    aspect = []
    if info.sar != 1 and "-aspect" not in video_args:
        dar = info.sar * info.width / info.height
        aspect = ["-aspect", f"{dar.numerator}:{dar.denominator}"]
    plan.ffmpeg = [*head, *offset, "-f", "yuv4mpegpipe", "-i", "-", *_source_inputs(source), "-map", "0:v:0",
                   *_carry_streams(1, 2, info, drop), *video_args, *aspect,
                   *_colour_tags(info, video_args, matrix), *rest]
    return plan
