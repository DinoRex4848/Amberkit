"""The model catalog: reading catalogs, and downloading a model checked against its size and SHA-256.
The network is never touched: downloads are stood in for."""
import hashlib
import io
import tomllib
from pathlib import Path

import pytest

from amberkit.core import catalog, paths


def test_amberkits_catalog_is_valid():
    found, problems = catalog.entries([])
    assert problems == [] and len(found) >= 7
    for e in found:
        assert e["url"].startswith("https://") and len(e["sha256"]) == 64 and e["licence"] and e["size"] > 0
        assert e["kind"] in ("weights", "onnx") and e["scale"] in (1, 2, 4)
    assert len({e["id"] for e in found}) == len(found)


def test_bad_entries_are_left_out_saying_why():
    text = '''
[[model]]
id = "ok-model"
name = "OK"
url = "https://example.org/ok.onnx"
size = 10
sha256 = "%s"
licence = "MIT"

[[model]]
id = "plain-http"
url = "http://example.org/x.onnx"
size = 10
sha256 = "%s"
licence = "MIT"

[[model]]
id = "no-licence"
url = "https://example.org/x.pth"
size = 10
sha256 = "%s"

[[model]]
id = "Bad Id!"
url = "https://example.org/x.onnx"
''' % ("a" * 64, "a" * 64, "a" * 64)
    found, problems = catalog.parse(text, "test")
    assert [e["id"] for e in found] == ["ok-model"] and found[0]["kind"] == "onnx"
    assert len(problems) == 3 and any("https" in p for p in problems) and any("licence" in p for p in problems)
    assert catalog.parse("not = [toml", "broken")[1][0].startswith("broken could not be read")


def test_more_catalogs_are_read_and_ids_are_not_listed_twice():
    first = catalog.entries([])[0][0]
    more = f'''
[[model]]
id = "{first['id']}"
url = "https://example.org/dup.onnx"
size = 5
sha256 = "{"b" * 64}"
licence = "MIT"

[[model]]
id = "extra-model"
url = "https://example.org/extra.safetensors"
size = 5
sha256 = "{"c" * 64}"
licence = "CC-BY-4.0"
'''
    found, problems = catalog.entries(["https://mine.example/catalog.toml", "http://nope"], fetch=lambda url: more)
    ids = [e["id"] for e in found]
    assert ids.count(first["id"]) == 1 and "extra-model" in ids
    assert any("https" in p for p in problems)
    assert catalog.addresses("https://a/x.toml, https://b/y.toml\nhttps://c") == ["https://a/x.toml", "https://b/y.toml",
                                                                                   "https://c"]


def _entry(data: bytes, name="m.onnx", **kw):
    return {"id": "test-model", "name": "Test", "author": "Me", "scale": 2, "description": "", "licence": "MIT",
            "licence_url": "", "page": "", "url": f"https://example.org/{name}", "file": name,
            "kind": "onnx" if name.endswith(".onnx") else "weights", "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(), "catalog": "test", **kw}


def _serve(monkeypatch, data: bytes):
    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.close()

    monkeypatch.setattr(catalog.urllib.request, "urlopen", lambda request, timeout: Response(data))


def test_a_download_is_checked_against_the_catalog(tmp_path, monkeypatch):
    data = b"model bytes" * 1000
    _serve(monkeypatch, data)
    seen = []
    got = catalog.download(_entry(data), tmp_path, lambda done, total: seen.append(done), lambda: False)
    assert got == tmp_path / "m.onnx" and got.read_bytes() == data and seen[-1] == len(data)
    # A file that is not the one the catalog names is refused, and nothing is left behind.
    _serve(monkeypatch, b"something else" * 1000)
    with pytest.raises(catalog.CatalogError, match="checksum|larger"):
        catalog.download(_entry(data, name="n.onnx"), tmp_path, lambda *a: None, lambda: False)
    assert not list(tmp_path.glob("n.onnx*"))
    # Giving up leaves nothing either.
    _serve(monkeypatch, data)
    assert catalog.download(_entry(data, name="o.onnx"), tmp_path, lambda *a: None, lambda: True) is None
    assert not list(tmp_path.glob("o.onnx*"))


def test_a_downloaded_onnx_becomes_a_model_package_with_its_licence(tmp_path, monkeypatch):
    pytest.importorskip("onnx")
    from test_engines import tiny_model

    from amberkit.core import models, queue

    source = tmp_path / "tiny.onnx"
    tiny_model(source)
    data = source.read_bytes()
    _serve(monkeypatch, data)
    folder = tmp_path / "models"
    folder.mkdir()
    entry = _entry(data, name="tiny.onnx", id="tiny-test", name_override=None)
    entry.pop("name_override")
    ctx = queue.Context(settings={}, ffmpeg=Path("ffmpeg"), ffprobe=Path("ffprobe"), find_model=None,
                        engine_path=None, engine_cache=tmp_path, jobs_dir=tmp_path, models_folder=folder)
    q = queue.Queue(lambda: ctx, lambda e: None)
    q._stopping = True
    job = queue.Job(id="j1", kind="download", name="Download: Test", download=entry, state="running")
    q._run_download(job, ctx)
    assert job.state == "done"
    manifest = tomllib.loads((folder / "tiny-test" / "model.toml").read_text(encoding="utf-8"))
    assert manifest["model"]["licence"] == "MIT" and manifest["model"]["author"] == "Me"
    assert manifest["source"]["catalog"] == "tiny-test" and manifest["source"]["sha256"] == entry["sha256"]
    found, _ = models.list_models(folder)
    assert [m.id for m in found] == ["tiny-test"] and found[0].scale == 2
    assert catalog.installed(folder) == ({"tiny-test"}, {entry["sha256"]})
    assert not list((paths.cache_dir() / "downloads").glob("*"))  # the download is not kept twice


def test_a_multi_frame_model_is_refused_in_plain_words(tmp_path):
    onnx = pytest.importorskip("onnx")
    from onnx import TensorProto, helper

    from amberkit.core import models

    inp = helper.make_tensor_value_info("input", TensorProto.FLOAT, ["n", 15, "h", "w"])
    out = helper.make_tensor_value_info("output", TensorProto.FLOAT, ["n", 3, "h", "w"])
    w = helper.make_tensor("w", TensorProto.FLOAT, [3, 15, 1, 1], [0.0] * 45)
    graph = helper.make_graph([helper.make_node("Conv", ["input", "w"], ["output"])], "g", [inp], [out], [w])
    path = tmp_path / "temporal.onnx"
    onnx.save(helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)]), str(path))
    with pytest.raises(models.ModelError, match="5 frames at once"):
        models.inspect(path)
