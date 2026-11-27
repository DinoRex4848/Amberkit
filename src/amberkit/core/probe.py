"""What is inside a media file, read with ffprobe."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from . import tools

HDR_TRANSFERS = {"smpte2084": "HDR10", "arib-std-b67": "HLG"}

LANGUAGES = {
    "jpn": "Japanese", "eng": "English", "spa": "Spanish", "fre": "French", "fra": "French", "ger": "German",
    "deu": "German", "ita": "Italian", "por": "Portuguese", "rus": "Russian", "chi": "Chinese", "zho": "Chinese",
    "kor": "Korean", "ara": "Arabic", "hin": "Hindi", "pol": "Polish", "dut": "Dutch", "nld": "Dutch",
    "swe": "Swedish", "tur": "Turkish", "und": "Unknown",
}

CODECS = {
    "flac": "FLAC", "aac": "AAC", "ac3": "AC-3", "eac3": "E-AC-3", "dts": "DTS", "truehd": "TrueHD", "opus": "Opus",
    "mp3": "MP3", "vorbis": "Vorbis", "pcm_s16le": "PCM", "pcm_s24le": "PCM", "ass": "ASS", "ssa": "SSA",
    "subrip": "SRT", "hdmv_pgs_subtitle": "PGS", "dvd_subtitle": "VobSub", "webvtt": "WebVTT", "mov_text": "Text",
}


class ProbeError(RuntimeError):
    pass


@dataclass
class Track:
    index: int
    kind: str  # "Audio" | "Subtitles"
    n: int
    lang: str
    fmt: str
    title: str
    default: bool


@dataclass
class MediaInfo:
    path: Path
    width: int
    height: int
    fps: Fraction
    frames: int
    duration: float
    pix_fmt: str
    codec: str
    color_space: str
    color_primaries: str
    color_transfer: str
    color_range: str
    #: "HDR10", "HLG", or "" for standard range.
    hdr: str
    #: Dynamic HDR metadata found: "Dolby Vision", "HDR10+".
    dynamic_hdr: list[str] = field(default_factory=list)
    tracks: list[Track] = field(default_factory=list)
    attachments: int = 0
    chapters: int = 0
    #: The file's own title tag, which players show; "" when it has none.
    title: str = ""

    @property
    def fps_text(self) -> str:
        value = float(self.fps)
        return f"{value:.3f}".rstrip("0").rstrip(".") if value else "?"

    @property
    def duration_text(self) -> str:
        total = int(round(self.duration))
        h, rest = divmod(total, 3600)
        m, s = divmod(rest, 60)
        return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"

    @property
    def info(self) -> str:
        parts = [f"{self.width}×{self.height}", f"{self.fps_text} fps", self.duration_text]
        if self.hdr:
            parts.append(self.hdr)
        return " · ".join(parts)

    def layout_key(self) -> tuple:
        """Files whose audio and subtitle tracks match share a track layout."""
        return tuple((t.kind, t.lang, t.fmt, t.title) for t in self.tracks) + (self.attachments > 0, self.chapters > 0)


def audio_lead(path: Path, ffprobe: Path) -> float:
    """How far, in seconds, audio runs ahead of video at worst, reading the file in order.

    A well-made file keeps audio within a second or so of its video. A file with
    audio written far ahead seeks badly: the audio goes silent after a jump.
    """
    streams = tools.run([ffprobe, "-v", "error", "-show_entries", "stream=index,codec_type", "-of", "csv=p=0", path],
                        timeout=60).stdout.split()
    kind = {}
    for line in streams:
        index, _, codec_type = line.partition(",")
        if index.isdigit():
            kind[index] = codec_type
    result = tools.run([ffprobe, "-v", "error", "-show_entries", "packet=stream_index,dts_time", "-of", "csv=p=0",
                        path], timeout=600)
    video = audio = None
    worst = 0.0
    for line in result.stdout.splitlines():
        index, _, time = line.partition(",")
        k = kind.get(index)
        try:
            t = float(time)
        except ValueError:
            continue
        if k == "video":
            video = t
        elif k == "audio":
            audio = t
        else:
            continue
        if video is not None and audio is not None:
            worst = max(worst, audio - video)
    return worst


def _fraction(text: str | None) -> Fraction:
    try:
        value = Fraction(text or "0")
    except (ValueError, ZeroDivisionError):
        return Fraction(0)
    return value


def probe(path: Path, ffprobe: Path) -> MediaInfo:
    result = tools.run(
        [ffprobe, "-v", "error", "-show_streams", "-show_format", "-show_chapters", "-of", "json", path],
        timeout=60,
    )
    if result.returncode != 0:
        raise ProbeError(f"Could not read {path.name}: {result.stderr.strip() or 'ffprobe failed'}")
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ProbeError(f"Could not read {path.name}: ffprobe gave no usable answer.") from exc
    return parse(path, data)


def parse(path: Path, data: dict) -> MediaInfo:
    streams = data.get("streams", [])
    video = next(
        (s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")),
        None,
    )
    if video is None:
        raise ProbeError(f"{path.name} has no video stream.")
    fmt = data.get("format", {})
    fps = _fraction(video.get("avg_frame_rate")) or _fraction(video.get("r_frame_rate"))
    duration = float(video.get("duration") or fmt.get("duration") or 0)
    frames = int(video.get("nb_frames") or 0)
    if not frames:
        tags = video.get("tags", {})
        frames = int(tags.get("NUMBER_OF_FRAMES") or tags.get("NUMBER_OF_FRAMES-eng") or 0)
    if not frames and fps:
        frames = int(round(duration * float(fps)))

    side = [d.get("side_data_type", "") for d in video.get("side_data_list", [])]
    dynamic = []
    if any("DOVI" in s or "Dolby Vision" in s for s in side):
        dynamic.append("Dolby Vision")
    if any("HDR10+" in s or "HDR Dynamic Metadata SMPTE2094-40" in s for s in side):
        dynamic.append("HDR10+")
    transfer = str(video.get("color_transfer") or "unknown")

    tracks: list[Track] = []
    counts = {"Audio": 0, "Subtitles": 0}
    attachments = 0
    for s in streams:
        kind = {"audio": "Audio", "subtitle": "Subtitles"}.get(s.get("codec_type", ""))
        if s.get("codec_type") == "attachment":
            attachments += 1
        if not kind:
            continue
        counts[kind] += 1
        tags = s.get("tags", {})
        codec = str(s.get("codec_name", ""))
        fmt_text = CODECS.get(codec, codec.upper())
        if kind == "Audio" and s.get("channels"):
            ch = int(s["channels"])
            fmt_text += f" {ch - 1}.1" if ch in (6, 8) else f" {ch}.0"
        lang_code = str(tags.get("language", "und"))
        tracks.append(Track(
            index=int(s.get("index", 0)),
            kind=kind,
            n=counts[kind],
            lang=LANGUAGES.get(lang_code, lang_code),
            fmt=fmt_text,
            title=str(tags.get("title", "")),
            default=bool(s.get("disposition", {}).get("default")),
        ))

    return MediaInfo(
        path=path,
        width=int(video.get("width") or 0),
        height=int(video.get("height") or 0),
        fps=fps,
        frames=frames,
        duration=duration,
        pix_fmt=str(video.get("pix_fmt", "")),
        codec=str(video.get("codec_name", "")),
        color_space=str(video.get("color_space") or "unknown"),
        color_primaries=str(video.get("color_primaries") or "unknown"),
        color_transfer=transfer,
        color_range=str(video.get("color_range") or "tv"),
        hdr=HDR_TRANSFERS.get(transfer, ""),
        dynamic_hdr=dynamic,
        tracks=tracks,
        attachments=attachments,
        chapters=len(data.get("chapters", [])),
        title=str(fmt.get("tags", {}).get("title") or fmt.get("tags", {}).get("TITLE") or ""),
    )
