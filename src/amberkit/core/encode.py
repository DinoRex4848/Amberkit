"""The Encode part of a recipe: video encoder settings and FFmpeg video arguments.

Two modes:

* **Simple**: pick an encoder from ``data/encoders.toml`` and set quality or
  bitrate, speed, bit depth and tune. :func:`simple_args` writes the FFmpeg
  video arguments for those choices.
* **Advanced**: the user types FFmpeg video arguments directly.
  :func:`check_video_args` allows only video encoding options (an allowlist),
  and refuses anything that touches other streams, the inputs, the output or
  other files, because audio, subtitles and the rest belong to the Tracks
  part (core/audio.py converts audio) and the files belong to Output.
"""
from __future__ import annotations

import shlex
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from . import paths


class EncodeError(ValueError):
    pass


@lru_cache(maxsize=1)
def encoders() -> tuple[dict, ...]:
    data = tomllib.loads((paths.builtin_data() / "encoders.toml").read_text(encoding="utf-8"))
    out = []
    for enc in data["encoder"]:
        enc = dict(enc)
        enc["pix_fmt"] = {int(k): v for k, v in enc["pix_fmt"].items()}
        enc.setdefault("extra", [])
        out.append(enc)
    return tuple(out)


def encoder(encoder_id: str) -> dict:
    for enc in encoders():
        if enc["id"] == encoder_id:
            return enc
    raise EncodeError(f"There is no encoder called {encoder_id!r}.")


def default_simple(encoder_id: str = "av1") -> dict[str, Any]:
    enc = encoder(encoder_id)
    return {
        "encoder": enc["id"],
        "rate": "quality",
        "quality": enc["quality_default"],
        "bitrate": 4000,
        "preset": enc["preset_default"],
        "depth": enc["depth_default"],
        "tune": "",
        "keep_hdr": enc["hdr"],
    }


def simple_from(raw: Any) -> tuple[dict[str, Any], str]:
    """Complete Simple-mode settings from a file, and a problem if they had to be replaced. An encoder this
    Amberkit does not have (a newer version's, or a typo) falls back to the default one instead of failing."""
    raw = raw if isinstance(raw, dict) else {}
    try:
        return {**default_simple(str(raw.get("encoder") or "av1")), **raw}, ""
    except EncodeError:
        return default_simple(), (f"The encoder {raw.get('encoder')!r} is not one this Amberkit has, so the "
                                  f"default encoder is used instead.")


def simple_args(settings: dict[str, Any]) -> list[str]:
    """FFmpeg video arguments for Simple-mode settings. Raises EncodeError if invalid."""
    enc = encoder(str(settings.get("encoder", "")))
    args = ["-c:v", enc["ffmpeg"]]

    rate = settings.get("rate", "quality")
    if rate == "bitrate" and enc["bitrate"]:
        kbps = settings.get("bitrate")
        if isinstance(kbps, bool) or not isinstance(kbps, (int, float)) or not 100 <= kbps <= 200_000:
            raise EncodeError("The bitrate must be between 100 and 200000 kb/s.")
        args += ["-b:v", f"{int(kbps)}k"]
    elif rate == "quality" and enc["quality_flag"]:
        q = settings.get("quality")
        if isinstance(q, bool) or not isinstance(q, (int, float)) or not enc["quality_min"] <= q <= enc["quality_max"]:
            raise EncodeError(f"Quality for {enc['label']} must be between {enc['quality_min']} and {enc['quality_max']}.")
        args += [enc["quality_flag"], str(int(q))]
    elif rate not in ("quality", "bitrate"):
        raise EncodeError("Rate control must be constant quality or average bitrate.")

    if enc["presets"]:
        preset = str(settings.get("preset", enc["preset_default"]))
        if preset not in enc["presets"]:
            raise EncodeError(f"{preset!r} is not a speed preset of {enc['label']}.")
        args += [enc["preset_flag"], preset]

    tune = settings.get("tune") or ""
    if tune:
        if tune not in enc["tunes"]:
            raise EncodeError(f"{tune!r} is not a tune of {enc['label']}.")
        args += ["-tune", tune]

    depth = settings.get("depth", enc["depth_default"])
    if depth not in enc["depths"]:
        raise EncodeError(f"{enc['label']} cannot encode {depth}-bit video.")
    args += list(enc["extra"])
    args += ["-pix_fmt", enc["pix_fmt"][depth]]
    return args


def summary(settings: dict[str, Any]) -> tuple[str, str]:
    """Short title and one-line summary for the recipe card."""
    enc = encoder(str(settings.get("encoder", "")))
    title = f"{enc['label'].split(' (')[0]} · {settings.get('depth', enc['depth_default'])}-bit"
    if settings.get("rate") == "bitrate" and enc["bitrate"]:
        detail = f"{int(settings.get('bitrate', 0))} kb/s"
    elif enc["quality_flag"]:
        detail = f"Quality {settings.get('quality')}"
    else:
        detail = "Lossless"
    # Keep HDR is not wired yet (milestone 2), so the card does not claim it.
    return title, detail


# ---------------------------------------------------------------- Advanced mode

@dataclass(frozen=True)
class Problem:
    token: str
    message: str
    level: str = "error"  # "error" blocks the job; "warn" is advice

    def to_dict(self) -> dict:
        return {"token": self.token, "message": self.message, "level": self.level}


_OTHER_STREAMS = "Audio, subtitles and other tracks are set in Tracks, not here."

# Options that act on something other than the video stream being encoded.
# Matched on the option name before any ':stream' suffix, plus whole spellings.
_FORBIDDEN_EXACT: dict[str, str] = {
    "-i": "Inputs are chosen by Amberkit. Remove -i and its file.",
    "-y": "Amberkit decides when to replace files. Remove -y.",
    "-n": "Amberkit decides when to replace files. Remove -n.",
    "-map": "Which streams go in the output is set in Tracks.",
    "-map_metadata": "Titles are set in Metadata, track names in Tracks.",
    "-map_chapters": "Chapters are set in Tracks.",
    "-metadata": "Titles are set in Metadata, track names in Tracks.",
    "-an": _OTHER_STREAMS,
    "-sn": _OTHER_STREAMS,
    "-dn": _OTHER_STREAMS,
    "-vn": "This would remove the video, which is what this part encodes.",
    "-acodec": _OTHER_STREAMS,
    "-scodec": _OTHER_STREAMS,
    "-af": _OTHER_STREAMS,
    "-ar": _OTHER_STREAMS,
    "-ac": _OTHER_STREAMS,
    "-aq": _OTHER_STREAMS,
    "-ab": _OTHER_STREAMS,
    "-filter_complex": "Filter graphs that mix streams are not allowed. Use -vf for video filters, or a VS filter layer.",
    "-lavfi": "Filter graphs that mix streams are not allowed. Use -vf for video filters, or a VS filter layer.",
    "-f": "The container is set in Output.",
    "-ss": "Trimming is set in the preview's trim points.",
    "-to": "Trimming is set in the preview's trim points.",
    "-t": "Trimming is set in the preview's trim points.",
    "-attach": "Attachments such as fonts are set in Tracks.",
    "-dump_attachment": "Attachments such as fonts are set in Tracks.",
    "-vstats_file": "Amberkit chooses every file a job writes. Remove this option.",
    "-vstats": "Amberkit chooses every file a job writes. Remove this option.",
    "-passlogfile": "Amberkit chooses every file a job writes. Remove this option.",
    "-progress": "Amberkit reads FFmpeg's progress itself. Remove this option.",
    "-report": "Amberkit keeps the job log itself. Remove this option.",
}

# Options with a stream specifier (-c:a, -b:s, -codec:d ...). Video (:v / :V) is fine.
_STREAM_OPTIONS = {"-c", "-codec", "-b", "-q", "-qscale", "-filter", "-disposition", "-tag", "-bsf", "-frames"}

#: Options allowed in Advanced mode besides each encoder's own flags from encoders.toml. Anything else
#: is refused, so an unknown option cannot write a file, cut the video short or touch another stream.
ALLOWED_OPTIONS = {
    # codec, picture format and filters
    "-c", "-codec", "-vcodec", "-pix_fmt", "-vf", "-filter", "-aspect", "-r", "-fps_mode", "-tag",
    # rate control
    "-crf", "-cq", "-qp", "-q", "-qscale", "-qmin", "-qmax", "-b", "-maxrate", "-minrate", "-bufsize", "-rc",
    "-multipass", "-tune", "-preset", "-profile", "-level", "-tier",
    # structure
    "-g", "-keyint_min", "-bf", "-refs", "-sc_threshold", "-rc-lookahead", "-b_ref_mode", "-forced-idr",
    "-spatial-aq", "-temporal-aq", "-aq-strength", "-aq-mode", "-no-scenecut", "-strict_gop",
    # encoder parameter strings (their contents are checked below)
    "-x264-params", "-x264opts", "-x265-params", "-svtav1-params", "-aom-params",
    # speed and threads
    "-threads", "-row-mt", "-tiles", "-tile-columns", "-tile-rows", "-cpu-used", "-deadline", "-usage", "-gpu",
    # FFV1 and other lossless encoders
    "-slicecrc", "-slices", "-context", "-coder",
    # colour tags for the video stream
    "-color_primaries", "-color_trc", "-colorspace", "-color_range", "-chroma_sample_location",
}

#: Settings inside -x265-params and friends that read or write files.
_PARAM_FILE_KEYS = {"stats", "pass", "passlog", "passlogfile", "csv", "analysis-save", "analysis-load",
                    "analysis-reuse-file", "qpfile", "recon", "lambda-file", "scaling-list", "dhdr10-info",
                    "hdr10plus-json", "fgs-table", "zones-file", "input", "output", "dump"}
#: Words in a -vf value that mean a filter reading or writing a file.
_FILTER_FILE_WORDS = ("file", "movie", "result", "/", "\\")


@lru_cache(maxsize=1)
def _allowed() -> frozenset[str]:
    names = set(ALLOWED_OPTIONS)
    for enc in encoders():
        names |= {flag for flag in (enc.get("quality_flag"), enc.get("preset_flag")) if flag}
        names |= {t for t in enc["extra"] if t.startswith("-")}
    return frozenset(names)


def _option_problem(token: str) -> Problem | None:
    name, _, spec = token.partition(":")
    # -metadata:s:a:0 and -map_metadata:g are the same options as their bare names.
    if name in _FORBIDDEN_EXACT:
        return Problem(token, _FORBIDDEN_EXACT[name])
    if name in _STREAM_OPTIONS:
        if not spec:
            if name in ("-c", "-codec"):
                return Problem(token, "A bare -c applies to every stream. Write -c:v for the video codec.")
            if name in ("-b", "-q", "-qscale", "-filter"):
                return Problem(token, f"A bare {name} can apply to every stream. Write {name}:v.")
            if name == "-frames":
                return Problem(token, "Trimming is set in the preview's trim points.")
            return None
        stream = spec.split(":")[0]
        if stream and stream[0] not in "vV" and not stream[0].isdigit():
            return Problem(token, _OTHER_STREAMS)
        if stream and stream[0].isdigit():
            return Problem(token, "Numbered streams are not allowed here. Write :v for the video stream.")
    if name not in _allowed():
        return Problem(token, "Amberkit does not allow this option in Advanced mode. Encoder settings, -vf video "
                              "filters, -pix_fmt and rate control are allowed; see docs/guides/interface.md.")
    return None


def _value_problem(option: str, value: str) -> Problem | None:
    """Values that would make an allowed option read or write files, or skip the encode."""
    name = option.split(":")[0]
    if name in ("-c", "-codec", "-vcodec") and value == "copy":
        return Problem(value, "Copying the video is not an encode. Switch Encode off to keep the video as it is.")
    if name.endswith("-params") or name == "-x264opts":
        for item in value.replace(",", ":").split(":"):
            key, _, setting = item.partition("=")
            if key.strip().lower() in _PARAM_FILE_KEYS or "/" in setting or "\\" in setting:
                return Problem(item, "Encoder settings that read or write files are not allowed. Amberkit "
                                     "chooses every file a job uses.")
    if name in ("-vf", "-filter") and any(word in value.lower() for word in _FILTER_FILE_WORDS):
        return Problem(value, "Filters that read or write files are not allowed here. Use a VS filter layer.")
    return None


_MEDIA_EXTENSIONS = {
    "mkv", "mka", "mks", "mp4", "m4v", "m4a", "mov", "avi", "webm", "ts", "m2ts", "mts", "nut", "y4m", "vpy", "avs",
    "hevc", "h264", "ivf", "srt", "ass", "ssa", "sup", "flac", "aac", "opus", "mp3", "wav", "ac3", "eac3", "dts",
}


def split_args(text: str) -> list[str]:
    try:
        return shlex.split(text, posix=True)
    except ValueError as exc:
        raise EncodeError(f"The arguments could not be read: {exc}. Check the quotes.") from exc


def check_video_args(text: str) -> list[Problem]:
    """Problems with Advanced-mode FFmpeg arguments. An empty list means usable."""
    try:
        tokens = split_args(text)
    except EncodeError as exc:
        return [Problem("", str(exc))]
    if not tokens:
        return [Problem("", "Type the FFmpeg video arguments, for example: -c:v libx265 -crf 20 -preset slow")]

    # An allowlist of option names (ALLOWED_OPTIONS plus each encoder's flags), with the
    # values of parameter strings and filters checked for files.
    def is_option(t: str) -> bool:
        return t.startswith("-") and len(t) > 1 and not t[1].isdigit()

    problems: list[Problem] = []
    for i, token in enumerate(tokens):
        if is_option(token):
            p = _option_problem(token)
            if p:
                problems.append(p)
            continue
        after_value = i == 0 or not is_option(tokens[i - 1])
        if not after_value:
            p = _value_problem(tokens[i - 1], token)
            if p:
                problems.append(p)
                continue
        if after_value:
            # Every value follows its option, so a second bare word in a row is
            # what FFmpeg reads as an output file.
            problems.append(Problem(token, "FFmpeg would read this as an output file. Outputs are chosen by Amberkit; "
                                           "check for a missing option name or a stray word."))
        elif "=" not in token and "." in token and token.lower().rsplit(".", 1)[-1] in _MEDIA_EXTENSIONS:
            # "=" means a filter or encoder setting (subtitles=ep1.mkv), not a file of its own.
            problems.append(Problem(token, "This looks like a file name. Inputs and outputs are chosen by Amberkit."))

    if not any(t in ("-c:v", "-codec:v", "-vcodec", "-c:V", "-codec:V") for t in tokens):
        problems.append(Problem("-c:v", "No video codec given. Add -c:v and an encoder, such as -c:v libx265.", "warn"))
    return problems
