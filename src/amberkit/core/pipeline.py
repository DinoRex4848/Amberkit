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

import re
import shlex
import subprocess
import sys
import textwrap
from dataclasses import dataclass, field, replace
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable

from . import audio, encode, filters, library, outputs, recipes, tracks
from .models import Model
from .probe import MediaInfo

ROUTE_VS = "VapourSynth → encode → mux"
ROUTE_FFMPEG = "Encode → mux"
ROUTE_REMUX = "Remux"
#: The video copied from an output made before (its fingerprint matches), the tracks from the source.
ROUTE_REUSE = "Remux, video kept"
#: Names, languages and flags changed in the source itself (MKVToolNix), asked for in Output (rule 9).
ROUTE_IN_PLACE = "Edit in place"

#: ffprobe color names → zimg (VapourSynth resize) names.
MATRIX = {"bt709": "709", "bt470bg": "470bg", "smpte170m": "170m", "smpte240m": "240m", "bt2020nc": "2020ncl",
          "bt2020c": "2020cl", "fcc": "fcc"}
UNKNOWN = {"", "unknown", "unspecified", "reserved"}
#: zimg matrix names → the tag FFmpeg writes for them.
MATRIX_TAG = {v: k for k, v in MATRIX.items()}
#: Subtitle formats Matroska cannot hold as they are, and what they become.
SUBTITLE_CONVERT = {"mov_text": "srt", "tx3g": "srt"}
#: Subtitle formats that can become MP4's text subtitles (styling is lost).
MP4_TEXT_SUBS = {"subrip", "srt", "ass", "ssa", "mov_text", "tx3g", "webvtt", "text"}
#: Audio formats MP4 holds.
MP4_AUDIO = {"aac", "ac3", "eac3", "mp3", "opus", "flac", "alac", "dts"}
INTERLACED = {"tt", "bb", "tb", "bt"}
XYZ12 = {"xyz12le", "xyz12be"}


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
    #: Build a dynamic engine (any size in a range) whatever Settings > Engine shapes says: asked for by hand.
    dynamic: bool = False


@dataclass
class Plan:
    route: str
    output: Path
    partial: Path
    script: str = ""
    ffmpeg: list[str] = field(default_factory=list)
    cover_command: list[str] = field(default_factory=list)
    cover_files: list[Path] = field(default_factory=list)
    frames: int = 0
    engines: list[EngineNeed] = field(default_factory=list)
    #: The picture size the output should have, when Amberkit knows it (no -vf that could change it).
    size: tuple[int, int] | None = None
    #: What the output should hold: audio and subtitle counts, attachments, and whether it has chapters.
    keeps: dict[str, int] = field(default_factory=dict)
    #: The video's length in seconds when a filter or a trim changes it; else None.
    duration: float | None = None
    #: For the preview (VapourSynth route): the script's opening lines up to opening the source, the lines
    #: of the layers, and how to show the result (``display_lines``).
    script_head: list[str] = field(default_factory=list)
    script_layers: list[str] = field(default_factory=list)
    display_lines: list[str] = field(default_factory=list)
    #: The preview can compare against the first layer's color correction, before any later processing.
    source_corrected: bool = False
    #: Models stood in for by a plain enlargement because their engine is not built (preview only).
    stand_ins: list[str] = field(default_factory=list)
    #: For Preview Encode: the line that turns the picture into what the encoder gets, the encoder's FFmpeg
    #: arguments, and how to show its YUV as RGB. None when Encode is off.
    encode_preview: dict | None = None
    #: The output's fingerprint (see core/outputs.py): "video", what makes its picture, and "tracks", which
    #: tracks it carries. Written into the output as tags, so a later run can tell what it can keep.
    fingerprint: dict[str, str] = field(default_factory=dict)
    #: What the output's names and flags should be: "title", and for each audio and subtitle track kept, in
    #: order, its "kind", "name", "lang", "default" and "forced". Compared with an existing output.
    expected: dict[str, Any] = field(default_factory=dict)
    #: The track arrangement the job uses, complete (see core/tracks.py): queued with the job, so the job
    #: does what Start showed even if Settings > Tracks changes before it runs.
    arrangement: list[dict[str, Any]] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)

    @property
    def errors(self) -> list[Problem]:
        return [p for p in self.problems if p.level == "error"]

    def commands_text(self, script_path: str = "job.vpy") -> str:
        """The commands as a person would type them (rule 2)."""
        quote = subprocess.list2cmdline if sys.platform == "win32" else shlex.join
        command = quote(self.ffmpeg)
        if self.script:
            command = f"{quote(['vspipe', '-c', 'y4m', script_path, '-'])} | {command}"
        return quote(self.cover_command) + "\n" + command if self.cover_command else command


def matrix_of(info: MediaInfo) -> str:
    if info.pix_fmt in XYZ12:
        return "709"
    if info.color_space in UNKNOWN or info.color_space == "gbr":
        return "709" if info.height >= 720 else "170m"
    return MATRIX.get(info.color_space, "709")


def clean_name(name: str) -> str:
    """A file name safe on Windows and Linux: no path separators or reserved characters, no trailing dots."""
    name = "".join(c for c in name if c not in '<>:"/\\|?*' and ord(c) >= 32)
    name = name.strip().rstrip(".").strip()
    # Windows keeps these names for devices, with any extension: "CON" or "nul.mkv" cannot be files there.
    if name.split(".")[0].strip().lower() in library.WINDOWS_DEVICES:
        name = f"{name}_"
    return name


def container_of(recipe: dict) -> str:
    """"mkv" or "mp4", from the recipe's Output part."""
    return "mp4" if str(recipe.get("output", {}).get("container") or "MKV").upper() == "MP4" else "mkv"


def output_path(source: Path, recipe: dict, settings: dict, name: str = "") -> Path:
    """Where a job's output goes. ``name`` (without extension) replaces the naming pattern for this file."""
    folder = str(recipe.get("output", {}).get("folder") or settings.get("general.output_folder") or "")
    # A relative folder (as a project file keeps one inside its folder) is beside the source.
    base = (source.parent / folder if not Path(folder).is_absolute() else Path(folder)) if folder \
        else source.parent / "Amberkit"
    if not clean_name(name):
        pattern = str(settings.get("defaults.output_name") or "{name}")
        try:
            name = pattern.format(name=source.stem)
        except (KeyError, IndexError, ValueError):
            name = source.stem
    ext = container_of(recipe)
    name = clean_name(name).removesuffix(f".{ext}").removesuffix(".mkv") or source.stem
    return base / f"{name}.{ext}"


def foreign_folder(folder: str) -> bool:
    """Whether a saved output folder is a path from the other kind of system (``D:\\Out`` read on Linux,
    ``/mnt/out`` read on Windows), which would otherwise be taken as a folder name beside the source."""
    if not folder or Path(folder).is_absolute():
        return False
    return bool(re.match(r"^([A-Za-z]:[\\/]|\\\\|/)", folder))


def one_line(text: str) -> str:
    """Text for a comment line of a script: a line break in a name must not start a line of code."""
    return " ".join(str(text).splitlines())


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
    if pix_fmt in XYZ12:
        return "RGB36"  # BestSource's three unconverted 12-bit XYZ planes
    if pix_fmt in VS_FORMATS:
        return VS_FORMATS[pix_fmt]
    if pix_fmt.startswith(("gbr", "rgb", "bgr")):  # packed or with alpha (bgr0, rgba, rgb48le …)
        return "RGB48" if any(n in pix_fmt for n in ("48", "64", "16")) else "RGB24"
    return "YUV420P10" if "10" in pix_fmt else "YUV420P8"


def source_line(source: Path, index_dir: str = "") -> str:
    """The script line that opens the video. BestSource indexes a file the first time it opens it (a pass
    through the whole file) and keeps the index in ``index_dir``, so later opens are quick."""
    cache = f", cachepath={index_dir!r}" if index_dir else ""
    return f"clip = core.bs.VideoSource({str(source)!r}{cache})"


def source_color_lines(info: MediaInfo | None) -> list[str]:
    """Keep the trimmed XYZ planes available to filters before the ordinary RGB conversion clips them."""
    if info is None or info.pix_fmt not in XYZ12:
        return ["source_xyz = None"]
    return ["source_xyz = clip", "# Cinema XYZ (SMPTE ST 428) to BT.709 RGB",
            "clip = core.resize.Point(clip, format=vs.RGB48, range_in_s='full', range_s='full', "
            "primaries_in_s='st428', transfer_in_s='st428', primaries_s='709', transfer_s='709')"]


def model_stand_in(scale: int, matrix: str) -> list[str]:
    """Model-free enlargement for measuring a recipe or testing a filter on a snippet."""
    return [f"before = core.resize.Point(clip, format=vs.YUV444PS, matrix_s={matrix!r} "
            "if clip.format.color_family == vs.RGB else None)",
            f"clip = core.resize.Point(before, width=clip.width * {scale}, height=clip.height * {scale})"]


def filter_lines(layer: dict, n: int, matrix: str = "709", *, preview: bool = False) -> list[str]:
    """A filter layer as script lines: its code in a function of its own, so one layer's variables never
    leak into the next, called with its settings."""
    args = ", ".join(f"{s['id']}={s['value']!r}" for s in filters.script_settings(layer))
    name = f"layer_{n}"
    code = str(layer.get("code") or "").strip("\n") or "pass"
    lines = [f"# VS filter: {one_line(layer.get('title', 'Filter'))}"
             + (f" (version {one_line(layer['version'])})" if layer.get("version") else "")]
    if layer.get("format") == "yuv16":
        lines.append(f"clip = to_16bit(clip, matrix={matrix!r})")
    origin = filters.preview_crop_origins().get(code) if preview else None
    if origin:
        lines.append("_crop_input = (clip.width, clip.height)")
    lines += [f"def {name}(clip{', ' if args else ''}{args}):", textwrap.indent(code, "    ")]
    if origin:
        left, top = origin
        lines.append(f"    _preview_crops.append((*_crop_input, {left}, {top}, clip.width, clip.height))")
    lines += ["    return clip", f"clip = {name}(clip)"]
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


def hdr_params(info: MediaInfo, style: str) -> str:
    """HDR10 mastering display and light level, in an encoder's own parameter spelling, or ""."""
    m, cll = info.mastering, info.light_level
    if style == "x265":
        parts = ["hdr10=1", "repeat-headers=1"]
        if m:
            c = lambda k: round(m[k] * 50000)  # noqa: E731  (chromaticity in units of 0.00002)
            parts.append(f"master-display=G({c('green_x')},{c('green_y')})B({c('blue_x')},{c('blue_y')})"
                         f"R({c('red_x')},{c('red_y')})WP({c('white_point_x')},{c('white_point_y')})"
                         f"L({round(m['max_luminance'] * 10000)},{round(m['min_luminance'] * 10000)})")
        if cll:
            parts.append(f"max-cll={cll[0]},{cll[1]}")
        return ":".join(parts)
    if style == "svtav1":
        parts = ["enable-hdr=1"]
        if m:
            f = lambda k: f"{m[k]:.4f}"  # noqa: E731
            parts.append(f"mastering-display=G({f('green_x')},{f('green_y')})B({f('blue_x')},{f('blue_y')})"
                         f"R({f('red_x')},{f('red_y')})WP({f('white_point_x')},{f('white_point_y')})"
                         f"L({m['max_luminance']:.4f},{m['min_luminance']:.4f})")
        if cll:
            parts.append(f"content-light={cll[0]},{cll[1]}")
        return ":".join(parts)
    return ""


def _merge_params(args: list[str], option: str, params: str) -> list[str]:
    """Add ``params`` to ``option`` (``-x265-params``), joining any already there."""
    if option in args[:-1]:
        i = args.index(option) + 1
        return [*args[:i], f"{args[i]}:{params}", *args[i + 1:]]
    return [*args, option, params]


def _keep_hdr(source: Path, info: MediaInfo, recipe: dict, video_args: list[str], depth: int,
              problems: list[Problem]) -> list[str]:
    """Carry an HDR source's metadata into the encode when Keep HDR is on, or say what will be lost (rule 8).
    Color tags (PQ or HLG, BT.2020) are always carried; this is the mastering and light-level metadata."""
    part = recipe.get("encode", {})
    lost = f"{source.name} is {info.hdr}."
    if part.get("mode") == "advanced":
        if info.hdr == "HDR10" and not any("master-display" in a or "mastering-display" in a for a in video_args):
            problems.append(Problem("warn", f"{lost} Its color tags are kept, but Advanced arguments carry its "
                                            "mastering metadata only if you add it (x265: master-display, "
                                            "SVT-AV1: mastering-display)."))
        return video_args
    simple = part.get("simple", {})
    try:
        enc = encode.encoder(str(simple.get("encoder", "")))
    except encode.EncodeError:
        return video_args
    if depth == 8:
        problems.append(Problem("warn", f"{lost} An 8-bit encode will show banding in HDR. Choose 10-bit in Encode."))
    if not enc["hdr"]:
        problems.append(Problem("warn", f"{lost} {enc['label']} cannot encode HDR: the color tags are kept but the "
                                        "picture is not made for HDR. Choose AV1 or HEVC to keep HDR."))
        return video_args
    if not simple.get("keep_hdr", True):
        problems.append(Problem("warn", f"{lost} Keep HDR is off in Encode, so its mastering and light-level metadata "
                                        "will be dropped. The color tags are kept."))
        return video_args
    if info.hdr != "HDR10" or not (info.mastering or info.light_level):
        return video_args  # HLG, or HDR10 without static metadata: the color tags are all there is
    style = enc.get("hdr_meta", "")
    if not style:
        problems.append(Problem("warn", f"{lost} {enc['label']} cannot write HDR10 mastering metadata: the color "
                                        "tags are kept, the mastering and light-level metadata are not."))
        return video_args
    return _merge_params(video_args, f"-{style}-params" if style != "x265" else "-x265-params",
                         hdr_params(info, style))


def _encode_preview(video_args: list[str], depth: int, matrix: str, rng: str, rgb: bool,
                    size: tuple[int, int], source_rgb: bool | None = None) -> dict:
    """What Preview Encode and the encoding benchmark need: the picture in the encoder's format, the encoder's
    own arguments, and the size of the picture FFmpeg is handed (before any -vf in the arguments)."""
    fmt = {8: "YUV420P8", 12: "YUV420P12"}.get(depth, "YUV420P10")
    left = f", matrix_s={matrix!r}" if rgb else ""
    return {"to_encoder": f"clip = core.resize.Bicubic(clip, format=vs.{fmt}, range_s={rng!r}{left}, "
                          "dither_type='error_diffusion')",
            "video_args": list(video_args), "format": fmt, "matrix": matrix, "range": rng,
            "rgb": rgb if source_rgb is None else source_rgb,
            "width": size[0], "height": size[1]}


def display_source_line(info: MediaInfo) -> str:
    """The preview's script line that turns the source picture (``source``) into 8-bit RGB for the screen."""
    if is_rgb(info):
        return "source = core.resize.Bicubic(source, format=vs.RGB24)"
    rng = "full" if info.color_range == "pc" else "limited"
    return (f"source = core.resize.Bicubic(source, format=vs.RGB24, matrix_in_s={matrix_of(info)!r}, "
            f"range_in_s={rng!r}, dither_type='error_diffusion')")


def is_rgb(info: MediaInfo) -> bool:
    return info.pix_fmt in XYZ12 or info.color_space == "gbr" or info.pix_fmt.startswith(("gbr", "rgb", "bgr"))


def _color_tags(info: MediaInfo, video_args: list[str], matrix: str = "") -> list[str]:
    """Color tags for the output. ``matrix`` is the one a VapourSynth job converted with: the output says so,
    so a picture that grew from SD to HD is not read with the HD default instead."""
    tags: list[str] = []
    # An RGB source becomes YUV on the way out: its "gbr" tag would be wrong, and the matrix is BT.709.
    space = MATRIX_TAG.get(matrix, "bt709") if matrix else "bt709" if is_rgb(info) else info.color_space
    converted_xyz = info.pix_fmt in XYZ12 and bool(matrix)
    for flag, value in (("-color_primaries", "bt709" if converted_xyz else info.color_primaries),
                        ("-color_trc", "bt709" if converted_xyz else info.color_transfer),
                        ("-colorspace", space)):
        if value not in UNKNOWN and flag not in video_args:
            tags += [flag, value]
    if "-color_range" not in video_args:
        tags += ["-color_range", "pc" if info.color_range == "pc" and not is_rgb(info) else "tv"]
    return tags


#: The muxer may let one stream run at most this far ahead of another (microseconds).
INTERLEAVE_DELTA = "1000000"
#: With audio converted, allow up to 30 seconds (microseconds). With 1s, encoded audio is written up
#: to ~13 seconds ahead while a slow video encoder (SVT-AV1) empties its lookahead (copied audio is
#: held back by FFmpeg until then, so it does not need this). Using 0 (unlimited) would instead stall
#: writing to disk forever whenever a sparse subtitle track ends early in the file, buffering the rest
#: of the episode in RAM until OOM; 30 seconds covers slow encoder lookaheads while capping subtitle-gap
#: buffering to a few dozen MB.
INTERLEAVE_STRICT = "30000000"


#: How much earlier than -ss FFmpeg seeks when a video has B-frames (3/23 of a second, in its source).
SEEK_BACK = 3 / 23


def _source_inputs(source: Path, seek: list[str] | None = None) -> list[str]:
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

    ``seek`` (``-ss``/``-to``) opens both at a trim's start and end, so audio, subtitles and chapters are
    cut with the video.
    """
    seek = seek or []
    return ["-fflags", "+genpts", *seek, "-i", str(source), *seek, "-i", str(source)]


track_id = tracks.track_id


def container_drops(info: MediaInfo, drop: frozenset[str], container: str,
                    video_only: bool, converted: frozenset[str] = frozenset()) -> tuple[frozenset[str], list[str]]:
    """Tracks the output cannot hold, added to ``drop``, with a warning for each kind (rule 8).
    Video only leaves out everything but the picture, as asked. ``converted`` audio tracks become a format
    chosen in Tracks, which MP4 holds."""
    every = {track_id(t.kind, t.n) for t in info.tracks} | {"f", "c", "p"}
    if video_only:
        return frozenset(every), []
    if container != "mp4":
        return drop, []
    out, warnings = set(drop), []
    images = [t for t in info.tracks if t.kind == "Subtitles" and t.codec not in MP4_TEXT_SUBS]
    audio = [t for t in info.tracks if t.kind == "Audio" and t.codec not in MP4_AUDIO
             and track_id(t.kind, t.n) not in converted]
    styled = [t for t in info.tracks if t.kind == "Subtitles" and t.codec in ("ass", "ssa")
              and track_id(t.kind, t.n) not in drop]
    for found, why in ((images, "picture-based subtitles ({})"), (audio, "{} audio")):
        kept = [t for t in found if track_id(t.kind, t.n) not in drop]
        if kept:
            out |= {track_id(t.kind, t.n) for t in kept}
            formats = ", ".join(sorted({t.fmt for t in kept}))
            warnings.append(f"MP4 cannot hold {why.format(formats)}; {len(kept)} track{'s' if len(kept) != 1 else ''} "
                            "will be left out. MKV keeps everything"
                            + (", or convert the audio in Tracks." if why.endswith("audio") else "."))
    if info.attachments and "f" not in drop:
        out.add("f")
        warnings.append(f"MP4 cannot hold attachments; the {info.attachments} font{'s' if info.attachments != 1 else ''} "
                        "will be left out, so styled subtitles lose their fonts.")
    if info.covers and "p" not in drop:
        out.add("p")
        warnings.append("Amberkit leaves cover art out of MP4 files. Choose MKV to keep it.")
    if styled:
        warnings.append("MP4 subtitles are plain text: the styling of ASS subtitles (fonts, positions, karaoke) is lost.")
    return frozenset(out), warnings


def _carry_streams(audio_in: int, other: int, info: MediaInfo | None = None, drop: frozenset[str] = frozenset(),
                   container: str = "mkv", arrangement: list[dict[str, Any]] | None = None,
                   problems: list[Problem] | None = None) -> list[str]:
    """Everything but the video, from the source, as the track arrangement says (see core/tracks.py):
    the tracks kept, in its order, with its names, languages and default and forced flags. Audio is copied,
    or converted where Tracks says so (see core/audio.py); what stops a conversion goes in ``problems``.

    ``drop`` also includes tracks the container cannot hold. The non-media choices are ``f`` for
    non-image attachments, ``p`` for artwork and ``c`` for chapters. Subtitles Matroska cannot hold (MP4's text subtitles) are
    converted to SRT, keeping their text and timing.
    """
    args: list[str] = []
    if info is None:
        args += ["-map", f"{audio_in}:a?", "-map", f"{other}:s?"]
        kept_subs: list = []
        codecs = ["-c:a", "copy"]
    else:
        arrangement = arrangement if arrangement is not None else tracks.source_arrangement(info)
        by_id = {track_id(t.kind, t.n): t for t in info.tracks}
        chosen = [(c, by_id[c["id"]]) for c in arrangement
                  if c["id"] in by_id and c["keep"] and c["id"] not in drop]
        meta: list[str] = []
        kept_subs = []
        codecs = []
        for kind, letter, inp in (("Audio", "a", audio_in), ("Subtitles", "s", other)):
            mine = [(c, t) for c, t in chosen if t.kind == kind]
            for k, (choice, t) in enumerate(mine):
                args += ["-map", f"{inp}:{letter}:{t.n - 1}"]
                if choice["name"] != t.title:
                    meta += [f"-metadata:s:{letter}:{k}", f"title={choice['name']}"]
                if choice["lang"] != t.code:
                    meta += [f"-metadata:s:{letter}:{k}", f"language={choice['lang']}"]
                # Only Default and Forced change: the source's other flags (commentary, hearing impaired,
                # original language...) stay as the source has them.
                flags = "".join(f"{'+' if choice[f] else '-'}{f}" for f in ("default", "forced"))
                meta += [f"-disposition:{letter}:{k}", flags]
                if kind == "Audio":
                    found, why = audio.stream_args(choice.get("convert"), t, k)
                    codecs += found
                    if problems is not None:
                        problems += [Problem("error", f"Tracks, audio {t.n}: {w}") for w in why]
            if kind == "Subtitles":
                kept_subs = [t for _, t in mine]
        if not any(c.get("convert") for c, t in chosen if t.kind == "Audio"):
            codecs = ["-c:a", "copy"]  # every audio track copied: one option says so
        args += meta
    images = [p for p in info.artwork if p.attachment] if info else []
    if "f" not in drop:
        args += ["-map", f"{other}:t?"]
        if "p" in drop:
            for picture in images:
                args += ["-map", f"-{other}:{picture.index}"]
    elif "p" not in drop:
        for picture in images:
            args += ["-map", f"{other}:{picture.index}"]
    # MP4 holds text subtitles only as its own format, mov_text.
    args += ["-map_chapters", "-1" if "c" in drop else str(other), "-map_metadata", str(other),
             *codecs, "-c:s", "mov_text" if container == "mp4" else "copy", "-c:t", "copy"]
    if container == "mp4":
        return args
    for n, track in enumerate(kept_subs):
        if track.codec in SUBTITLE_CONVERT:
            args += [f"-c:s:{n}", SUBTITLE_CONVERT[track.codec]]
    return args


def _keeps(info: MediaInfo, drop: frozenset[str]) -> dict[str, int]:
    count = {k: sum(1 for t in info.tracks if t.kind == k and track_id(k, t.n) not in drop)
             for k in ("Audio", "Subtitles")}
    return {**count, "attachments": 0 if "f" in drop else info.attachments,
            "covers": 0 if "p" in drop else len(info.artwork),
            "chapters": 0 if "c" in drop else int(bool(info.chapters))}


def _attach_covers(plan: Plan, source: Path, info: MediaInfo, ffmpeg: Path, folder: Path) -> list[str]:
    """Mapping an attached picture directly makes a second playable video in Matroska.
    Copy its packet before any trim, then attach it after the mapped attachments.
    Only generated names are used on disk, never a filename from the source.
    """
    pictures = [p for p in info.artwork if not p.attachment]
    if not pictures:
        return []
    # FFmpeg queues attached pictures on seek. Seek near the end because it can read the
    # rest of a movie looking for a second packet even with -frames:v 1 and stream copy.
    plan.cover_command = [str(ffmpeg), "-nostdin", "-loglevel", "error", "-n", "-sseof", "-1", "-i", str(source)]
    offset = plan.keeps["attachments"] + len(info.artwork) - len(pictures)
    args = []
    used = set()
    for n, pic in enumerate(pictures):
        ext = "jpg" if pic.mime == "image/jpeg" else pic.mime.split("/")[1]
        path = folder / f"artwork-{n + 1}.{ext}"
        plan.cover_files.append(path)
        plan.cover_command += ["-map", f"0:{pic.index}", "-c", "copy", "-frames:v", "1", "-f", "data", str(path)]
        # Keep standard Matroska thumbnail and landscape names. MP4 has no attachment names.
        name = pic.filename.lower()
        if not re.fullmatch(r"(small_)?cover(_land)?\.(jpg|jpeg|png|bmp|webp|gif)", name) or name in used:
            name = f"cover.{ext}" if f"cover.{ext}" not in used else f"cover-{n + 1}.{ext}"
        used.add(name)
        meta = f"-metadata:s:t:{offset + n}"
        args += ["-attach", str(path), meta, f"mimetype={pic.mime}", meta, f"filename={name}"]
    return args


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
    arrangement: list[dict[str, Any]] | None = None,
    measure: Any = None,
    plugins: set[str] | None = None,
    index_dir: str = "",
    trim: tuple[int, int] | list[int] | None = None,
    preview: bool = False,
    keyframe: Callable[[Path, int, float], float] | None = None,
    reuse_from: Path | None = None,
    job_dir: Path = Path("."),
) -> Plan:
    """Plan one job.

    ``find_model(id) -> Model`` and ``engine_path(model, w, h, precision) -> Path | None``
    are passed in, so planning needs neither the models folder nor a GPU in tests.
    ``arrangement`` is the file's track arrangement from Tracks (see core/tracks.py): which tracks
    are kept, in what order, named and flagged how. ``drop`` names tracks to leave out on top of it.
    ``measure(script) -> {"width", "height", "frames", "fps"}`` runs a script on a blank picture of the
    source's shape, for filters that change the size (``None`` in tests: such filters are an error).
    ``plugins`` are the VapourSynth plugins installed, to check each filter's ``requires``.
    ``index_dir`` is where BestSource keeps its frame index (otherwise a folder in the user's home).
    ``trim`` is the first and last frame to keep (both kept); ``None`` keeps the whole file.
    ``keyframe(path, stream, seconds)`` finds the last keyframe at or before a time, for a trim with the
    video copied, which starts there (``None`` in tests: the trim start is taken as a keyframe).
    ``reuse_from`` is an output made before whose picture is the one wanted (see core/outputs.py): the job
    copies its video and takes the tracks from the source, instead of making the picture again.
    ``job_dir`` holds temporary cover pictures. Command previews show relative paths.
    ``preview`` plans for the preview: a model whose engine is not built is stood in by a plain
    enlargement (named in ``plan.stand_ins``) instead of needing a build.
    """
    # Tracks or Metadata switched off: what was set there is not used, and the source's is copied.
    tracks_on, metadata_on = recipes.parts_on(recipe)
    # Choices made in a part that is off are not used, and the check before Start says so (rule 8).
    ignored = []
    rules = tracks.rules_from(settings)
    arrangement = tracks.arrangement_of(info, arrangement, drop, rules)
    if not tracks_on:
        if tracks.is_changed(info, arrangement, rules):
            ignored.append(("Tracks", "the source's tracks are copied as they are, whatever was changed there"))
        arrangement = tracks.source_arrangement(info)
    drop = tracks.dropped(arrangement)
    if not metadata_on:
        if name or title is not None:
            ignored.append(("Metadata", "the output names and titles typed there are not used"))
        name, title = "", None
    container = container_of(recipe)
    converted = frozenset(c["id"] for c in arrangement if c.get("convert"))
    drop, container_warnings = container_drops(info, frozenset(drop), container,
                                               bool(recipe.get("output", {}).get("video_only")), converted)
    in_place = bool(recipe.get("output", {}).get("in_place"))
    output = source if in_place else output_path(source, recipe, settings, name)
    plan = Plan(route=ROUTE_REMUX, output=output, partial=partial_of(output), frames=info.frames,
                keeps=_keeps(info, drop))
    problems = plan.problems
    for part, what in ignored:
        problems.append(Problem("warn", f"{part} is off, so {what}. Turn it on in the recipe to use them."))
    # A trim: the frames kept, and where they are in the file (every input is opened at the same place).
    fps = info.fps or 24
    first, last = 0, max(0, info.frames - 1)
    seek: list[str] = []
    end = 0.0
    if trim is not None:
        first, last = sorted((max(0, min(int(trim[0]), last)), max(0, min(int(trim[1]), last))))
        if (first, last) == (0, max(0, info.frames - 1)):
            trim = None
    if trim is not None:
        start = info.video_start + first / fps
        end = float(info.video_start + (last + 1) / fps)
        # Half a frame before the next one: timestamps are stored rounded (to milliseconds in Matroska),
        # so the next frame can sit a hair before its exact time, and -to at that time would keep it.
        seek = ["-ss", f"{float(start):.6f}", "-to", f"{end - 0.5 / float(fps):.6f}"]
        plan.frames = last - first + 1
        plan.duration = plan.frames / float(fps)
        plan.keeps["chapters"] = -1  # a trim may leave out some or all chapters: not checked
    kept = plan.frames
    problems += [Problem("warn", w) for w in container_warnings]
    if output.resolve() == source.resolve():
        if not in_place:
            problems.append(Problem("error", "The output would replace the source. Choose another output folder."))
    out_folder = str(recipe.get("output", {}).get("folder") or "")
    if foreign_folder(out_folder):
        problems.append(Problem("error", f"The output folder {out_folder} is a path from another computer. "
                                         "Choose an output folder in Output."))

    layers = active_layers(recipe)
    encode_on = bool(recipe.get("encode", {}).get("enabled"))
    if layers and not encode_on:
        problems.append(Problem("error", "Video layers change the picture, so Encode must be on."))
    video_args, depth = _video_args(recipe, problems) if encode_on else (["-c:v", "copy"], 0)
    if info.hdr and encode_on:
        video_args = _keep_hdr(source, info, recipe, video_args, depth, problems)
    precision = "fp32" if settings.get("models.precision") == "fp32" else "fp16"

    head = [str(ffmpeg), "-hide_banner", "-nostdin", "-loglevel", "warning", "-y"]
    rest = []
    if not in_place and "p" not in drop:
        if info.covers > len(info.artwork):
            problems.append(Problem("warn", f"{source.name} has an unsupported cover picture format. "
                                            "Pictures in that format will be left out."))
        rest += _attach_covers(plan, source, info, ffmpeg, job_dir)
    if title is not None:
        # The file's title, which players show. After -map_metadata, so it replaces the source's.
        rest += ["-metadata", f"title={title}"]
    plan.arrangement = arrangement
    model_files = {}
    for layer in layers:
        if layer.get("type") == "model" and layer.get("model"):
            try:
                model_files[str(layer["model"])] = outputs.model_key(find_model(layer["model"]).path)
            except Exception:  # noqa: BLE001 - a missing model is reported by the model layer below
                model_files[str(layer["model"])] = ""
    artwork = outputs.artwork_key(info, ffmpeg) if plan.keeps["covers"] and not in_place else ""
    # Keep the original sampling point and frame estimate for existing output fingerprints.
    identity = info
    if info.header_timing:
        duration, frames = info.header_timing
        identity = replace(info, duration=duration, frames=frames)
    plan.fingerprint = outputs.fingerprint(identity, layers, video_args, precision if layers else "",
                                           [first, last] if seek else None, arrangement, drop, container,
                                           outputs.source_key(source, ffmpeg, identity.duration), model_files, artwork)
    plan.expected = outputs.expected(info, arrangement, drop, title, container)
    if container == "mp4" and any(t.get("name") for t in outputs.expected(info, arrangement, drop, title)["tracks"]):
        problems.append(Problem("warn", "MP4 cannot store track names, so the outputs' tracks have none. MKV keeps "
                                        "them."))
    rest += outputs.tag_args(plan.fingerprint)
    muxer = (["-f", "mp4", "-movflags", "+faststart+use_metadata_tags"] if container == "mp4"
             else ["-f", "matroska"])
    if seek and (encode_on or reuse_from is not None):
        # The copied audio and subtitles start at the trim too, not at the keyframe before it as a copy
        # otherwise would (the encoded picture starts on the exact frame). -t leaves out chapters after
        # the end. (Not -frames:v: with it FFmpeg lets copied audio run seconds ahead of a slow encoder.)
        rest += ["-copypriorss", "0", "-t", f"{float(plan.duration or 0):.6f}"]
    rest += ["-max_interleave_delta", INTERLEAVE_STRICT if converted else INTERLEAVE_DELTA, *muxer,
             str(plan.partial)]
    tail = [*_color_tags(info, video_args), *rest] if encode_on else rest

    if info.extra_video:
        problems.append(Problem("warn", f"{source.name} has {info.extra_video + 1} video streams. Only the first is "
                                        "carried into the output."))
    if info.data_streams:
        problems.append(Problem("warn", f"{source.name} has {info.data_streams} data stream"
                                        f"{'s' if info.data_streams != 1 else ''} (such as timecode), which "
                                        f"{'are' if info.data_streams != 1 else 'is'} not carried into the output."))
    for kind in info.dynamic_hdr if encode_on else []:
        problems.append(Problem("warn", f"{source.name} has {kind} metadata, which will be dropped. The HDR10 "
                                        "base picture is kept where the file has one."))

    resizes = any(a.split(":")[0] in ("-vf", "-filter") for a in video_args)
    if in_place:
        # The file itself gets new names and flags: nothing else can change without writing a new file.
        plan.route = ROUTE_IN_PLACE
        plan.size, plan.script, plan.ffmpeg, plan.fingerprint = None, "", [], {}
        why = ""
        media = [c for c in arrangement if c["id"][:1] in "as"]
        source_order = [c["id"] for c in tracks.source_arrangement(info) if c["id"][:1] in "as"]
        if layers:
            why = "it has video layers on"
        elif encode_on:
            why = "Encode is on"
        elif source.suffix.lower() != ".mkv" or container != "mkv":
            why = "only MKV files can be edited in place"
        elif seek:
            why = "the file has a trim"
        elif name:
            why = "an output name is typed for it (a file edited in place keeps its name)"
        elif drop or [c["id"] for c in media] != source_order:
            why = "tracks are left out or moved, which needs a new file"
        elif converted:
            why = "audio is converted in Tracks, which needs a new file"
        if why:
            problems.append(Problem("error", f"{source.name} cannot be edited in place: {why}. Turn off Edit in "
                                             "place in Output to write a new file instead."))
        plan.expected = outputs.expected(info, arrangement, drop, title)
        plan.arrangement = arrangement
        return plan
    if reuse_from is not None:
        # The picture is already made: copied from the earlier output, whose timing it keeps (a trim is in
        # it already, so only the source's tracks are cut).
        plan.route = ROUTE_REUSE
        plan.size = None
        plan.script = ""
        plan.ffmpeg = [*head, "-progress", "pipe:1", "-i", str(reuse_from), *_source_inputs(source, seek),
                       "-map", "0:V:0", *_carry_streams(1, 2, info, drop, container, arrangement, problems), "-c:v", "copy",
                       *rest]
        return plan
    if not layers:
        if encode_on:
            rgb = is_rgb(info)
            rng = "full" if info.color_range == "pc" and not rgb else "limited"
            plan.encode_preview = _encode_preview(video_args, depth, matrix_of(info), rng, rgb,
                                                 (info.width, info.height))
        plan.size = None if resizes else (info.width, info.height)
        plan.route = ROUTE_FFMPEG if encode_on else ROUTE_REMUX
        chapters: list[str] = []
        carry = _carry_streams(1, 2, info, drop, container, arrangement, problems)
        if seek and not encode_on:
            # A copied video starts at the keyframe before the trim, and the audio and subtitles with it.
            start = info.video_start + first / fps
            key = start
            if keyframe is not None:
                try:
                    key = min(start, keyframe(source, info.video_index, start))
                except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
                    key = start
            if info.b_frames:
                # With B-frames FFmpeg seeks a little before -ss, which from a keyframe (or just after one)
                # would land on the keyframe before it, a whole stretch earlier. Asking for a moment just
                # after the keyframe plus that much lands on it.
                seek[1] = f"{max(start, key + SEEK_BACK + 0.001):.6f}"
            if first > 0 and key < start - 0.5 / float(fps):
                problems.append(Problem("warn", f"{source.name}: copying the video can only cut at keyframes, so "
                                                f"the output starts {start - key:.1f} seconds before the trim "
                                                "start, at a keyframe. Turn Encode on to cut on the exact frame."))
            plan.duration = end - key
            # Chapters come from a source opened at no time but moved by the keyframe's, so they land where
            # the picture is; -t leaves out those after the end.
            if "-map_chapters" in carry and carry[carry.index("-map_chapters") + 1] != "-1":
                carry[carry.index("-map_chapters") + 1] = "3"
                chapters = ["-itsoffset", f"{-key:.6f}", "-i", str(source)]
            tail = ["-t", f"{plan.duration:.6f}", *tail]
        plan.ffmpeg = [*head, "-progress", "pipe:1", *seek, "-i", str(source), *_source_inputs(source, seek),
                       *chapters, "-map", f"0:{info.video_index}", *carry, *video_args, *tail]
        return plan

    plan.route = ROUTE_VS
    mem_gb = max(0, int(settings.get("queue.memory_limit") or 0))
    cache_lines = ([f"core.max_cache_size = min(core.max_cache_size, {mem_gb * 1024})  # {mem_gb} GB cap"]
                   if mem_gb else [])
    lines = [
        f"# Amberkit job script for {one_line(source.name)}",
        "# Run it by hand with:  vspipe -c y4m <this file> - | ffmpeg -i - ...",
        "import vapoursynth as vs",
        "from amberkit.core.vs_layers import model, recover_detail, to_16bit",
        "core = vs.core",
        *cache_lines,
        "before = None",
        "",
        source_line(source, index_dir),
    ]
    plan.script_head = list(lines)
    if trim is not None:
        lines += [f"clip = clip[{first}:{last + 1}]  # trim: frames {first} to {last}"]
    lines += [*source_color_lines(info), "original = clip"]
    layers_start = len(lines)
    # The same script on a blank picture of the source's shape, with each model as a plain enlargement:
    # it tells the size after filters that change it, without opening the file or running a model.
    mlines = ["import vapoursynth as vs", "from amberkit.core.vs_layers import model, recover_detail, to_16bit",
              "core = vs.core", "before = None",
              f"clip = core.std.BlankClip(format=vs.{vs_format(info.pix_fmt)}, width={info.width}, "
              f"height={info.height}, length={max(1, kept)}, fpsnum={fps.numerator}, "
              f"fpsden={fps.denominator}, keep=True)", *source_color_lines(info), "original = clip"]
    if preview:
        lines.append("_preview_crops = []")
        mlines.append("_preview_crops = []")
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
    has_filter = False
    resized_after_model = False  # a filter that may change the size ran after the last model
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
            stand_in = False
            if engine is None and preview:
                stand_in = True
                plan.stand_ins.append(f"{m.name} at {width}×{height}")
                engine_text = ""
            elif engine is None:
                plan.engines.append(EngineNeed(m, width, height, effective))
                engine_text = f"<engine for {m.name} at {width}×{height}, built before the job>"
            else:
                engine_text = str(engine)
            n_model += 1
            rgb_fmt = "vs.RGBH" if effective == "fp16" else "vs.RGBS"
            lines += ["", f"# Model: {one_line(m.name)} ({m.scale}×)"]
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
            if stand_in:
                # Preview only: no engine yet, so a plain enlargement shows the size and the layers after it.
                lines += [f"up = core.resize.Bicubic(rgb, width=rgb.width * {m.scale}, height=rgb.height * {m.scale})"]
            elif preview:
                # One session: the preview renders one frame at a time, and each holds GPU memory.
                lines += [f"up = model(rgb, {engine_text!r}, sessions=1)"]
            else:
                lines += [f"up = model(rgb, {engine_text!r})"]
            if n < len(layers):
                lines += [f"clip = core.resize.Bicubic(up, format=vs.YUV444PS, matrix_s={matrix!r})"]
                in_yuv_float = True
                clip_rgb = False
            else:
                # Last layer: skip the extra 4K YUV444PS pass; the final line converts RGB straight to the encoder's YUV.
                lines += ["clip = up"]
                in_yuv_float = False
                clip_rgb = True
            mlines += model_stand_in(m.scale, matrix)
            before = "before"
            resized_after_model = False
            width, height = width * m.scale, height * m.scale
        elif kind == "recover":
            amount = next((s.get("value", 0) for s in layer.get("settings", []) if s.get("id") == "amount"), 0)
            if before is None:
                if not model_tried:
                    problems.append(Problem("error", "Recover Detail needs a Model layer above it."))
                continue
            if resized_after_model:
                problems.append(Problem("error", "Recover Detail mixes in the picture from before the model, so it "
                                                 "must sit above any layer that crops or resizes after the model."))
                continue
            lines += ["", f"# Recover Detail: {amount}", f"clip = recover_detail(clip, before, {float(amount)!r})"]
        elif kind == "filter":
            title = one_line(layer.get("title") or "VS filter")
            if layer.get("missing"):
                problems.append(Problem("error", f"The {title} layer uses the VS filter {layer.get('filter')}, "
                                                 "which is not installed. Import it, or remove the layer."))
                continue
            try:
                filters.check_setting_ids(layer.get("settings", []))
            except filters.FilterError as exc:
                problems.append(Problem("error", f"The {title} layer: {exc}"))
                continue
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
            if filters.needs_model(layer):
                if before is None:
                    if not model_tried:
                        problems.append(Problem("error", f"{title} needs a Model layer above it."))
                    continue
                if resized_after_model:
                    problems.append(Problem("error", f"{title} compares with the picture from before the model, so it "
                                                     "must sit above any layer that crops or resizes after the model."))
                    continue
            code = filter_lines(layer, n, matrix, preview=preview)
            has_filter = True
            if layer.get("format") == "yuv16":
                clip_rgb = False
            lines += ["", *code]
            if preview and n == 1 and filters.correct_source_preview(layer):
                # Keep the same node, including partial strength, without changing original or the model input.
                lines.append("_preview_source = clip")
                plan.source_corrected = True
            mlines += code
            if not layer.get("keeps_size"):
                sized = False
                resized_after_model = before is not None
            if layer.get("deinterlaces") and n_model == 0:
                deinterlaced = True
        else:
            problems.append(Problem("error", f"Amberkit does not know the {layer.get('title', kind)} layer. "
                                             "Remove it from the recipe."))
    # A filter can change the length or frame rate even when it keeps the size: measure whenever one runs.
    if has_filter and measure is not None:
        sized = False
    if layers and not any(p.level == "error" for p in problems):
        if remeasure() and measured:
            fps_in = (fps.numerator, fps.denominator)
            if int(measured["frames"]) != max(1, kept) or tuple(measured["fps"]) != fps_in:
                problems.append(Problem("warn", "A VS filter changes the number of frames or the frame rate, so "
                                                "the copied audio and subtitles will not line up with the video."))
            plan.frames = int(measured["frames"])
            mfps = Fraction(int(measured["fps"][0]), int(measured["fps"][1] or 1)) if measured["fps"][0] else None
            if mfps and (plan.frames != max(1, kept) or tuple(measured["fps"]) != fps_in):
                plan.duration = plan.frames / float(mfps)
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
    plan.script_layers = lines[layers_start:]
    to_encoder = (f"clip = core.resize.Bicubic(clip, format={out_fmt}, range_s={rng!r}{rgb_left}, "
                  "dither_type='error_diffusion')")
    # The preview shows what the encoder gets, turned into RGB for the screen.
    plan.display_lines = [to_encoder, f"clip = core.resize.Bicubic(clip, format=vs.RGB24, matrix_in_s={matrix!r}, "
                                      f"range_in_s={rng!r}, dither_type='error_diffusion')"]
    lines += ["", "# To the encoder", to_encoder, "clip.set_output()", ""]
    plan.encode_preview = _encode_preview(video_args, depth, matrix, rng, clip_rgb, (width, height),
                                          source_rgb=rgb_source)
    plan.size = None if resizes else (width, height)
    plan.script = "\n".join(lines)
    # The picture from VapourSynth starts at 0. Where the source's video starts after its audio, it is
    # moved by the same amount, so the copied audio stays in sync.
    # A trim opens the source at the first kept frame, so audio and video start together there.
    offset = ["-itsoffset", f"{info.video_start:.6f}"] if info.video_start > 0.0005 and not seek else []
    # The pipe carries no pixel shape, so a source with non-square pixels (DVD, some TV) is given its
    # display shape again.
    aspect = []
    # Only while the size is the source's (times a model's scale): after Resize or Crop, pixels are square.
    size_filter = any(not l.get("keeps_size", True) for l in layers if l.get("type") == "filter")
    if info.sar != 1 and "-aspect" not in video_args and not size_filter:
        dar = info.sar * info.width / info.height
        aspect = ["-aspect", f"{dar.numerator}:{dar.denominator}"]
    elif info.sar != 1 and size_filter:
        problems.append(Problem("warn", f"{source.name} has non-square pixels (like a DVD). After a Crop or Resize "
                                        "layer the output has square pixels, so the picture looks squeezed unless "
                                        "Resize gives it its display shape."))
    # Y4M carries no primaries or transfer. FFmpeg 9 can discard output-only tags on untagged frames.
    pipe_tags = _color_tags(info, [], matrix) if info.pix_fmt in XYZ12 else []
    plan.ffmpeg = [*head, "-progress", "pipe:1", *offset, *pipe_tags, "-f", "yuv4mpegpipe", "-i", "-", *_source_inputs(source, seek),
                   "-map", "0:v:0",
                   *_carry_streams(1, 2, info, drop, container, arrangement, problems), *video_args, *aspect,
                   *_color_tags(info, video_args, matrix), *rest]
    return plan
