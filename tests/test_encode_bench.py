"""The encoding benchmark (core/encode_bench.py): what it times, and a run for real."""
import shutil
import subprocess
import time
from fractions import Fraction

import pytest

from amberkit.core import encode_bench

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")


def test_frame_count_is_a_few_seconds_but_fewer_for_huge_pictures():
    fps = Fraction(24000, 1001)
    assert encode_bench.frame_count(1920, 1080, "YUV420P10", fps, 30000) == 120  # 5 s
    # 4K 10-bit is about 25 MB a frame: capped by the bytes written to disk first, never below 48 frames.
    assert encode_bench.frame_count(3840, 2160, "YUV420P10", fps, 30000) == 100
    assert encode_bench.frame_count(7680, 4320, "YUV420P10", fps, 30000) == 48
    assert encode_bench.frame_count(1920, 1080, "YUV420P10", fps, 30) == 30  # a short file: all of it


def test_steady_fps_leaves_out_the_encoders_start():
    # 100 frames: nothing for the first 2 s (the encoder setting up), then 10 frames a second.
    samples = [(2.0 + i / 10, i) for i in range(0, 100, 5)]
    assert encode_bench.steady_fps(samples, 100, 0.0, 12.0) == pytest.approx(10, rel=0.02)
    # Too quick for any progress report: the whole run.
    assert encode_bench.steady_fps([], 100, 0.0, 2.0) == 50


def test_key_changes_with_the_settings_and_size():
    a = encode_bench.key(["-c:v", "libx264", "-crf", "18"], 1920, 1080, "YUV420P10")
    assert a == encode_bench.key(["-c:v", "libx264", "-crf", "18"], 1920, 1080, "YUV420P10")
    assert a != encode_bench.key(["-c:v", "libx264", "-crf", "20"], 1920, 1080, "YUV420P10")
    assert a != encode_bench.key(["-c:v", "libx264", "-crf", "18"], 3840, 2160, "YUV420P10")


@needs_ffmpeg
def test_encode_benchmark_for_real(tmp_path):
    pytest.importorskip("vapoursynth")
    from fastapi.testclient import TestClient

    from amberkit.server.app import create_app

    src = tmp_path / "v" / "A.mkv"
    src.parent.mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=24:duration=6",
                    "-c:v", "ffv1", str(src)], check=True)
    hdr = {"x-amberkit-token": "t"}
    c = TestClient(create_app("t", web_dir=tmp_path / "noweb"), base_url="http://127.0.0.1:1")
    proj = c.post("/api/project/open", json={"folder": str(src.parent)}, headers=hdr).json()["project"]
    recipe = proj["groups"][0]["recipe"]
    recipe["video"]["layers"] = []
    recipe["encode"]["enabled"] = True
    recipe["encode"]["mode"] = "advanced"
    recipe["encode"]["advanced"] = "-c:v libx264 -preset ultrafast -crf 30 -pix_fmt yuv420p"
    body = {"source": "s1", "recipe": recipe}

    info = c.post("/api/encode/benchmark/info", json=body, headers=hdr).json()
    assert (info["width"], info["height"]) == (320, 240) and info["result"] is None
    assert "libx264" in info["args"] and info["frames"] == 120 and info["models"] == []

    queued = c.post("/api/encode/benchmark", json=body, headers=hdr).json()
    assert queued["key"] == info["key"]
    deadline = time.time() + 60
    while time.time() < deadline:
        job = c.get("/api/bootstrap", headers=hdr).json()["queue"][-1]
        if job["state"] not in ("queued", "running"):
            break
        time.sleep(0.3)
    assert job["encodeBenchmark"] and job["benchKey"] == info["key"]
    assert job["state"] == "done", c.get(f"/api/queue/{job['id']}", headers=hdr).json()["log"]

    got = c.post("/api/encode/benchmark/info", json=body, headers=hdr).json()["result"]
    assert got["fps"] > 0 and got["frames"] == 120 and (got["width"], got["height"]) == (320, 240)
    assert got["kbps"] > 0 and got["source"] == "A.mkv"
    # The test frames are deleted afterwards.
    assert not list((tmp_path / "home").rglob("frames.y4m"))
    # Its details show what made the frames and the encode that was timed (rule 2).
    details = c.get(f"/api/queue/{job['id']}", headers=hdr).json()
    assert "bs.VideoSource" in details["script"] and "libx264" in details["commands"]
    # Run again queues the same benchmark.
    assert c.post("/api/queue/rerun", json={"job": job["id"]}, headers=hdr).json()["queued"] == 1

    # Encode off: nothing to time, said plainly.
    recipe["encode"]["enabled"] = False
    r = c.post("/api/encode/benchmark/info", json=body, headers=hdr)
    assert r.status_code == 400 and "Encode is off" in r.json()["detail"]
