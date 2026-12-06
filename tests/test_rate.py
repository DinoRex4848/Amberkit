from pathlib import Path

from amberkit.core import queue, worker


def test_rate_averages_over_window(monkeypatch):
    now = [0.0]
    out = []
    monkeypatch.setattr(worker.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(worker, "emit", lambda kind, **p: out.append(p))
    rate = worker.Rate(window=10.0)
    frame = 0
    # 20 s at a steady 10 fps, then one burst frame that would spike a short window.
    for _ in range(200):
        now[0] += 0.1
        frame += 1
        rate.update(frame, 1000)
    assert abs(out[-1]["fps"] - 10.0) < 0.2
    assert now[0] - rate.samples[0][0] <= 10.1
    now[0] += 0.01
    rate.update(frame + 1, 1000, force=True)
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



