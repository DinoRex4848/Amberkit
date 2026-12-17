import json

import pytest

from amberkit.core import engines, models

onnx = pytest.importorskip("onnx")


def tiny_model(path):
    """A 2× ONNX model: one convolution to 12 channels, then DepthToSpace."""
    from onnx import TensorProto, helper, numpy_helper
    import numpy as np

    w = numpy_helper.from_array(np.zeros((12, 3, 3, 3), np.float32), "w")
    graph = helper.make_graph(
        [helper.make_node("Conv", ["input", "w"], ["c"], pads=[1, 1, 1, 1]),
         helper.make_node("DepthToSpace", ["c"], ["output"], blocksize=2)],
        "tiny",
        [helper.make_tensor_value_info("input", TensorProto.FLOAT, [1, 3, "h", "w"])],
        [helper.make_tensor_value_info("output", TensorProto.FLOAT, [1, 3, "h2", "w2"])],
        [w],
    )
    onnx.save(helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)]), str(path))


def test_engines_are_listed_with_their_model(tmp_path):
    folder = tmp_path / "models"
    folder.mkdir()
    tiny_model(folder / "tiny.onnx")
    model = models.list_models(folder)[0][0]
    cache = tmp_path / "engines"
    cache.mkdir()
    digest = models.file_hash(model.path)
    for name, size, keep in (("a", (1920, 1080), True), ("b", (1280, 720), False)):
        (cache / f"{name}.json").write_text(json.dumps({"model_sha256": digest, "width": size[0], "height": size[1],
                                                        "precision": "fp16", "gpu": "GPU"}), encoding="utf-8")
        if keep:
            (cache / f"{name}.engine").write_bytes(b"x")
    built = engines.list_built(cache)
    # Only engines whose file exists count; the leftover .json without an engine is ignored.
    assert [(e["width"], e["height"]) for e in built] == [(1920, 1080)]
    assert model.scale == 2


def _session_with_model(tmp_path):
    from amberkit.core.session import Session
    from amberkit.core.settings import SettingsStore

    session = Session(SettingsStore())
    session.queue._stopping = True
    folder = session.models_folder()
    package = folder / "tiny"
    package.mkdir(parents=True)
    tiny_model(package / "model.onnx")
    (package / "model.toml").write_text('[model]\nname = "Tiny"\nscale = 2\nauthor = "Me"\nlicense = "MIT"\n',
                                        encoding="utf-8")
    model = models.list_models(folder)[0][0]
    cache = session.engine_cache()
    cache.mkdir(parents=True, exist_ok=True)
    digest = models.file_hash(model.path)
    for name, other in (("mine", False), ("other", True)):
        (cache / f"{name}.engine").write_bytes(b"x" * 1000)
        (cache / f"{name}.json").write_text(json.dumps({"model_sha256": "zz" if other else digest, "width": 64,
                                                        "height": 64, "precision": "fp16", "gpu": "G",
                                                        "benchmark_fps": 12.5}), encoding="utf-8")
    return session, model, cache


def test_a_models_engines_can_be_deleted_and_the_cache_cleared(tmp_path):
    session, model, cache = _session_with_model(tmp_path)
    try:
        listed = session.list_models()["models"][0]
        assert listed["author"] == "Me" and listed["licence"] == "MIT" and listed["engines"][0]["fps"] == 12.5
        assert session.engine_cache_size()["engines"] == 2
        assert session.delete_engines(model.id)["removed"] == 1
        assert not (cache / "mine.engine").exists() and (cache / "other.engine").exists()
        (cache / "timing_x.cache").write_bytes(b"t")
        assert session.clear_engines()["removed"] == 1
        assert not list(cache.glob("*"))
    finally:
        session.close()


def test_a_model_is_deleted_with_its_engines_unless_a_job_needs_it(tmp_path):
    from amberkit.core import pipeline
    from amberkit.core.session import SessionError

    session, model, cache = _session_with_model(tmp_path)
    try:
        session.queue.add_engine(pipeline.EngineNeed(model, 64, 64, "fp16"))
        with pytest.raises(SessionError, match="in the queue"):
            session.delete_model(model.id)
        session.queue._jobs.clear()
        out = session.delete_model(model.id)
        assert out["deleted"] == "Tiny" and out["models"] == []
        assert not (session.models_folder() / "tiny").exists()
        assert not (cache / "mine.engine").exists() and (cache / "other.engine").exists()
    finally:
        session.close()


def test_a_benchmark_builds_its_engine_first(tmp_path):
    session, model, cache = _session_with_model(tmp_path)
    try:
        session.engine_path = lambda *a: None  # not built
        session.benchmark(model.id, 640, 360)
        jobs = session.queue.jobs()
        assert [j.kind for j in jobs] == ["engine", "benchmark"] and jobs[1].depends == [jobs[0].id]
    finally:
        session.close()


def test_a_dynamic_engine_can_be_asked_for_and_is_used_whatever_the_setting(tmp_path):
    session, model, cache = _session_with_model(tmp_path)
    try:
        session._gpu = ("G", "10")
        assert session.settings().get("models.engine_shape") == "static"
        # None built: a dynamic engine is queued when asked for, a static one otherwise.
        assert session.build_engine(model.id, 1920, 1080, dynamic=True)["queued"]
        assert session.build_engine(model.id, 1920, 1080)["queued"]
        needs = [j.need for j in session.queue.jobs()]
        assert [n.dynamic for n in needs] == [True, False]
        assert [j.name for j in session.queue.jobs()][0].endswith("dynamic")
        # Once built, it serves any size it takes, with the setting on Static.
        digest = models.file_hash(model.path)
        key = engines.EngineKey(digest, 1920, 1088, "fp16", "G", "10", True)
        (cache / key.filename).write_bytes(b"x")
        (cache / key.filename).with_suffix(".json").write_text(json.dumps(
            {"model_sha256": digest, "width": 1920, "height": 1088, "precision": "fp16", "gpu": "G",
             "tensorrt": "10", "dynamic": True}), encoding="utf-8")
        assert session.engine_path(model, 1280, 720, "fp16") == cache / key.filename
        listed = session.list_models()["models"][0]["engines"]
        assert [e["usable"] for e in listed if e["dynamic"]] == [True]
        assert not session.build_engine(model.id, 1280, 720, dynamic=True)["queued"]
        # A static engine of exactly the size is still preferred.
        exact = engines.EngineKey(digest, 1280, 720, "fp16", "G", "10")
        (cache / exact.filename).write_bytes(b"x")
        assert session.engine_path(model, 1280, 720, "fp16") == cache / exact.filename
    finally:
        session.close()


@pytest.mark.parametrize("key", ["license", "licence"])
def test_a_models_details_carry_its_links_and_file(tmp_path, key):
    folder = tmp_path / "models" / "m"
    folder.mkdir(parents=True)
    tiny_model(folder / "model.onnx")
    (folder / "model.toml").write_text(
        f'[model]\nname = "M"\nscale = 2\n{key} = "MIT"\n{key}_url = "https://example.org/l"\n'
        'page = "http://plain.example"\n'
        '[source]\nurl = "https://example.org/m.pth"\n', encoding="utf-8")
    d = models.list_models(tmp_path / "models")[0][0].to_dict()
    assert d["licence"] == "MIT"
    assert d["licence_url"] == "https://example.org/l" and d["page"] == "" and d["source_url"].endswith("m.pth")
    assert d["path"] == str(folder / "model.onnx")


def test_clearing_waits_for_any_waiting_job_that_uses_a_model(tmp_path):
    from amberkit.core import queue
    from amberkit.core.session import SessionError

    session, model, cache = _session_with_model(tmp_path)
    try:
        recipe = {"video": {"layers": [{"type": "model", "model": "other-model", "enabled": True}]}}
        session.queue._jobs.append(queue.Job(id="v1", kind="video", name="Episode 1", recipe=recipe))
        with pytest.raises(SessionError, match="Episode 1"):
            session.clear_engines()
        session.delete_engines(model.id)  # a job using another model does not stop this one's
        session.queue._jobs.clear()
        session.clear_engines()
    finally:
        session.close()


def test_a_file_that_cannot_be_removed_stops_a_delete_in_words(tmp_path, monkeypatch):
    from amberkit.core.session import SessionError

    session, model, cache = _session_with_model(tmp_path)
    try:
        package = session.models_folder() / "tiny"

        def locked(self, target):
            raise PermissionError(13, "The process cannot access the file", str(self / "model.onnx"))

        # A context of its own: undoing the test's monkeypatch would also undo its scratch Amberkit home.
        with monkeypatch.context() as patch:
            patch.setattr(type(package), "rename", locked)
            with pytest.raises(SessionError, match="model.onnx could not be removed"):
                session.delete_model(model.id)
        assert (package / "model.toml").is_file() and (cache / "mine.engine").exists()  # nothing half-deleted
        assert session.delete_model(model.id)["models"] == []
        assert not list(session.models_folder().glob(".*"))
    finally:
        session.close()


def test_build_a_dynamic_engine_is_not_fooled_by_a_static_one(tmp_path):
    session, model, cache = _session_with_model(tmp_path)
    try:
        session._gpu = ("G", "10")
        digest = models.file_hash(model.path)
        for key in (engines.EngineKey(digest, 1920, 1080, "fp16", "G", "10"),
                    engines.EngineKey(digest, 1920, 1088, "fp16", "G", "10", True)):
            (cache / key.filename).write_bytes(b"x")
            (cache / key.filename).with_suffix(".json").write_text(json.dumps(
                {"model_sha256": digest, "width": key.width, "height": key.height, "precision": "fp16",
                 "gpu": "G", "tensorrt": "10", "dynamic": key.dynamic}), encoding="utf-8")
        assert not session.build_engine(model.id, 1920, 1080, dynamic=True)["queued"]
        # And the queue, given such a build anyway, finds it built.
        from amberkit.core import pipeline
        session.queue.add_engine(pipeline.EngineNeed(model, 1920, 1080, "fp16", dynamic=True))
        job = session.queue.jobs()[0]
        session.queue._run_engine(job, session.context())
        assert job.detail == "Already built"
    finally:
        session.close()


def test_a_benchmark_is_not_queued_twice(tmp_path):
    session, model, cache = _session_with_model(tmp_path)
    try:
        session.engine_path = lambda *a: None
        session.benchmark(model.id, 640, 360)
        session.benchmark(model.id, 640, 360)
        assert [j.kind for j in session.queue.jobs()] == ["engine", "benchmark"]
    finally:
        session.close()
