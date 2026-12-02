"""Converting audio tracks: the formats in ``data/audio.toml``, and the FFmpeg arguments for one track.

An audio track is copied as it is unless its choice in the track arrangement (see core/tracks.py) has a
``convert``::

    {"format": "opus", "quality": "high"}
    {"format": "opus", "quality": "high", "advanced": True, "args": "-c:a libopus -b:a 256k -vbr on"}

Simple mode picks a format and a bitrate preset; the bitrate follows the track's channels. Advanced mode
takes FFmpeg audio arguments for that one track, written without a track number: Amberkit adds it, since
the track list already says which track is which. :func:`check_args` allows only audio encoding options.

The bit depth follows the source wherever the format has one: FLAC from a 16-bit track is 16-bit, from a
24-bit one (TrueHD, DTS-HD MA, 24-bit FLAC or PCM) 24-bit.
"""
from __future__ import annotations

import tomllib
from functools import lru_cache
from typing import Any

from . import paths
from .encode import EncodeError, Problem, split_args
from .probe import Track

#: Opus takes these channel layouts. A 5.1 marked "side" (as many Blu-rays are) is given the plain 5.1
#: layout first, which libopus otherwise refuses.
OPUS_LAYOUTS = "aformat=channel_layouts=7.1|5.1|stereo|mono"


@lru_cache(maxsize=1)
def _data() -> dict[str, Any]:
    return tomllib.loads((paths.builtin_data() / "audio.toml").read_text(encoding="utf-8"))


def presets() -> list[dict[str, str]]:
    return [dict(p) for p in _data()["presets"]]


def formats() -> list[dict[str, Any]]:
    out = []
    for f in _data()["format"]:
        f = dict(f)
        f["bitrates"] = {int(k): dict(v) for k, v in f.get("bitrates", {}).items()}
        out.append(f)
    return out


def audio_format(format_id: str) -> dict[str, Any]:
    for f in formats():
        if f["id"] == format_id:
            return f
    raise EncodeError(f"There is no audio format called {format_id!r}.")


def window_data() -> dict[str, Any]:
    """What the window needs to offer the choices and show each preset's bitrate."""
    return {"presets": presets(),
            "formats": [{**f, "bitrates": {str(k): v for k, v in f["bitrates"].items()}} for f in formats()]}


def bitrate(fmt: dict[str, Any], quality: str, channels: int) -> int:
    """kbit/s for a preset and a channel count. A count the file does not list scales from the nearest
    count below it (or the smallest), within the encoder's limit for each channel."""
    table = fmt.get("bitrates") or {}
    if not table:
        return 0
    channels = max(1, channels or 2)
    if channels in table:
        return int(table[channels][quality])
    below = [n for n in table if n <= channels]
    base = max(below) if below else min(table)
    rate = round(table[base][quality] * channels / base / 16) * 16
    return int(min(rate, fmt.get("max_per_channel", rate) * channels))


def clean(raw: Any) -> dict[str, Any] | None:
    """A ``convert`` from a file, checked: None (copy the track) when it is missing or names no format this
    Amberkit has."""
    if not isinstance(raw, dict):
        return None
    format_id = str(raw.get("format") or "")
    try:
        audio_format(format_id)
    except EncodeError:
        return None
    ids = [p["id"] for p in presets()]
    out: dict[str, Any] = {"format": format_id,
                           "quality": raw["quality"] if raw.get("quality") in ids else ids[min(1, len(ids) - 1)]}
    if isinstance(raw.get("args"), str):
        out["args"] = raw["args"][:2000]
    if raw.get("advanced") is True:
        out["advanced"] = True
    return out


# ---------------------------------------------------------------- Advanced mode

#: Options allowed in an audio track's Advanced arguments, by their name before any ``:a``.
ALLOWED = {
    # codec, bitrate, sound format and filters
    "-c", "-codec", "-acodec", "-b", "-ab", "-q", "-qscale", "-aq", "-ar", "-ac", "-ch_layout", "-sample_fmt",
    "-af", "-filter", "-bits_per_raw_sample", "-cutoff", "-frame_size", "-profile",
    # Opus
    "-vbr", "-application", "-frame_duration", "-packet_loss", "-fec", "-mapping_family", "-apply_phase_inv",
    # AAC
    "-aac_coder", "-aac_ms", "-aac_is", "-aac_pns", "-aac_tns", "-aac_ltp", "-aac_pred",
    # FLAC
    "-compression_level", "-lpc_type", "-lpc_passes", "-lpc_coeff_precision", "-min_prediction_order",
    "-max_prediction_order", "-prediction_order_method", "-ch_mode", "-exact_rice_parameters",
    "-multi_dim_quant",
}
#: Spellings that are another option's, written for one stream.
_SAME_AS = {"-af": "-filter", "-acodec": "-c", "-codec": "-c", "-ab": "-b", "-aq": "-q", "-qscale": "-q"}
_CODEC = {"-c", "-codec", "-acodec"}
#: Words in a filter that mean it reads or writes a file.
_FILE_WORDS = ("file", "movie", "amovie", "/", "\\")


def _is_option(token: str) -> bool:
    return token.startswith("-") and len(token) > 1 and not token[1].isdigit()


def check_args(text: str) -> list[Problem]:
    """Problems with an audio track's Advanced arguments. An empty list means usable."""
    try:
        tokens = split_args(text)
    except EncodeError as exc:
        return [Problem("", str(exc))]
    if not tokens:
        return [Problem("", "Type the FFmpeg audio arguments, for example: -c:a libopus -b:a 256k")]
    problems: list[Problem] = []
    for i, token in enumerate(tokens):
        if _is_option(token):
            name, _, spec = token.partition(":")
            if spec and spec.split(":")[0] != "a":
                problems.append(Problem(token, "Write the option for audio (:a) or without a stream: each track "
                                               "has its own arguments, so no track number is needed."))
            elif spec.count(":"):
                problems.append(Problem(token, "Leave out the track number: Amberkit adds it for this track."))
            elif name not in ALLOWED:
                problems.append(Problem(token, "Amberkit does not allow this option for an audio track. The codec, "
                                               "bitrate, sound format, -af audio filters and the encoder's own "
                                               "settings are allowed; see docs/guides/tracks.md."))
            if i == len(tokens) - 1 or _is_option(tokens[i + 1]):
                problems.append(Problem(token, "This option needs a value after it."))
            continue
        if i == 0 or not _is_option(tokens[i - 1]):
            problems.append(Problem(token, "FFmpeg would read this as an output file. Check for a missing option "
                                           "name or a stray word."))
            continue
        name = tokens[i - 1].split(":")[0]
        if name in _CODEC and token == "copy":
            problems.append(Problem(token, "Copying is not a conversion. Choose Copy in the track's format list "
                                           "to keep it as it is."))
        if name in ("-af", "-filter") and any(w in token.lower() for w in _FILE_WORDS):
            problems.append(Problem(token, "Filters that read or write files are not allowed here."))
    if not any(t.split(":")[0] in _CODEC for t in tokens if _is_option(t)):
        problems.append(Problem("", "No audio codec given. Add -c:a and an encoder, such as -c:a libopus."))
    return problems


def _for_stream(tokens: list[str], k: int) -> list[str]:
    """Advanced arguments for output audio stream ``k``: every option written for that stream alone."""
    out = []
    for token in tokens:
        if _is_option(token):
            name = token.split(":")[0]
            out.append(f"{_SAME_AS.get(name, name)}:a:{k}")
        else:
            out.append(token)
    return out


def _depth_args(track: Track, k: int) -> list[str]:
    """FLAC in the source's bit depth: 16-bit stays 16-bit; anything deeper, or a lossy source (which has no
    bit depth of its own), is kept in 24 bits, the most FLAC holds here."""
    if 0 < track.bits <= 16:
        return [f"-sample_fmt:a:{k}", "s16"]
    return [f"-sample_fmt:a:{k}", "s32", f"-bits_per_raw_sample:a:{k}", "24"]


def stream_args(convert: dict[str, Any] | None, track: Track, k: int) -> tuple[list[str], list[str]]:
    """FFmpeg arguments for one audio track, output audio stream ``k``, and problems (in plain words) that
    stop the job. No ``convert`` copies the track."""
    if not convert:
        return [f"-c:a:{k}", "copy"], []
    try:
        fmt = audio_format(str(convert.get("format", "")))
    except EncodeError as exc:
        return [], [str(exc)]
    if convert.get("advanced"):
        found = [p for p in check_args(str(convert.get("args", ""))) if p.level == "error"]
        if found:
            return [], [f"{p.token + ' ' if p.token else ''}{p.message}" for p in found]
        tokens = split_args(str(convert.get("args", "")))
        args = _for_stream(tokens, k)
        names = {t.split(":")[0] for t in tokens if _is_option(t)}
        codec = next((tokens[i + 1] for i, t in enumerate(tokens[:-1]) if t.split(":")[0] in _CODEC), "")
        # What Simple mode adds, unless the arguments say otherwise.
        if codec == "flac" and not names & {"-sample_fmt", "-bits_per_raw_sample"}:
            args += _depth_args(track, k)
        if codec == "libopus" and track.channels > 2 and not names & {"-af", "-filter"}:
            args += [f"-filter:a:{k}", OPUS_LAYOUTS]
        return args, []
    args = [f"-c:a:{k}", fmt["ffmpeg"]]
    if fmt.get("lossless"):
        if fmt["id"] == "flac":
            args += _depth_args(track, k)
        return args, []
    args += [f"-b:a:{k}", f"{bitrate(fmt, str(convert.get('quality', 'high')), track.channels)}k"]
    if fmt["ffmpeg"] == "libopus" and track.channels > 2:
        args += [f"-filter:a:{k}", OPUS_LAYOUTS]
    return args, []


def simple_text(convert: dict[str, Any], channels: int) -> str:
    """Simple mode's choice as Advanced arguments, where Advanced starts from."""
    fmt = audio_format(str(convert.get("format", "")))
    if fmt.get("lossless"):
        return f"-c:a {fmt['ffmpeg']}"
    return f"-c:a {fmt['ffmpeg']} -b:a {bitrate(fmt, str(convert.get('quality', 'high')), channels)}k"


def label(convert: dict[str, Any] | None, channels: int) -> str:
    """Short words for a track's conversion: "Opus 320k", "FLAC", "AAC (advanced)"; "" when copied."""
    if not convert:
        return ""
    try:
        fmt = audio_format(str(convert.get("format", "")))
    except EncodeError:
        return ""
    if convert.get("advanced"):
        return "FFmpeg arguments"
    if fmt.get("lossless"):
        return fmt["label"]
    return f"{fmt['label']} {bitrate(fmt, str(convert.get('quality', 'high')), channels)}k"
