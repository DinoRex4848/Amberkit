"""When the queue finishes: the summary, the notification, the countdown to sleep or shut down, low priority
and how long job folders are kept."""
import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest

from amberkit.core import power, queue
from amberkit.core.session import Session
from amberkit.core.settings import SettingsStore
from amberkit.shell import notify as desktop_notify


def _queue(tmp_path):
    ctx = queue.Context(settings={"queue.priority": "low"}, ffmpeg=Path("ffmpeg"), ffprobe=Path("ffprobe"),
                        find_model=None, engine_path=None, engine_cache=tmp_path, jobs_dir=tmp_path,
                        models_folder=tmp_path)
    return queue.Queue(lambda: ctx, lambda e: None)


@pytest.mark.parametrize("jobs,called", [
    ([("video", "done"), ("video", "failed")], {"done": 1, "failed": 1, "cancelled": 0}),
    ([("benchmark", "done")], None),  # a benchmark on its own is not the queue's work finishing
    ([("video", "cancelled")], None),  # nor is canceling the last job by hand
    ([("video", "done"), ("video", "cancelled")], None),
    ([("video", "done"), ("video", "queued")], None),  # work is left (paused, say)
])
def test_the_queue_says_when_it_has_finished_its_work(tmp_path, jobs, called):
    q = _queue(tmp_path)
    try:
        seen = []
        q.on_finished = seen.append
        made = [queue.Job(id=f"j{i}", kind=kind, name=f"job {i}", state=state) for i, (kind, state) in enumerate(jobs)]
        with q._lock:
            q._jobs = made
            q._ended = [j for j in made if j.state not in queue.ACTIVE]
        q._maybe_finished()
        assert seen == ([called] if called else [])
    finally:
        q.stop()


@pytest.mark.parametrize("action", ["cancel", "remove"])
def test_emptying_a_paused_queue_does_not_carry_a_file_job_into_the_next_benchmark(tmp_path, action):
    q = _queue(tmp_path)
    try:
        q.pause(True)
        seen = []
        q.on_finished = seen.append
        with q._lock:
            q._ended = [queue.Job(id="j1", kind="video", name="done", state="done")]
            q._jobs = [*q._ended, queue.Job(id="j2", kind="video", name="waiting", state="queued")]
        getattr(q, action)("j2")
        with q._lock:
            q._ended.append(queue.Job(id="j3", kind="benchmark", name="benchmark", state="done"))
        q._maybe_finished()
        assert seen == []
    finally:
        q.stop()


def test_low_priority_is_passed_to_the_worker_but_not_to_benchmarks(tmp_path, monkeypatch):
    q = _queue(tmp_path)
    try:
        def refuse(*a, **k):
            raise OSError("not started in this test")

        monkeypatch.setattr(queue.subprocess, "Popen", refuse)
        q._low_priority = True
        for kind, low in (("video", True), ("benchmark", False)):
            folder = tmp_path / kind
            folder.mkdir()
            job = queue.Job(id=kind, kind=kind, name=kind, folder=folder)
            with pytest.raises(OSError):
                q._spawn(job, {"kind": "ffmpeg" if kind == "video" else kind})
            spec = json.loads((folder / "job.json").read_text(encoding="utf-8"))
            assert (spec.get("priority") == "low") is low
    finally:
        q.stop()


def test_the_session_notifies_then_counts_down(tmp_path):
    session = Session(SettingsStore())
    try:
        notes, started = [], []
        session.notify = lambda title, text: notes.append((title, text))
        session.when_done.start = lambda action, seconds=60: started.append(action)
        session._queue_finished({"done": 3, "failed": 0, "cancelled": 0})
        assert notes and "3 done" in notes[0][1] and not started  # notify is on by default, sleep is off

        session.store.update({"general.notify_when_done": False, "general.when_done": "shutdown"})
        notes.clear()
        session._queue_finished({"done": 1, "failed": 1, "cancelled": 0})
        assert notes == [] and started == ["shutdown"]
        assert "Queue finished: 1 done, 1 failed." in [line["text"] for line in session.queue.log_lines()]
    finally:
        session.close()


def _countdown(busy=False):
    done, events, lines = [], [], []
    fired = threading.Event()

    def perform(action):
        done.append(action)
        fired.set()
        return ""

    w = power.WhenDone(events.append, lambda: busy, lambda text, level: (lines.append(text), fired.set()),
                       perform=perform)
    return w, done, events, lines, fired


def test_the_countdown_sleeps_when_it_runs_out():
    w, done, events, _, fired = _countdown()
    w.start("sleep", seconds=0.05)
    assert events[-1]["action"] == "sleep" and events[-1]["at"] > time.time() - 1
    for _ in range(100):
        if done:
            break
        time.sleep(0.02)
    assert done == ["sleep"] and events[-1]["at"] == 0


def test_the_countdown_can_be_cancelled_and_stops_when_there_is_work_again():
    w, done, events, lines, _ = _countdown()
    w.start("shutdown", seconds=0.2)
    assert w.cancel() is True and w.cancel() is False
    time.sleep(0.3)
    assert done == [] and w.state()["at"] == 0 and events[-1]["at"] == 0

    w, done, events, lines, _ = _countdown(busy=True)
    w.start("shutdown", seconds=0.02)
    for _ in range(100):
        if any("work again" in t for t in lines):
            break
        time.sleep(0.02)
    assert done == [] and any("work again" in t for t in lines)


@pytest.mark.skipif(sys.platform == "win32", reason="systemctl is Linux")
def test_sleep_and_shut_down_use_systemctl(monkeypatch):
    monkeypatch.setattr(power.shutil, "which", lambda name: "/usr/bin/systemctl")
    assert power.command("sleep") == ["/usr/bin/systemctl", "suspend"]
    assert power.command("shutdown") == ["/usr/bin/systemctl", "poweroff"]
    monkeypatch.setattr(power, "_systemctl", lambda: None)
    assert "systemctl" in power.perform("sleep")  # says why, and does nothing
    assert power.perform("explode").startswith("There is no such action")


def test_a_notification_needs_no_quoting(monkeypatch, tmp_path):
    monkeypatch.setattr(desktop_notify.shutil, "which", lambda name: f"/usr/bin/{name}" if name == "busctl" else None)
    cmd = desktop_notify.command("Amberkit: done", "It's \"finished\" — 2 done.", None)
    assert cmd[:3] == ["/usr/bin/busctl", "--user", "call"] and "It's \"finished\" — 2 done." in cmd
    monkeypatch.setattr(desktop_notify.shutil, "which", lambda name: None)
    assert desktop_notify.command("a", "b", None) is None and desktop_notify.show("a", "b") is False


def test_old_job_folders_go_after_the_days_set(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir(), new.mkdir()
    five_days_ago = time.time() - 5 * 86400
    os.utime(old, (five_days_ago, five_days_ago))
    queue.cleanup_jobs_dir(tmp_path, keep_days=7)
    assert old.exists()
    queue.cleanup_jobs_dir(tmp_path, keep_days=3)
    assert not old.exists() and new.exists()
