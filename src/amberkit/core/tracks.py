"""A file's track arrangement: which of its audio and subtitle tracks go into the output, in what order,
under what name and language, and which are marked default or forced; and whether its fonts, chapters and cover art
are kept.

An arrangement is a list of choices, one per track, in output order (audio first, then subtitles, then
fonts, chapters and cover art)::

    {"id": "a2", "keep": True, "name": "English 5.1", "lang": "eng", "default": True, "forced": False}

An audio track can also be converted: ``"convert": {"format": "opus", "quality": "high"}`` (see
core/audio.py). Without it the track is copied as it is.

``id`` is the track in the source (``a2`` is its second audio track, see ``pipeline.track_id``; ``f`` is
non-image attachments, ``c`` the chapters, ``p`` the cover pictures). Files whose tracks match share a layout in Tracks, and an
edit there gives every file of that layout in the group the same arrangement. Each file keeps its own in
the project file, so moving a file between groups never changes another group's files.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from . import audio
from .probe import MediaInfo, Track, language_code, language_name

KINDS = ("Audio", "Subtitles")
#: Two-letter codes (ISO 639-1) for the languages in data/languages.toml, as typed in Settings.
TWO_LETTER = {"ar": "ara", "bn": "ben", "bg": "bul", "ca": "cat", "zh": "chi", "cs": "cze", "da": "dan",
              "nl": "dut", "en": "eng", "et": "est", "fi": "fin", "fr": "fre", "de": "ger", "el": "gre",
              "he": "heb", "hi": "hin", "hr": "hrv", "hu": "hun", "is": "ice", "id": "ind", "it": "ita",
              "ja": "jpn", "ko": "kor", "lv": "lav", "lt": "lit", "ms": "may", "nb": "nob", "no": "nor",
              "fa": "per", "pl": "pol", "pt": "por", "ro": "rum", "ru": "rus", "sk": "slo", "sl": "slv",
              "es": "spa", "sr": "srp", "sv": "swe", "ta": "tam", "te": "tel", "th": "tha", "tr": "tur",
              "uk": "ukr", "ur": "urd", "vi": "vie"}
_CODE = re.compile(r"^[a-z]{3}$")


def track_id(kind: str, n: int) -> str:
    """``a1`` for Audio 1, ``s2`` for Subtitles 2."""
    return f"{kind[0].lower()}{n}"


def source_arrangement(info: MediaInfo) -> list[dict[str, Any]]:
    """The file as it is: every track kept, in its own order, with its own names, languages and flags."""
    out: list[dict[str, Any]] = []
    for kind in KINDS:
        for t in info.tracks:
            if t.kind == kind:
                out.append({"id": track_id(t.kind, t.n), "keep": True, "name": t.title, "lang": t.code,
                            "default": t.default, "forced": t.forced})
    if info.attachments:
        out.append({"id": "f", "keep": True})
    if info.chapters:
        out.append({"id": "c", "keep": True})
    if info.covers:
        out.append({"id": "p", "keep": True})
    return out


# ---------------------------------------------------------------- where a file starts: the rules


@dataclass
class Rules:
    """Settings > Tracks: how a file's tracks start out. The defaults change nothing but the flags
    (rule 12): every track kept in its own order and names, the first audio and subtitle track default."""

    #: Language codes in order of preference; empty keeps every language. Tracks of an unknown language
    #: are always kept (the file does not say, so Amberkit cannot tell).
    audio_languages: list[str] = field(default_factory=list)
    subtitle_languages: list[str] = field(default_factory=list)
    #: "all", or of several copies of one language the best one: "best-layout" keeps one per channel layout
    #: (a stereo and a 5.1 track), "best-language" just one.
    audio_choice: str = "all"
    drop_commentary: bool = False
    #: Subtitles that look like signs and songs only are marked Forced.
    signs_forced: bool = False
    #: "first": the first kept subtitle track (full dialogue before signs) is default; "none": none is.
    default_subtitle: str = "first"
    #: "keep" the source's names, or name tracks "language", "language-channels" or "language-format".
    naming: str = "keep"
    #: The format audio starts converted to ("copy", or one in data/audio.toml), and its bitrate preset
    #: (Settings > Defaults).
    audio_convert: str = "copy"
    audio_quality: str = "high"


def _codes(text: Any) -> list[str]:
    """Language codes from a setting: three-letter codes, or the two-letter ones many people know (ja, en)."""
    out = []
    # Anything that is not a letter separates codes, so "(jpn, eng)", "jpn/eng" or "jpn; eng" all work.
    for part in re.split(r"[^A-Za-z]+", str(text or "")):
        part = part.strip().lower()
        part = TWO_LETTER.get(part, part)
        code = language_code(part) if _CODE.match(part) else ""
        if code and code not in out:
            out.append(code)
    return out


def rules_from(settings: dict[str, Any]) -> Rules:
    """The rules from settings values ("tracks.audio_languages" and so on); anything unknown is left at its
    default."""
    def pick(key: str, allowed: tuple[str, ...], default: str, category: str = "tracks") -> str:
        value = str(settings.get(f"{category}.{key}") or default)
        return value if value in allowed else default

    return Rules(
        audio_languages=_codes(settings.get("tracks.audio_languages")),
        subtitle_languages=_codes(settings.get("tracks.subtitle_languages")),
        audio_choice=pick("audio_per_language", ("all", "best-layout", "best-language"), "all"),
        drop_commentary=bool(settings.get("tracks.drop_commentary", False)),
        signs_forced=bool(settings.get("tracks.signs_forced", False)),
        default_subtitle=pick("default_subtitle", ("first", "none"), "first"),
        naming=pick("track_naming", ("keep", "language", "language-channels", "language-format"), "keep"),
        # Settings > Defaults: the format and bitrate audio starts with.
        audio_convert=pick("audio_convert", ("copy", *(f["id"] for f in audio.formats())), "copy", "defaults"),
        audio_quality=pick("audio_bitrate", tuple(p["id"] for p in audio.presets()), "high", "defaults"),
    )


#: Audio formats from best to worst, for choosing between copies of one track: lossless first.
_AUDIO_QUALITY = ["truehd", "flac", "pcm", "alac", "dts", "eac3", "ac3", "opus", "aac", "vorbis", "mp3", "mp2"]
#: Track names that say a subtitle track is signs and songs (or forced) only.
_SIGNS_NAME = re.compile(r"\b(signs?|songs?|forced)\b", re.IGNORECASE)
#: A subtitle track with this share of the largest same-language track's events, or fewer, is taken to be
#: signs and songs only.
SIGNS_RATIO = 0.25


def _quality(t: Track) -> int:
    codec = "pcm" if t.codec.startswith("pcm") else t.codec
    return _AUDIO_QUALITY.index(codec) if codec in _AUDIO_QUALITY else len(_AUDIO_QUALITY)


def is_commentary(t: Track) -> bool:
    return t.comment or "commentary" in t.title.casefold()


def signs_tracks(info: MediaInfo) -> set[str]:
    """Subtitle tracks that look like signs and songs only: named so, or with far fewer lines than the
    largest track of their language (as Matroska files count them)."""
    subs = [t for t in info.tracks if t.kind == "Subtitles"]
    found = {track_id(t.kind, t.n) for t in subs if _SIGNS_NAME.search(t.title)}
    by_lang: dict[str, list[Track]] = {}
    for t in subs:
        by_lang.setdefault(language_code(t.code), []).append(t)
    for same in by_lang.values():
        counted = [t for t in same if t.events is not None]
        if len(counted) < 2:
            continue
        most = max(t.events or 0 for t in counted)
        found |= {track_id(t.kind, t.n) for t in counted if most and (t.events or 0) <= most * SIGNS_RATIO}
    return found


def _channels(t: Track) -> str:
    return {1: "1.0", 2: "2.0", 6: "5.1", 8: "7.1"}.get(t.channels, f"{t.channels}ch" if t.channels else "")


def track_name(t: Track, style: str, signs: bool = False) -> str:
    """A track's name in a naming style: "Japanese", "Japanese 2.0", "Japanese · FLAC 2.0"; subtitles that
    are signs and songs get "(Signs & Songs)"."""
    if style == "keep":
        return t.title
    lang = language_name(t.code) if language_code(t.code) != "und" else "Unknown"
    if t.kind == "Audio":
        if style == "language-channels":
            return f"{lang} {_channels(t)}".strip()
        if style == "language-format":
            return f"{lang} · {t.fmt}".strip(" ·")
        return lang
    extra = " (Signs & Songs)" if signs else ""
    if style == "language-format":
        return f"{lang}{extra} · {t.fmt}".strip(" ·")
    return f"{lang}{extra}"


def default_arrangement(info: MediaInfo, rules: Rules | None = None) -> list[dict[str, Any]]:
    """Where a file starts in Tracks, and what Reset goes back to, from the rules in Settings >
    Tracks. With the default rules: every track kept in its own order with its own names and
    languages, the first audio and the first subtitle track default, and nothing forced (sources often mark
    several tracks default, or none).

    With preferred languages, tracks of other languages are left out and the rest ordered by preference;
    full subtitles come before signs and songs of their language; tracks left out go to the end."""
    rules = rules or Rules()
    signs = signs_tracks(info)
    by_id = {track_id(t.kind, t.n): t for t in info.tracks}
    out = source_arrangement(info)
    best: dict[Any, Track] = {}
    if rules.audio_choice != "all":
        for t in info.tracks:
            if t.kind != "Audio" or (rules.drop_commentary and is_commentary(t)) or language_code(t.code) == "und":
                continue  # unknown-language tracks are all kept: they may be different languages
            key = language_code(t.code) if rules.audio_choice == "best-language" else (language_code(t.code), t.channels)
            rank = (_quality(t), -t.channels) if rules.audio_choice == "best-language" else (_quality(t),)
            old = best.get(key)
            old_rank = None if old is None else ((_quality(old), -old.channels) if rules.audio_choice == "best-language"
                                                 else (_quality(old),))
            if old is None or rank < old_rank:
                best[key] = t

    def wanted(t: Track, prefs: list[str]) -> bool:
        lang = language_code(t.code)
        return not prefs or lang in prefs or lang == "und"

    def order(prefs: list[str], lang: str) -> int:
        return prefs.index(lang) if lang in prefs else len(prefs)

    for choice in out:
        t = by_id.get(choice["id"])
        if t is None:
            continue
        if t.kind == "Audio":
            key = language_code(t.code) if rules.audio_choice == "best-language" else (language_code(t.code), t.channels)
            choice["keep"] = (wanted(t, rules.audio_languages) and not (rules.drop_commentary and is_commentary(t))
                              and (rules.audio_choice == "all" or language_code(t.code) == "und" or best.get(key) is t))
        else:
            choice["keep"] = wanted(t, rules.subtitle_languages)
        choice["name"] = track_name(t, rules.naming, choice["id"] in signs)
        choice["forced"] = t.kind == "Subtitles" and rules.signs_forced and choice["id"] in signs and choice["keep"]
        choice["default"] = False
        if t.kind == "Audio":
            convert = start_convert(t, rules)
            if convert:
                choice["convert"] = convert

    def sort_key(c: dict[str, Any]) -> tuple:
        t = by_id.get(c["id"])
        if t is None:
            return (_kind_rank(c["id"]), 0, 0, 0, 0)
        prefs = rules.audio_languages if t.kind == "Audio" else rules.subtitle_languages
        # Full subtitles before signs and songs only once languages are being ordered: with no preferences
        # the source's order stands.
        signs_last = t.kind == "Subtitles" and bool(rules.subtitle_languages) and c["id"] in signs
        if not c["keep"]:
            return (_kind_rank(c["id"]), True, 0, False, t.n)  # left out: at the end, in the source's order
        return (_kind_rank(c["id"]), not c["keep"], order(prefs, language_code(t.code)), signs_last, t.n)

    out.sort(key=sort_key)
    audio = [c for c in out if c["id"].startswith("a") and c["keep"]]
    if audio:
        audio[0]["default"] = True
    subs = [c for c in out if c["id"].startswith("s") and c["keep"]]
    if subs and rules.default_subtitle == "first":
        full = [c for c in subs if c["id"] not in signs]
        (full or subs)[0]["default"] = True
    return out


#: Audio formats that are lossless, by FFmpeg's codec name (and PCM of any kind).
LOSSLESS = {"truehd", "mlp", "flac", "alac", "wavpack", "tta"}


def is_lossless(t: Track) -> bool:
    return t.codec in LOSSLESS or t.codec.startswith("pcm") or (t.codec == "dts" and "MA" in t.profile)


def start_convert(t: Track, rules: Rules) -> dict[str, Any] | None:
    """The conversion an audio track starts with, from Settings > Tracks > Audio conversion: none for Copy, for a
    track already in that format, and for lossy audio when the format is lossless (it would only grow)."""
    if rules.audio_convert == "copy":
        return None
    try:
        fmt = audio.audio_format(rules.audio_convert)
    except audio.EncodeError:
        return None
    if t.codec == fmt["id"] or (fmt.get("lossless") and not is_lossless(t)):
        return None
    return {"format": fmt["id"], "quality": rules.audio_quality}


def _kind_rank(track: str) -> int:
    return {"a": 0, "s": 1, "f": 2, "c": 3, "p": 4}.get(track[:1], 5)


def arrangement_of(info: MediaInfo, saved: Any = None, drop: Any = (), rules: Rules | None = None) -> list[dict[str, Any]]:
    """A complete arrangement for ``info`` from a saved or given one, which may be partial or come from a
    file (anything malformed is ignored): tracks it names come in its order with its choices, tracks it
    leaves out start as ``default_arrangement`` has them, and tracks the file does not have are dropped from it. ``drop`` (track ids,
    the older way of saving unchecked tracks) unchecks those tracks."""
    start = default_arrangement(info, rules)
    base = {c["id"]: c for c in start}
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in saved if isinstance(saved, list) else []:
        if not isinstance(item, dict) or item.get("id") not in base or item["id"] in seen:
            continue
        track = item["id"]
        seen.add(track)
        choice = dict(base[track])
        if isinstance(item.get("keep"), bool):
            choice["keep"] = item["keep"]
        if "name" in choice:  # audio and subtitles: fonts, chapters and cover art are only kept or not
            if isinstance(item.get("name"), str):
                # As typed, spaces and all (a source's own "Japanese  Stereo " stays as it is); only line
                # breaks, which a track name cannot hold, become spaces.
                choice["name"] = re.sub(r"[\r\n\t]+", " ", item["name"])[:200]
            if isinstance(item.get("lang"), str) and _CODE.match(item["lang"].strip().lower()):
                choice["lang"] = item["lang"].strip().lower()
            for flag in ("default", "forced"):
                if isinstance(item.get(flag), bool):
                    choice[flag] = item[flag]
            # A track it names without a conversion is copied, whatever the rules start it with.
            choice.pop("convert", None)
            convert = audio.clean(item.get("convert")) if track.startswith("a") else None
            if convert:
                choice["convert"] = convert
        out.append(choice)
    out += [dict(c) for c in start if c["id"] not in seen]
    dropped = {str(d) for d in drop} if isinstance(drop, (list, tuple, set, frozenset)) else set()
    for choice in out:
        if choice["id"] in dropped:
            choice["keep"] = False
    # Audio stays before subtitles, and fonts, chapters and cover art at the end, whatever order was given.
    out.sort(key=lambda c: _kind_rank(c["id"]))
    return out


def dropped(arrangement: list[dict[str, Any]]) -> frozenset[str]:
    """The tracks left out."""
    return frozenset(c["id"] for c in arrangement if not c.get("keep", True))


def is_changed(info: MediaInfo, arrangement: list[dict[str, Any]], rules: Rules | None = None) -> bool:
    """Whether the arrangement leaves out, moves, renames, relabels or converts a track compared with where the file
    starts (``default_arrangement``). Default and Forced are not compared: files of one layout start from its
    first file's flags, which can differ a little from a file's own (signs told apart by line counts)."""
    def plain(arr: list[dict[str, Any]]) -> list[tuple]:
        return [(c["id"], c.get("keep", True), c.get("name"), c.get("lang"), c.get("convert")) for c in arr]
    return plain(arrangement) != plain(default_arrangement(info, rules))


def same_language(a: str, b: str) -> bool:
    return language_code(a) == language_code(b)
