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
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import encode, filters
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
    """Layers that take part in the job. Off, or at strength 0, means left out (rule 7): Recover Detail at 0,
    and a filter whose ``bypass`` setting (its strength) is 0."""
    video = recipe.get("video", {})
    if not video.get("enabled"):
        return []
    out = []
    for layer in video.get("layers", []):
        if not layer.get("enabled"):
            continue
        values = {s.get("id"): s.get("value") for s in layer.get("settings", [])}
        if layer.get("type") == "recover" and values and all(v == 0 for v in values.values()):
            continue
        if layer.get("type") == "filter" and layer.get("bypass") and values.get(layer["bypass"]) == 0:
            continue
        out.append(layer)
    return out


#: ffprobe pixel formats → VapourSynth formats, for measuring a script without opening the file.
VS_FORMATS = {"yuv420p": "YUV420P8", "yuvj420p": "YUV420P8", "nv12": "YUV420P8", "yuv420p10le": "YUV420P10",
              "p010le": "YUV420P10", "yuv420p12le": "YUV420P12", "yuv420p16le": "YUV420P16",
              "yuv422p": "YUV422P8", "yuvj422p": "YUV422P8", "yuv422p10le": "YUV422P10", "yuv422p12le": "YUV422P12",
              "yuv444p": "YUV444P8", "yuvj444p": "YUV444P8", "yuv444p10le": "YUV444P10", "yuv444p12le": "YUV444P12",
              "yuv444p16le": "YUV444P16", "gray": "GRAY8", "gray10le": "GRAY10", "gray16le": "GRAY16",
              "gbrp": "RGB24", "rgb24": "RGB24", "bgr24": "RGB24", "gbrp10le": "RGB30", "gbrp16le": "RGB48"}


def vs_format(pix_fmt: str) -> str:
    if pix_fmt in VS_FORMATS:
        return VS_FORMATS[pix_fmt]
    return "YUV420P10" if "10" in pix_fmt else "YUV420P8"


def filter_lines(layer: dict, n: int, matrix: str = "709") -> list[str]:
    """A filter layer as script lines: its code in a function of its own, so one layer's variables never
    leak into the next, called with its settings."""
    args = ", ".join(f"{s['id']}={s['value']!r}" for s in layer.get("settings", []))
    name = f"layer_{n}"
    code = str(layer.get("code") or "").strip("\n") or "pass"
    lines = [f"# VS filter: {layer.get('title', 'Filter')}"
             + (f" (version {layer['version']})" if layer.get("version") else "")]
    if layer.get("format") == "yuv16":
        lines.append(f"clip = to_16bit(clip, matrix={matrix!r})")
    lines += [f"def {name}(clip{', ' if args else ''}{args}):", textwrap.indent(code, "    "), "    return clip",
              f"clip = {name}(clip)"]
    return lines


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
    measure: Any = None,
    plugins: set[str] | None = None,
) -> Plan:
    """Plan one job.

    ``find_model(id) -> Model`` and ``engine_path(model, w, h, precision) -> Path | None``
    are passed in, so planning needs neither the models folder nor a GPU in tests.
    ``drop`` names the tracks unticked in Tracks & names (see ``_carry_streams``).
    ``measure(script) -> {"width", "height", "frames", "fps"}`` runs a script on a blank picture of the
    source's shape, for filters that change the size (``None`` in tests: such filters are an error).
    ``plugins`` are the VapourSynth plugins installed, to check each filter's ``requires``.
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
        "from amberkit.core.vs_layers import model, recover_detail, to_16bit",
        "core = vs.core",
        "",
        f"clip = core.bs.VideoSource({str(source)!r})",
    ]
    # The same script on a blank picture of the source's shape, with each model as a plain enlargement:
    # it tells the size after filters that change it, without opening the file or running a model.
    fps = info.fps or 24
    mlines = [*lines[2:5], f"clip = core.std.BlankClip(format=vs.{vs_format(info.pix_fmt)}, width={info.width}, "
              f"height={info.height}, length={max(1, info.frames)}, fpsnum={fps.numerator}, "
              f"fpsden={fps.denominator}, keep=True)"]
    matrix = matrix_of(info)
    rgb_source = is_rgb(info)
    rng = "full" if info.color_range == "pc" and not rgb_source else "limited"
    width, height = info.width, info.height
    sized = True  # False once a filter may have changed the size: then it is measured
    measured: dict = {}
    before: str | None = None
    in_yuv_float = False
    clip_rgb = rgb_source  # an RGB source stays RGB until a model or a 16-bit YUV filter changes it
    n_model = 0
    deinterlaced = False

    def remeasure() -> bool:
        nonlocal width, height, sized, measured
        if sized:
            return True
        if measure is None:
            problems.append(Problem("error", "A filter that changes the picture size cannot be planned here."))
            return False
        try:
            measured = measure("\n".join(mlines))
        except Exception as exc:  # the script failed on a blank picture: say which layer, in its words
            problems.append(Problem("error", f"A VS filter failed: {exc}"))
            return False
        width, height, sized = int(measured["width"]), int(measured["height"]), True
        return True

    model_tried = False  # a Model layer above, even one with a problem (already reported)
    for n, layer in enumerate(layers, start=1):
        kind = layer.get("type")
        if kind == "model":
            model_tried = True
            model_id = layer.get("model") or ""
            if not model_id:
                problems.append(Problem("error", "The Model layer has no model chosen."))
                continue
            try:
                m = find_model(model_id)
            except Exception as exc:  # ModelError, or the models folder is gone
                problems.append(Problem("error", str(exc)))
                continue
            if not remeasure():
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
                if clip_rgb:
                    lines += [f"before = core.resize.Bicubic(clip, format=vs.YUV444PS, matrix_s={matrix!r})",
                              f"rgb = core.resize.Bicubic(clip, format={rgb_fmt})"]
                else:
                    lines += [f"before = core.resize.Bicubic(clip, format=vs.YUV444PS, range_in_s={rng!r})",
                              f"rgb = core.resize.Bicubic(clip, format={rgb_fmt}, matrix_in_s={matrix!r}, "
                              f"range_in_s={rng!r})"]
            lines += [f"up = model(rgb, {engine_text!r})",
                      f"clip = core.resize.Bicubic(up, format=vs.YUV444PS, matrix_s={matrix!r})"]
            mlines += [f"clip = core.resize.Point(clip, width=clip.width * {m.scale}, height=clip.height * {m.scale}, "
                       "format=vs.YUV444PS)"]
            before = "before"
            in_yuv_float = True
            clip_rgb = False
            width, height = width * m.scale, height * m.scale
        elif kind == "recover":
            amount = next((s.get("value", 0) for s in layer.get("settings", []) if s.get("id") == "amount"), 0)
            if before is None:
                if not model_tried:
                    problems.append(Problem("error", "Recover Detail needs a Model layer above it."))
                continue
            lines += ["", f"# Recover Detail: {amount}", f"clip = recover_detail(clip, before, {float(amount)!r})"]
        elif kind == "filter":
            title = layer.get("title") or "VS filter"
            mistake = filters.check_code(str(layer.get("code") or ""))
            if mistake:
                problems.append(Problem("error", f"The {title} layer's script has a mistake. {mistake}"))
                continue
            missing = [r for r in layer.get("requires", []) if plugins is not None and r not in plugins]
            if missing:
                problems.append(Problem("error", f"The {title} layer needs the VapourSynth plugin "
                                                 f"{', '.join(missing)}, which is not installed. Run the setup script "
                                                 "again, or add the plugin in Settings > Tools & runtime."))
                continue
            code = filter_lines(layer, n, matrix)
            if layer.get("format") == "yuv16":
                clip_rgb = False
            lines += ["", *code]
            mlines += code
            if not layer.get("keeps_size"):
                sized = False
            if layer.get("deinterlaces") and n_model == 0:
                deinterlaced = True
        else:
            problems.append(Problem("error", f"Amberkit does not know the {layer.get('title', kind)} layer. "
                                             "Remove it from the recipe."))
    if layers and not any(p.level == "error" for p in problems):
        if remeasure() and measured:
            fps_in = (fps.numerator, fps.denominator)
            if int(measured["frames"]) != max(1, info.frames) or tuple(measured["fps"]) != fps_in:
                problems.append(Problem("warn", "A VS filter changes the number of frames or the frame rate, so "
                                                "the copied audio and subtitles will not line up with the video."))
            plan.frames = int(measured["frames"])
    if info.field_order in INTERLACED and n_model and not deinterlaced:
        problems.append(Problem("warn", f"{source.name} is interlaced. Models expect whole frames, so combing "
                                        "may be enlarged too. Add a Deinterlace layer above the model."))
    if width % 2 or height % 2:
        problems.append(Problem("error", f"The result would be {width}×{height}. The encoder needs an even width "
                                         "and height; change the size in a Resize or Crop layer, or choose a 2× "
                                         "or 4× model."))
    if info.hdr and n_model:
        problems.append(Problem("warn", "Models are trained on standard-range pictures. Running one on HDR is "
                                        "experimental: check the result."))

    out_fmt = {8: "vs.YUV420P8", 12: "vs.YUV420P12"}.get(depth, "vs.YUV420P10")
    # An RGB source that no model turned into YUV needs the matrix here.
    rgb_left = f", matrix_s={matrix!r}" if clip_rgb else ""
    lines += ["", "# To the encoder", f"clip = core.resize.Bicubic(clip, format={out_fmt}, range_s={rng!r}{rgb_left}, "
              "dither_type='error_diffusion')", "clip.set_output()", ""]
    plan.size = None if resizes else (width, height)
    plan.script = "\n".join(lines)
    # The picture from VapourSynth starts at 0. Where the source's video starts after its audio, it is
    # moved by the same amount, so the copied audio stays in sync.
    offset = ["-itsoffset", f"{info.video_start:.6f}"] if info.video_start > 0.0005 else []
    # The pipe carries no pixel shape, so a source with non-square pixels (DVD, some TV) is given its
    # display shape again.
    aspect = []
    # Only while the size is the source's (times a model's scale): after Resize or Crop, pixels are square.
    if info.sar != 1 and "-aspect" not in video_args and not any(not l.get("keeps_size", True) for l in layers
                                                                 if l.get("type") == "filter"):
        dar = info.sar * info.width / info.height
        aspect = ["-aspect", f"{dar.numerator}:{dar.denominator}"]
    plan.ffmpeg = [*head, *offset, "-f", "yuv4mpegpipe", "-i", "-", *_source_inputs(source), "-map", "0:v:0",
                   *_carry_streams(1, 2, info, drop), *video_args, *aspect,
                   *_colour_tags(info, video_args, matrix), *rest]
    return plan
