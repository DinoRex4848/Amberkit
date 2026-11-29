import pytest

from amberkit.core import encode


def test_every_encoder_makes_valid_default_args():
    for enc in encode.encoders():
        settings = encode.default_simple(enc["id"])
        args = encode.simple_args(settings)
        assert args[:2] == ["-c:v", enc["ffmpeg"]]
        # What Simple mode writes must pass the Advanced-mode check too.
        assert [p for p in encode.check_video_args(" ".join(args)) if p.level == "error"] == []


def test_simple_args_av1():
    args = encode.simple_args({"encoder": "av1", "rate": "quality", "quality": 18, "preset": "6", "depth": 10})
    assert args == ["-c:v", "libsvtav1", "-crf", "18", "-preset", "6", "-pix_fmt", "yuv420p10le"]


def test_simple_args_bitrate_and_tune():
    args = encode.simple_args({"encoder": "hevc", "rate": "bitrate", "bitrate": 6000, "preset": "slow",
                               "depth": 10, "tune": "grain"})
    assert "-b:v" in args and "6000k" in args and "-crf" not in args
    assert args[args.index("-tune") + 1] == "grain"


@pytest.mark.parametrize("settings", [
    {"encoder": "nope"},
    {"encoder": "av1", "rate": "quality", "quality": 99, "preset": "6", "depth": 10},
    {"encoder": "av1", "rate": "quality", "quality": 20, "preset": "slow", "depth": 10},
    {"encoder": "h264", "rate": "quality", "quality": 20, "preset": "slow", "depth": 12},
    {"encoder": "h264", "rate": "quality", "quality": 20, "preset": "slow", "depth": 8, "tune": "nonsense"},
    {"encoder": "hevc", "rate": "bitrate", "bitrate": 5, "preset": "slow", "depth": 10},
])
def test_simple_args_refuses_bad_settings(settings):
    with pytest.raises(encode.EncodeError):
        encode.simple_args(settings)


def test_summary():
    assert encode.summary({"encoder": "hevc", "rate": "quality", "quality": 20, "depth": 10, "keep_hdr": True}) == (
        "HEVC · 10-bit", "Quality 20")
    assert encode.summary({"encoder": "ffv1", "depth": 10, "keep_hdr": False})[1] == "Lossless"


def errors(text):
    return [p.token for p in encode.check_video_args(text) if p.level == "error"]


def test_video_args_accepted():
    assert errors("-c:v libx265 -crf 20 -preset slow -x265-params aq-mode=3 -vf scale=1920:-2 -b:v 0") == []
    assert errors('-c:v libsvtav1 -svtav1-params "tune=0:film-grain=8" -pix_fmt yuv420p10le') == []


@pytest.mark.parametrize("text,bad", [
    ("-c:v libx265 -c:a aac", "-c:a"),
    ("-c:v libx265 -codec:a flac", "-codec:a"),
    ("-c:v libx265 -c:s copy", "-c:s"),
    ("-c:v libx265 -b:a 192k", "-b:a"),
    ("-c copy", "-c"),
    ("-c:v libx265 -acodec aac", "-acodec"),
    ("-c:v libx265 -map 0", "-map"),
    ("-c:v libx265 -an", "-an"),
    ("-i in.mkv -c:v libx265", "-i"),
    ("-c:v libx265 out.mkv", "out.mkv"),
    ("-c:v libx265 -y", "-y"),
    ("-c:v libx265 -filter_complex [0:v]scale", "-filter_complex"),
    ("-c:v libx265 -c:1 aac", "-c:1"),
    ("-c:v libx265 -metadata title=x", "-metadata"),
    ("-c:v libx265 -metadata:s:a:0 title=x", "-metadata:s:a:0"),
    ("-c:v libx265 -map_metadata:s:a 0", "-map_metadata:s:a"),
    ("-c:v libx265 out.mka", "out.mka"),
    ("-c:v libx265 -crf 20 whatever", "whatever"),
    ("-c:v libx265 -vstats_file stats.log", "-vstats_file"),
    # Found in review: options outside the allowlist, and values that write files or skip the encode.
    ("-c:v libx265 -stats_enc_post /tmp/x", "-stats_enc_post"),
    ("-c:v libx264 -x264-params stats=/home/u/.bashrc:pass=1", "stats=/home/u/.bashrc"),
    ("-c:v libx265 -frames:v 10", "-frames:v"),
    ("-c:v libx265 -fs 1M", "-fs"),
    ("-c:v libx265 -shortest", "-shortest"),
    ("-c:v copy", "copy"),
    ("-c:v libx265 -vf movie=x.png", "movie=x.png"),
])

def test_video_args_refused(text, bad):
    assert bad in errors(text)

def test_filter_values_naming_files_are_not_outputs():
    assert errors("-c:v libx265 -vf subtitles=ep1.mkv") == []


def test_missing_codec_is_a_warning_and_bad_quotes_an_error():
    problems = encode.check_video_args("-crf 20")
    assert [p.level for p in problems] == ["warn"]
    assert errors('-c:v libx265 -x265-params "unclosed') == [""]
    assert errors("   ") == [""]
