from pathlib import Path

from amberkit.core import performance, queue, worker


def test_rate_averages_over_window(monkeypatch):
    out = []
    monkeypatch.setattr(performance.time, "monotonic", lambda: 0.0)
    rate = performance.Monitor(1000, None, lambda kind, **p: out.append(p))
    # 20 s at a steady 10 fps, then one burst frame that would spike a short window.
    for frame in range(1, 201):
        rate.frames = frame
        rate.tick(frame / 10, {})
    assert abs(out[-1]["fps"] - 10.0) < 0.2
    assert 20 - rate.samples[0][0] <= 10.1
    rate.frames += 1
    rate.tick(20.01, {}, final=True)
    assert abs(out[-1]["fps"] - 10.0) < 0.5


def test_vs_threads_caps_software_encoders_and_leaves_room_for_hw():
    assert worker._vs_threads(["ffmpeg", "-i", "-", "-c:v", "libsvtav1"], cpus=24) == 12
    assert worker._vs_threads(["ffmpeg", "-i", "-", "-c:v", "libx265"], cpus=16) == 8
    assert worker._vs_threads(["ffmpeg", "-i", "-", "-c:v", "av1_nvenc"], cpus=24) == 22
    assert worker._vs_threads(["ffmpeg", "-i", "-", "-c:v", "hevc_qsv"], cpus=8) == 6
    assert worker._vs_threads(["ffmpeg", "-i", "-", "-c:v", "libx264"], cpus=2) == 2


def test_finished_detail_includes_average_fps_for_encoded_jobs(monkeypatch, tmp_path):
    q = queue.Queue.__new__(queue.Queue)
    q.log = lambda *a, **kw: None
    q.after_output = lambda *a, **kw: None
    ctx = queue.Context(settings={}, ffmpeg=Path("ffmpeg"), ffprobe=Path("ffprobe"),
                        find_model=lambda _: None, engine_path=lambda *a: None,
                        engine_cache=tmp_path, jobs_dir=tmp_path, models_folder=tmp_path)
    out = tmp_path / "out.mkv"
    out.write_bytes(b"")
    monkeypatch.setattr(queue.time, "time", lambda: 200.0)

    encoded = queue.Job(id="j1", kind="video", name="E01.mkv", started=100.0)
    q._finished(encoded, ctx, out, "finished.", frames=1280)
    assert encoded.detail == "Finished in 1 min 40 s at 12.8 fps"
    assert encoded.fps == 12.8

    remux = queue.Job(id="j2", kind="video", name="E02.mkv", started=195.0)
    q._finished(remux, ctx, out, "finished.", frames=0)
    assert remux.detail == "Finished in 5 s"


def test_signal_reason_explains_oom_kills(monkeypatch):
    monkeypatch.setattr(worker.sys, "platform", "linux")
    assert "out of memory" in worker._signal_reason("FFmpeg", -9)
    assert "signal 11" in worker._signal_reason("FFmpeg", -11)
    assert worker._signal_reason("FFmpeg", 1) == ""
    assert worker._signal_reason("FFmpeg", 0) == ""
    monkeypatch.setattr(worker.sys, "platform", "win32")
    assert "out of memory" in worker._signal_reason("FFmpeg", -1073741801)
    assert worker._signal_reason("FFmpeg", 1) == ""


def test_frame_pipe_measures_frame_writes_and_subtracts_transfer_cost(monkeypatch):
    from io import BytesIO

    clock = iter([0, 0.01, 0.1, 0.16])
    monkeypatch.setattr(performance.time, "monotonic", lambda: next(clock))
    stream = BytesIO()
    pipe = performance.FramePipe(stream)
    pipe.delivered(0, 2)
    for n in (1, 2):
        pipe.write(b"FRAME\n")
        pipe.write(b"abcd")
        pipe.delivered(n, 2)
    pipe.flush()
    assert stream.getvalue() == b"FRAME\nabcd" * 2
    frames, writing, waiting = pipe.counts
    assert frames == 2 and pipe.finished == 0.16
    assert round(writing, 4) == 0.07 and round(waiting, 4) == 0.05


def test_pressure_uses_wait_time_even_when_both_rates_match(monkeypatch):
    from io import BytesIO

    monkeypatch.setattr(performance.time, "monotonic", lambda: 0)
    for wait, expected in [(0.04, "processing"), (0.22, "balanced"), (0.7, "ffmpeg")]:
        pipe = performance.FramePipe(BytesIO())
        out = []
        monitor = performance.Monitor(50, pipe, lambda _, **msg: out.append(msg["performance"]))
        for t in range(1, 6):
            monitor.frames = t * 10
            pipe.counts = (t * 10, (wait + .05) * t, wait * t)
            monitor.tick(t, {"cpu": 10 * t, **({"gpu": 0, "vram": 2048, "vramTotal": 4096} if t < 3 else {})})
        assert out[2]["limit"] == "warming" and out[-1]["limit"] == expected
        assert out[-1]["vsFps"] == out[-1]["fps"] == 10
        assert "gpu" not in out[-1]
        pipe.finished = 5
        monitor.tick(6, {})
        assert out[-1]["limit"] == "finishing"
        monitor.tick(8, {}, final=True)
        final = out[-1]
        assert final["vsFps"] == 10 and final["average"] == 6.25
        assert final["wait"] == round(100 * wait, 1) and final["limit"] == expected
        assert (final["cpu"], final["gpu"], final["vram"], final["vramTotal"]) == (30, 0, 2048, 4096)


def test_no_vs_diagnosis_for_short_runs_or_ffmpeg_alone(monkeypatch):
    from io import BytesIO

    monkeypatch.setattr(performance.time, "monotonic", lambda: 0)
    for pipe in (None, performance.FramePipe(BytesIO())):
        out = []
        monitor = performance.Monitor(20, pipe, lambda _, **msg: out.append(msg))
        monitor.read_progress(BytesIO(b"noise\nframe=    7\nframe=N/A\nfps=80\nframe=20\nprogress=end\n"))
        monitor.tick(0.25, {}, final=True)
        stats = out[-1]["performance"]
        assert out[-1]["frame"] == 20 and out[-1]["final"]
        assert stats["average"] == 80 and not stats.get("limit")
        assert ("vsFps" in stats) == (pipe is not None)


def test_missing_gpu_driver_and_missing_counters_are_independent(monkeypatch):
    import sys
    from types import SimpleNamespace

    monkeypatch.setitem(sys.modules, "pynvml", None)
    monkeypatch.setitem(sys.modules, "psutil", SimpleNamespace(cpu_percent=lambda: 42))
    hardware = performance.Hardware()
    assert hardware.read() == {"cpu": 42}
    hardware.close()
    closed = []
    fake = SimpleNamespace(nvmlInit=lambda: None, nvmlDeviceGetHandleByIndex=lambda n: n,
                           nvmlDeviceGetName=lambda _: "GPU", nvmlShutdown=lambda: closed.append(True),
                           nvmlDeviceGetMemoryInfo=lambda _: SimpleNamespace(used=2**30, total=2**32))
    monkeypatch.setitem(sys.modules, "pynvml", fake)
    hardware = performance.Hardware()
    assert hardware.read() == {"cpu": 42, "gpuName": "GPU", "vram": 1024, "vramTotal": 4096}
    hardware.close()
    assert closed == [True]


def test_export_graph_stays_bounded_and_is_available_after_completion():
    import threading

    q = queue.Queue.__new__(queue.Queue)
    q._lock = threading.RLock()
    job = queue.Job(id="j1", kind="video", name="A")
    q._jobs = [job]
    events = []
    q._emit = events.append
    for i in range(1, 301):
        q._progress(job, {"frame": i, "total": 300, "fps": 2, "final": i == 300,
                          "performance": {"seconds": i / 2, "fps": 2, "average": 2}})
    job.state = "done"
    stats = q.details(job.id)["performance"]
    assert events[-1]["performance"] == stats and stats["final"]
    assert len(stats["history"]) == 120 and stats["history"][-1] == (150, 2)
    assert len(events[0]["performance"]["history"]) == 1
    assert "performance" not in job.to_dict()


def test_vapoursynth_worker_reports_both_stages_for_real(tmp_path):
    import json
    import shutil
    import subprocess
    import sys

    import pytest

    pytest.importorskip("vapoursynth")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("needs FFmpeg")
    script = tmp_path / "job.vpy"
    script.write_text("import vapoursynth as vs\n"
                      "vs.core.std.BlankClip(width=160, height=120, length=32, format=vs.YUV420P8).set_output()\n",
                      encoding="utf-8")
    spec = tmp_path / "job.json"
    command = [ffmpeg, "-v", "error", "-progress", "pipe:1", "-re", "-f", "yuv4mpegpipe", "-i", "-",
               "-c:v", "ffv1", str(tmp_path / "out.mkv")]
    spec.write_text(json.dumps({"kind": "vapoursynth", "script": str(script), "ffmpeg": command}), encoding="utf-8")
    done = subprocess.run([sys.executable, "-m", "amberkit.core.worker", str(spec)], timeout=30,
                          capture_output=True, encoding="utf-8", check=True)
    messages = [json.loads(line) for line in done.stdout.splitlines()]
    ticks = [m for m in messages if m["type"] == "progress"]
    assert ticks[-1]["final"] and ticks[-1]["frame"] == ticks[-1]["total"] == 32
    assert ticks[-1]["performance"]["vsFps"] > 0 and ticks[-1]["performance"]["average"] > 0
    assert 0 <= ticks[-1]["performance"]["wait"] <= 100
