"""What is inside a media file, read with ffprobe."""
from __future__ import annotations

import functools
import json
import math
import subprocess
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from . import tools

HDR_TRANSFERS = {"smpte2084": "HDR10", "arib-std-b67": "HLG"}

def _languages() -> tuple[dict[str, str], dict[str, str]]:
    """Language names by code, and second codes mapped to the usual one (data/languages.toml)."""
    import tomllib

    from . import paths

    try:
        data = tomllib.loads((paths.builtin_data() / "languages.toml").read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {"und": "Unknown"}, {}
    names = {str(k): str(v) for k, v in (data.get("languages") or {}).items()}
    also = {str(k): str(v) for k, v in (data.get("also") or {}).items()}
    return names, also


_NAMES, _ALSO = _languages()
#: Language names by code, second codes included ("fra" and "fre" are both French).
LANGUAGES = {**_NAMES, **{k: _NAMES.get(v, v) for k, v in _ALSO.items()}}


def language_code(code: str) -> str:
    """The usual code for a language ("fra" -> "fre"), lower case; "und" for none."""
    code = (code or "und").strip().lower()
    return _ALSO.get(code, code)


def language_name(code: str) -> str:
    return LANGUAGES.get((code or "und").strip().lower(), code or "Unknown")


def language_list() -> list[dict[str, str]]:
    """The languages offered in Tracks, by name, Unknown first."""
    items = sorted(((c, n) for c, n in _NAMES.items() if c != "und"), key=lambda x: x[1])
    return [{"code": "und", "name": _NAMES.get("und", "Unknown")}] + [{"code": c, "name": n} for c, n in items]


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
    #: FFmpeg's codec name (``mov_text``, ``ass``), for choosing how the track is carried.
    codec: str = ""
    #: The language code the file carries ("jpn"; "und" when it says none). ``lang`` is its name.
    code: str = "und"
    forced: bool = False
    #: Marked as commentary in the file.
    comment: bool = False
    channels: int = 0
    #: Subtitle events (or audio frames) the file's statistics count, when it has them; else None.
    events: int | None = None
    #: An audio track's bit depth (16, 24), when the file says; 0 for lossy formats, which have none.
    bits: int = 0
    #: FFmpeg's profile name ("DTS-HD MA"), when the format has one.
    profile: str = ""


@dataclass(frozen=True)
class Cover:
    index: int
    mime: str
    filename: str
    # Some image types are already ordinary attachments. Map those directly.
    attachment: bool = False
    digest: str = ""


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
    #: The file's own tags (its title, an Amberkit fingerprint...), names in capitals.
    tags: dict[str, str] = field(default_factory=dict)
    #: The video stream's index in the file (cover pictures can come before it).
    video_index: int = 0
    #: Seconds the video starts after the file's earliest stream (often audio), as players line them up.
    video_start: float = 0.0
    #: The video has B-frames (frames stored out of order), which changes where FFmpeg's -ss lands.
    b_frames: bool = False
    #: Pixel shape: width over height of one pixel. 1 for square pixels.
    sar: Fraction = Fraction(1)
    #: All embedded pictures, including formats we cannot carry.
    covers: int = 0
    artwork: list[Cover] = field(default_factory=list)
    chapter_marks: list[tuple[int, str]] = field(default_factory=list)
    #: "progressive", "tt", "bb" ... or "" when the file does not say.
    field_order: str = ""
    #: HDR10 mastering display: primaries and white point (CIE x, y) and luminance (cd/m²), or None.
    mastering: dict[str, float] | None = None
    #: HDR10 content light level: (MaxCLL, MaxFALL) in cd/m², or None.
    light_level: tuple[int, int] | None = None
    #: Streams no job carries over: more video streams (another angle) and data streams (timecode, GPS).
    extra_video: int = 0
    data_streams: int = 0
    #: Original duration and frame estimate for matching outputs made before packet timing was available.
    header_timing: tuple[float, int] | None = None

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
        return tuple((t.kind, t.lang, t.fmt, t.title) for t in self.tracks) + (self.attachments > 0, self.chapters > 0, self.covers)


def variable_frame_rate(info: MediaInfo, ffprobe: Path) -> bool | None:
    """Check presentation times before a timing-sensitive job. None means timing could not be checked."""
    try:
        st = info.path.stat()
        return _sample_timing(info.path, st.st_mtime_ns, st.st_size, ffprobe, info.video_index,
                              info.duration, info.frames, info.b_frames)
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError, IndexError):
        return None


@functools.lru_cache(maxsize=512)
def _sample_timing(path: Path, _mtime: int, _size: int, ffprobe: Path, stream: int,
                   duration: float, frames: int, b_frames: bool) -> bool | None:
    # Average and nominal rates can match even on variable-rate Matroska files. Sample packets
    # without decoding, in one process, only for files whose picture or trim will use a fixed rate.
    count = 256
    starts = [""]
    if frames > count and duration > 0:
        starts.append(f"{duration * 0.5:.6f}")
        if frames > 4 * count:
            starts.append(f"{duration * 0.9:.6f}")
    intervals = ",".join(f"{start}%+#{count}" for start in starts)
    result = tools.run([ffprobe, "-v", "error", "-select_streams", str(stream), "-read_intervals", intervals,
                        "-show_entries", "packet=pts", "-of", "json", path], timeout=15)
    if result.returncode:
        return None
    packets = json.loads(result.stdout)["packets"]
    gaps = []
    for offset in range(0, len(packets), count):
        # Each seek starts a new sample. B-frames arrive out of presentation order, and a partial
        # group of pictures at a seek or cutoff may lack the frames around its reference frames.
        times = sorted(int(p["pts"]) for p in packets[offset:offset + count])
        if b_frames and len(times) > 32:
            times = times[8:-8]
        gaps.extend(b - a for a, b in zip(times, times[1:]))
    if len(gaps) < 2:
        return False if 0 < frames <= 2 else None
    # Rounding a constant cadence to the container clock can alternate by one tick (41/42 ms).
    return max(gaps) - min(gaps) > 1


def keyframe_before(path: Path, ffprobe: Path, stream: int, seconds: float) -> float:
    """The time of the last keyframe of stream ``stream`` at or before ``seconds``, both counted from the
    file's start as FFmpeg's ``-ss`` counts them: where a copy of the video opened there starts.
    Reads only the minute before it. Kept for the session, since every check of a trim asks again."""
    st = path.stat()
    return _keyframe_before(str(path), st.st_mtime_ns, st.st_size, str(ffprobe), stream, round(seconds, 6))


@functools.lru_cache(maxsize=256)
def _keyframe_before(path: str, _mtime: int, _size: int, ffprobe: str, stream: int, seconds: float) -> float:
    origin = 0.0
    fmt = tools.run([ffprobe, "-v", "error", "-show_entries", "format=start_time", "-of", "csv=p=0", path],
                    timeout=60)
    try:
        origin = float(fmt.stdout.strip() or 0)
    except ValueError:
        pass
    at = origin + seconds
    result = tools.run([ffprobe, "-v", "error", "-select_streams", str(stream), "-read_intervals",
                        f"{max(0.0, at - 60):.6f}%{at + 0.001:.6f}", "-show_entries",
                        "packet=pts_time,flags", "-of", "csv=p=0", path], timeout=60)
    if result.returncode != 0:
        raise ProbeError(f"Could not read {Path(path).name}: {result.stderr.strip() or 'ffprobe failed'}")
    best = None
    for line in result.stdout.splitlines():
        time, _, flags = line.partition(",")
        try:
            t = float(time)
        except ValueError:
            continue
        if "K" in flags and t <= at + 0.001 and (best is None or t > best):
            best = t
    if best is None:
        raise ProbeError(f"Could not find a keyframe before {seconds:.1f} seconds in {Path(path).name}")
    return max(0.0, best - origin)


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
    if result.returncode != 0:
        raise ProbeError(f"Could not read {path.name}: {result.stderr.strip() or 'ffprobe failed'}")
    video = audio = None
    worst = pending = 0.0
    for line in result.stdout.splitlines():
        index, _, time = line.partition(",")
        k = kind.get(index)
        try:
            t = float(time)
        except ValueError:
            continue
        if k == "video":
            video = t
            # Audio ahead of this frame only counts once video follows it: after the video ends,
            # audio that runs on is just longer, not stored ahead.
            worst, pending = max(worst, pending), 0.0
        elif k == "audio":
            audio = t
            if video is not None:
                pending = max(pending, audio - video)
    return worst


def _tag_seconds(tags: dict) -> float:
    """A Matroska DURATION tag (``00:23:40.044000000``) in seconds; 0 when there is none."""
    text = str(tags.get("DURATION") or tags.get("DURATION-eng") or "")
    try:
        h, m, sec = text.split(":")
        return int(h) * 3600 + int(m) * 60 + float(sec)
    except ValueError:
        return 0.0


def _fraction(text: str | None) -> Fraction:
    try:
        value = Fraction(text or "0")
    except (ValueError, ZeroDivisionError):
        return Fraction(0)
    return value


def _hdr_metadata(side_data: list[dict]) -> tuple[dict[str, float] | None, tuple[int, int] | None]:
    mastering = light = None
    for d in side_data:
        kind = d.get("side_data_type", "")
        if kind == "Mastering display metadata" and d.get("max_luminance"):
            try:
                mastering = {k: float(_fraction(str(d[k]))) for k in (
                    "red_x", "red_y", "green_x", "green_y", "blue_x", "blue_y", "white_point_x", "white_point_y",
                    "min_luminance", "max_luminance")}
            except KeyError:
                mastering = None
        elif kind == "Content light level metadata":
            light = (int(d.get("max_content") or 0), int(d.get("max_average") or 0))
    return mastering, light


def _packet_duration(path: Path, ffprobe: Path, video: dict, fmt: dict, fps: Fraction) -> float | None:
    """Measure the picture alone when only the container reports a length."""
    try:
        origin = float(fmt.get("start_time") or 0)
        start = float(video.get("start_time", origin))
        end = origin + float(fmt["duration"])
        # A Matroska seek past the picture can land on its last keyframe. If it lands on
        # trailing audio or subtitles instead, retry farther back. Read through EOF in both cases.
        for back in (5, 600):
            at = max(origin, end - back)
            interval = ["-read_intervals", f"{at:.6f}%"] if at > origin else []
            result = tools.run([ffprobe, "-v", "error", "-select_streams", str(video.get("index", 0)),
                                *interval, "-show_entries", "packet=pts_time,duration_time", "-of", "csv=p=0",
                                path], timeout=15)
            if not result.stdout.strip() and interval:
                continue
            if result.returncode or result.stderr.strip():
                return None
            # B-frames can put the latest presentation time before the last packet in the file.
            latest = None
            for line in result.stdout.splitlines():
                if not line:
                    continue
                pts, _, rest = line.partition(",")
                length = rest.partition(",")[0]
                seconds = float(length) if length not in ("", "N/A") else 0
                if seconds <= 0 and fps > 0:
                    seconds = 1 / float(fps)
                finish = float(pts) + seconds
                if not math.isfinite(finish) or seconds <= 0:
                    return None
                latest = max(latest, finish) if latest is not None else finish
            if latest is not None and latest > start:
                return latest - start
            return None
    except (OSError, subprocess.TimeoutExpired, KeyError, TypeError, ValueError):
        pass
    return None


def probe(path: Path, ffprobe: Path) -> MediaInfo:
    result = tools.run(
        [ffprobe, "-v", "error", "-show_streams", "-show_format", "-show_chapters",
         "-show_data_hash", "sha256", "-of", "json", path],
        timeout=60,
    )
    if result.returncode != 0:
        raise ProbeError(f"Could not read {path.name}: {result.stderr.strip() or 'ffprobe failed'}")
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ProbeError(f"Could not read {path.name}: ffprobe gave no usable answer.") from exc
    info = parse(path, data, ffprobe=ffprobe)
    if info.hdr == "HDR10" and info.mastering is None and info.light_level is None:
        # Most files keep this metadata in the first frame, not in the stream header.
        first = tools.run([ffprobe, "-v", "error", "-select_streams", f"{info.video_index}", "-read_intervals", "%+#1",
                           "-show_frames", "-show_entries", "frame=side_data_list", "-of", "json", path], timeout=60)
        try:
            frames = json.loads(first.stdout).get("frames", [])
        except json.JSONDecodeError:
            frames = []
        if frames:
            info.mastering, info.light_level = _hdr_metadata(frames[0].get("side_data_list", []))
    return info


def _bits(stream: dict) -> int:
    """An audio stream's bit depth: what its format stores (24 for TrueHD and 24-bit FLAC or PCM), or 0."""
    for key in ("bits_per_raw_sample", "bits_per_sample"):
        value = str(stream.get(key) or "")
        if value.isdigit() and int(value) > 0:
            return int(value)
    return 0


def _chapter_marks(chapters: list[dict], video_start: float, fps: Fraction) -> list[tuple[int, str]]:
    """Frame zero is the first video frame, even when audio starts earlier."""
    marks = []
    for n, chapter in enumerate(chapters, 1):
        try:
            if "start_time" in chapter:
                at = float(chapter["start_time"])
            else:
                at = float(int(chapter["start"]) * Fraction(chapter["time_base"]))
        except (KeyError, ValueError, TypeError, ZeroDivisionError, OverflowError):
            continue
        frame = (at - video_start) * float(fps or 24)
        if math.isfinite(frame):
            tags = chapter.get("tags") or {}
            title = str(tags.get("title") or tags.get("TITLE") or "").strip()
            marks.append((max(0, round(frame)), title or f"Chapter {n}"))
    return marks


def _artwork(streams: list[dict]) -> tuple[int, list[Cover]]:
    """FFmpeg presents most Matroska covers as attached video packets, just like MP4."""
    pictures = []
    count = 0
    for stream in streams:
        tags = stream.get("tags") or {}
        mime = str(tags.get("mimetype", "")).lower()
        name = str(tags.get("filename", ""))
        if stream.get("codec_type") == "attachment" and mime.startswith("image/"):
            count += 1
            pictures.append(Cover(stream["index"], mime, name, True, stream.get("extradata_hash", "")))
        elif stream.get("codec_type") == "video" and stream.get("disposition", {}).get("attached_pic"):
            count += 1
            mime = {"mjpeg": "image/jpeg", "png": "image/png", "bmp": "image/bmp",
                    "webp": "image/webp", "gif": "image/gif"}.get(stream.get("codec_name"))
            if mime:
                pictures.append(Cover(stream["index"], mime, name))
    return count, pictures


def _frame_count(video: dict, fps: Fraction, duration: float) -> tuple[int, bool]:
    frames = int(video.get("nb_frames") or 0)
    # Matroska statistics tags (NUMBER_OF_FRAMES, BPS, ...) are written once by the muxer. A file cut out of a
    # longer one with `ffmpeg -c copy` keeps them unchanged, so they describe the whole original. When the
    # video's frame count disagrees with its length, every statistics tag in the file is ignored.
    stale = False
    if not frames:
        tags = video.get("tags", {})
        frames = int(tags.get("NUMBER_OF_FRAMES") or tags.get("NUMBER_OF_FRAMES-eng") or 0)
        if frames and fps and duration:
            expected = duration * float(fps)
            if abs(frames - expected) > max(2.0, expected * 0.01):
                frames, stale = 0, True
    if not frames and fps:
        frames = int(round(duration * float(fps)))
    return frames, stale


def parse(path: Path, data: dict, *, ffprobe: Path | None = None) -> MediaInfo:
    streams = data.get("streams", [])
    video = next(
        (s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")),
        None,
    )
    if video is None:
        raise ProbeError(f"{path.name} has no video stream.")
    fmt = data.get("format", {})
    fps = _fraction(video.get("avg_frame_rate")) or _fraction(video.get("r_frame_rate"))
    video_length = float(video.get("duration") or 0) or _tag_seconds(video.get("tags", {}))
    duration = video_length or float(fmt.get("duration") or 0)
    header_timing = None
    # Audio and subtitles can run past the picture. Only pay for a seek when the
    # video has no length of its own and another stream could set the file length.
    if ffprobe and not video_length and duration > 0 and any(
            s is not video and s.get("codec_type") in ("audio", "subtitle", "video", "data")
            and not s.get("disposition", {}).get("attached_pic") for s in streams):
        measured = _packet_duration(path, ffprobe, video, fmt, fps)
        if measured is not None:
            header_timing = duration, _frame_count(video, fps, duration)[0]
            duration = measured
    frames, stale = _frame_count(video, fps, duration)

    side = [d.get("side_data_type", "") for d in video.get("side_data_list", [])]
    dynamic = []
    if any("DOVI" in s or "Dolby Vision" in s for s in side):
        dynamic.append("Dolby Vision")
    if any("HDR10+" in s or "HDR Dynamic Metadata SMPTE2094-40" in s for s in side):
        dynamic.append("HDR10+")
    transfer = str(video.get("color_transfer") or "unknown")
    try:
        video_start = max(0.0, float(video.get("start_time") or 0) - float(fmt.get("start_time") or 0))
    except ValueError:
        video_start = 0.0
    sar = _fraction(str(video.get("sample_aspect_ratio") or "1:1").replace(":", "/")) or Fraction(1)
    width, height = int(video.get("width") or 0), int(video.get("height") or 0)
    rotation = next((d.get("rotation") for d in video.get("side_data_list", []) if "rotation" in d), None)
    rotation = rotation if rotation is not None else video.get("tags", {}).get("rotate", 0)
    try:
        turned = int(float(rotation)) % 180 == 90
    except (TypeError, ValueError):
        turned = False
    if turned:
        # Decoders (BestSource, FFmpeg) turn the picture upright, so it arrives with these sides swapped.
        width, height = height, width
        sar = 1 / sar

    tracks: list[Track] = []
    counts = {"Audio": 0, "Subtitles": 0}
    covers, artwork = _artwork(streams)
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
        lang_code = str(tags.get("language", "und")).lower()
        disposition = s.get("disposition", {})
        count = None if stale else next(
            (tags[k] for k in ("NUMBER_OF_FRAMES", "NUMBER_OF_FRAMES-eng") if k in tags), None)
        tracks.append(Track(
            index=int(s.get("index", 0)),
            kind=kind,
            n=counts[kind],
            lang=LANGUAGES.get(lang_code, lang_code),
            fmt=fmt_text,
            title=str(tags.get("title", "")),
            default=bool(disposition.get("default")),
            codec=codec,
            code=lang_code,
            forced=bool(disposition.get("forced")),
            comment=bool(disposition.get("comment")),
            channels=int(s.get("channels") or 0),
            events=int(count) if str(count or "").isdigit() else None,
            bits=_bits(s) if kind == "Audio" else 0,
            profile=str(s.get("profile") or ""),
        ))

    return MediaInfo(
        path=path,
        width=width,
        height=height,
        fps=fps,
        frames=frames,
        duration=duration,
        header_timing=header_timing,
        pix_fmt=str(video.get("pix_fmt", "")),
        codec=str(video.get("codec_name", "")),
        color_space=str(video.get("color_space") or "unknown"),
        color_primaries=str(video.get("color_primaries") or "unknown"),
        color_transfer=transfer,
        color_range=str(video.get("color_range") or "tv"),
        hdr=HDR_TRANSFERS.get(transfer, ""),
        dynamic_hdr=dynamic,
        tracks=tracks,
        attachments=attachments - sum(pic.attachment for pic in artwork),
        chapter_marks=_chapter_marks(data.get("chapters", []), video_start, fps),
        chapters=len(data.get("chapters", [])),
        title=str(fmt.get("tags", {}).get("title") or fmt.get("tags", {}).get("TITLE") or ""),
        tags={str(k).upper(): str(v) for k, v in (fmt.get("tags") or {}).items()},
        video_index=int(video.get("index", 0)),
        video_start=round(video_start, 6),
        b_frames=int(video.get("has_b_frames") or 0) > 0,
        sar=sar,
        covers=covers,
        artwork=artwork,
        field_order=str(video.get("field_order") or ""),
        extra_video=sum(1 for st in streams if st.get("codec_type") == "video"
                        and not st.get("disposition", {}).get("attached_pic")) - 1,
        data_streams=sum(1 for st in streams if st.get("codec_type") == "data"),
        mastering=_hdr_metadata(video.get("side_data_list", []))[0],
        light_level=_hdr_metadata(video.get("side_data_list", []))[1],
    )
