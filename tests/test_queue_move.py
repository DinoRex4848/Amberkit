"""Reordering waiting jobs must change what runs next, without restarting work."""
import threading

import pytest

from amberkit.core.queue import Job, Queue


@pytest.fixture
def paused():
    events = []
    queue = Queue(lambda: None, events.append)
    queue.pause(True)
    try:
        yield queue, events
    finally:
        queue.stop()


def ids(queue):
    return [job.id for job in queue.jobs()]


def test_reorder_only_waiting_slots(paused):
    queue, events = paused
    states = ["done", "running", "queued", "cancelled", "queued", "failed", "queued"]
    jobs = [Job(f"j{i}", "video", f"Episode {i}", state=state) for i, state in enumerate(states)]
    with queue._lock:
        queue._jobs = list(jobs)
    queue.move("j6", "j2")
    assert ids(queue) == ["j0", "j1", "j6", "j3", "j2", "j5", "j4"]
    assert events[-1] == {"type": "queue", "queue": queue.snapshot(), "paused": True}
    assert queue._next() is None
    queue.move("j6", "j4", after=True)
    assert all(a is b for a, b in zip(queue.jobs(), jobs, strict=True))
    assert [job.state for job in jobs] == states
    count = len(events)
    queue.move("j2", "j2")
    queue.move("j2", "j4")
    queue.move("j4", "j2", after=True)
    assert len(events) == count


def test_shared_engines_cannot_cross_their_users(paused):
    queue, _ = paused
    with queue._lock:
        queue._jobs = [
            Job("e1", "engine", "Engine 1"),
            Job("e2", "engine", "Engine 2"),
            Job("a", "video", "A", depends=["e1", "e2"]),
            Job("b", "benchmark", "Benchmark", depends=["e1"]),
            Job("c", "convert", "Convert"),
        ]
    original = queue.snapshot()
    assert original[2]["depends"] == ["e1", "e2"]
    for job, anchor, after in [("a", "e2", False), ("e2", "a", True), ("e1", "c", True), ("b", "e1", False)]:
        with pytest.raises(ValueError, match="engine"):
            queue.move(job, anchor, after)
        assert queue.snapshot() == original
    queue.move("b", "e1", after=True)
    queue.move("c", "e1")
    assert ids(queue) == ["c", "e1", "b", "e2", "a"]
    with pytest.raises(ValueError, match="engine"):
        queue.move("e1", "b", after=True)


def test_stale_moves_are_rejected_and_appended_jobs_survive(paused):
    queue, _ = paused
    with queue._lock:
        queue._jobs = [Job(key, "video", key) for key in "abcd"]
    queue.cancel("a")
    queue.remove("b")
    before = queue.snapshot()
    for job, anchor, error in [("a", "c", ValueError), ("c", "a", ValueError), ("b", "d", KeyError), ("d", "b", KeyError)]:
        with pytest.raises(error):
            queue.move(job, anchor)
        assert queue.snapshot() == before
    queue.add_encode_benchmark({"key": "test"}, "Encoder")
    queue.move("d", "c")
    assert ids(queue) == ["a", "d", "c", "j1"]


def test_running_worker_follows_new_order_after_pause_and_resume(paused, monkeypatch):
    queue, _ = paused
    started, release, finished = threading.Event(), threading.Event(), threading.Event()
    order = []

    def run(job):
        order.append(job.id)
        if job.id == "a":
            started.set()
            if not release.wait(5):
                raise TimeoutError("Test did not release the running job")
        job.state = "done"

    monkeypatch.setattr(queue, "_run_job", run)
    queue.on_finished = lambda summary: finished.set()
    with queue._lock:
        queue._jobs = [Job(key, "video", key) for key in "abcd"]
    queue.move("d", "b")
    queue.pause(False)
    try:
        assert started.wait(3)
        with pytest.raises(ValueError, match="still waiting"):
            queue.move("a", "b")
        with pytest.raises(ValueError, match="still waiting"):
            queue.move("c", "a")
        queue.move("b", "d")
        assert queue.job("a").state == "running" and not queue.paused
    finally:
        release.set()
    assert finished.wait(3)
    assert order == ["a", "b", "d", "c"]
