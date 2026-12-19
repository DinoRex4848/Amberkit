import shutil
import subprocess
from pathlib import Path

import pytest

from amberkit.core import project
from amberkit.core.probe import parse

FFPROBE = {
    "streams": [
        {"index": 0, "codec_type": "video", "codec_name": "hevc", "width": 1920, "height": 1080,
         "avg_frame_rate": "24000/1001", "pix_fmt": "yuv420p10le", "color_transfer": "smpte2084",
         "color_space": "bt2020nc", "duration": "1420.5", "side_data_list": [{"side_data_type": "DOVI configuration record"}]},
        {"index": 1, "codec_type": "audio", "codec_name": "flac", "channels": 2, "tags": {"language": "jpn"},
         "disposition": {"default": 1}},
        {"index": 2, "codec_type": "subtitle", "codec_name": "ass", "tags": {"language": "eng", "title": "Full"}},
        {"index": 3, "codec_type": "attachment"},
    ],
    "format": {"duration": "1420.5"},
    "chapters": [{}, {}],
}


def test_parse():
    info = parse(Path("E01.mkv"), FFPROBE)
    assert (info.width, info.height, info.hdr, info.dynamic_hdr) == (1920, 1080, "HDR10", ["Dolby Vision"])
    assert info.frames == round(1420.5 * 24000 / 1001)
    assert [(t.kind, t.lang, t.fmt) for t in info.tracks] == [("Audio", "Japanese", "FLAC 2.0"),
                                                             ("Subtitles", "English", "ASS")]
    assert (info.attachments, info.chapters) == (1, 2)
    assert info.info == "1920×1080 · 23.976 fps · 23:40 · HDR10"


def test_natural_order_and_partials_skipped(tmp_path):
    for name in ["E10.mkv", "E2.mkv", "E1.mkv", "E3.partial.mkv", "notes.txt"]:
        (tmp_path / name).write_bytes(b"")
    assert [p.name for p in project.video_files(tmp_path)] == ["E1.mkv", "E2.mkv", "E10.mkv"]


def test_layouts_group_matching_files():
    a = parse(Path("E01.mkv"), FFPROBE)
    b = parse(Path("NCOP.mkv"), {**FFPROBE, "streams": FFPROBE["streams"][:2]})
    p = project.Project(name="Show", folder=None, sources=[project.SourceFile("s1", a.path, a),
                                                          project.SourceFile("s2", b.path, b),
                                                          project.SourceFile("s3", a.path, a)])
    d = p.to_dict()
    assert [s["layout"] for s in d["sources"]] == ["L1", "L2", "L1"]
    assert [t["kind"] for t in d["layouts"][0]["tracks"]] == ["Audio", "Subtitles", "Fonts", "Chapters"]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")
def test_open_folder_probes_real_files(tmp_path):
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=24:duration=1",
                    "-c:v", "ffv1", str(tmp_path / "Clip 1.mkv")], check=True)
    (tmp_path / "Broken 2.mkv").write_bytes(b"not a video")
    p = project.open_folder(tmp_path, Path(shutil.which("ffprobe")), project.new_recipe())
    bad, good = p.sources  # natural order: Broken 2, Clip 1
    assert good.info and (good.info.width, good.info.frames) == (320, 24)
    assert bad.info is None and bad.problem


def test_rotated_video_is_measured_upright():
    from fractions import Fraction
    from pathlib import Path

    from amberkit.core.probe import parse

    data = {"streams": [{"index": 0, "codec_type": "video", "width": 320, "height": 240, "avg_frame_rate": "30/1",
                         "duration": "1", "sample_aspect_ratio": "1:1",
                         "side_data_list": [{"side_data_type": "Display Matrix", "rotation": -90}]},
                        {"index": 1, "codec_type": "video", "disposition": {"attached_pic": 1}}],
            "format": {"start_time": "0.000000"}}
    i = parse(Path("phone.mp4"), data)
    assert (i.width, i.height, i.covers, i.sar) == (240, 320, 1, Fraction(1))


def test_video_start_and_matroska_stream_duration():
    from pathlib import Path

    from amberkit.core.probe import parse

    data = {"streams": [{"index": 0, "codec_type": "video", "width": 64, "height": 64, "avg_frame_rate": "24/1",
                         "start_time": "1.500000", "tags": {"DURATION": "00:00:05.000000000"}}],
            "format": {"start_time": "0.500000", "duration": "9.0"}}
    i = parse(Path("x.mkv"), data)
    assert i.video_start == 1.0 and i.duration == 5.0


def test_stale_matroska_statistics_from_a_cut_are_ignored():
    """`ffmpeg -ss ... -c copy` keeps the original's NUMBER_OF_FRAMES; the cut's own length wins."""
    from pathlib import Path

    from amberkit.core.probe import parse

    stats = {"DURATION": "00:25:10.716000000", "DURATION-eng": "02:48:41.319541666", "NUMBER_OF_FRAMES-eng": "242669"}
    data = {"streams": [{"index": 0, "codec_type": "video", "width": 64, "height": 64,
                         "avg_frame_rate": "24000/1001", "tags": stats},
                        {"index": 1, "codec_type": "subtitle", "codec_name": "hdmv_pgs_subtitle",
                         "tags": {"DURATION-eng": "02:48:19.8", "NUMBER_OF_FRAMES-eng": "4444"}}],
            "format": {"duration": "1510.716"}}
    i = parse(Path("cut.mkv"), data)
    assert i.duration == 1510.716 and i.frames == round(1510.716 * 24000 / 1001)
    assert i.tracks[-1].events is None


def test_chapter_marks_belong_to_the_source_even_when_chapters_are_unchecked():
    video = {**FFPROBE["streams"][0], "start_time": "0.5"}
    data = {"streams": [video], "chapters": [
        {"start_time": "0", "tags": {"title": "Opening"}},
        {"start": 1501, "time_base": "1/1000", "tags": {"TITLE": "Part 1"}},
        {"start_time": "2.502"}, {"start_time": "nan"}, {},
    ]}
    first = parse(Path("E01.mkv"), data)
    second = parse(Path("E02.mkv"), {**data, "chapters": [{"start_time": "5.505"}]})
    show = project.Project(name="Show", folder=None, sources=[
        project.SourceFile("s1", first.path, first, tracks=[{"id": "c", "keep": False}]),
        project.SourceFile("s2", second.path, second),
    ]).to_dict()
    a, b = show["sources"]
    assert a["layout"] == b["layout"]
    assert a["tracks"] == [{"id": "c", "keep": False}]
    assert a["chapters"] == [{"frame": 0, "title": "Opening"}, {"frame": 24, "title": "Part 1"},
                             {"frame": 48, "title": "Chapter 3"}]
    assert b["chapters"] == [{"frame": 120, "title": "Chapter 1"}]
