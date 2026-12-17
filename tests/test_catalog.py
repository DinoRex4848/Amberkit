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
license = "MIT"

[[model]]
id = "plain-http"
url = "http://example.org/x.onnx"
size = 10
sha256 = "%s"
license = "MIT"

[[model]]
id = "no-license"
url = "https://example.org/x.pth"
size = 10
sha256 = "%s"

[[model]]
id = "Bad Id!"
url = "https://example.org/x.onnx"
''' % ("a" * 64, "a" * 64, "a" * 64)
    found, problems = catalog.parse(text, "test")
    assert [e["id"] for e in found] == ["ok-model"] and found[0]["kind"] == "onnx"
    assert len(problems) == 3 and any("https" in p for p in problems) and any("license" in p for p in problems)
    assert catalog.parse("not = [toml", "broken")[1][0].startswith("broken could not be read")


@pytest.mark.parametrize("key", ["license", "licence"])
def test_catalog_accepts_both_license_spellings_and_checks_links(key):
    text = f'''
[[model]]
id = "example"
url = "https://example.org/model.onnx"
size = 5
sha256 = "{"a" * 64}"
{key} = "MIT"
{key}_url = "https://example.org/terms"
'''
    (entry,), problems = catalog.parse(text, "test")
    assert not problems and entry["licence"] == "MIT"
    assert entry["licence_url"] == "https://example.org/terms"
    assert catalog.manifest_extra(entry)["model"]["license_url"] == entry["licence_url"]
    (entry,), _ = catalog.parse(text.replace("https://example.org/terms", "http://example.org/terms"), "test")
    assert not entry["licence_url"]


def test_more_catalogs_are_read_and_ids_are_not_listed_twice():
    first = catalog.entries([])[0][0]
    more = f'''
[[model]]
id = "{first['id']}"
url = "https://example.org/dup.onnx"
size = 5
sha256 = "{"b" * 64}"
license = "MIT"

[[model]]
id = "extra-model"
url = "https://example.org/extra.safetensors"
size = 5
sha256 = "{"c" * 64}"
license = "CC-BY-4.0"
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

    monkeypatch.setattr(catalog, "_open", lambda request, timeout: Response(data))


def test_a_download_is_checked_against_the_catalog(tmp_path, monkeypatch):
    data = b"model bytes" * 1000
    _serve(monkeypatch, data)
    seen = []
    got = catalog.download(_entry(data), tmp_path, lambda done, total: seen.append(done), lambda: False)
    assert got == tmp_path / "m.onnx" and got.read_bytes() == data and seen[-1] == len(data)
    # A download that stops early says so, rather than blaming the catalog.
    _serve(monkeypatch, data[:100])
    with pytest.raises(catalog.CatalogError, match="stopped before the end"):
        catalog.download(_entry(data, name="p.onnx"), tmp_path, lambda *a: None, lambda: False)
    assert not list(tmp_path.glob("p.onnx*"))
    # A file that is not the one the catalog names is refused, and nothing is left behind.
    _serve(monkeypatch, b"something else" * 1000)
    with pytest.raises(catalog.CatalogError, match="checksum|larger"):
        catalog.download(_entry(data, name="n.onnx"), tmp_path, lambda *a: None, lambda: False)
    assert not list(tmp_path.glob("n.onnx*"))
    # Giving up leaves nothing either.
    _serve(monkeypatch, data)
    assert catalog.download(_entry(data, name="o.onnx"), tmp_path, lambda *a: None, lambda: True) is None
    assert not list(tmp_path.glob("o.onnx*"))


def test_a_downloaded_onnx_becomes_a_model_package_with_its_license(tmp_path, monkeypatch):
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
    assert manifest["model"]["license"] == "MIT" and manifest["model"]["author"] == "Me"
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


def test_a_catalog_cannot_name_files_or_break_the_list():
    sha = "a" * 64
    text = f'''
[[model]]
id = "sneaky"
url = 'https://host/a/..\\..\\..\\x\\evil.onnx'
size = 10
sha256 = "{sha}"
license = "MIT"

[[model]]
id = "con"
url = "https://host/con.onnx"
size = 10
sha256 = "{sha}"
license = "MIT"

[[model]]
id = "huge"
url = "https://host/h.onnx"
size = inf
sha256 = "{sha}"
license = "MIT"
'''
    found, problems = catalog.parse(text, "test")
    assert [e["id"] for e in found] == ["sneaky"] and found[0]["file"] == "sneaky.onnx"
    assert len(problems) == 2
    assert catalog.parse('format = "one"', "odd")[1] == ["odd has a format that is not a number."]
    found, problems = catalog.entries(["https://[::1", "https://bad\x00host/c.toml"])
    assert len(found) >= 7 and len(problems) == 2


def test_an_onnx_download_takes_the_catalogs_scale(tmp_path):
    onnx = pytest.importorskip("onnx")
    from onnx import TensorProto, helper

    from amberkit.core import models

    # A Resize upsampler: no DepthToSpace and open sizes, so the graph does not show its scale.
    inp = helper.make_tensor_value_info("input", TensorProto.FLOAT, [1, 3, "h", "w"])
    out = helper.make_tensor_value_info("output", TensorProto.FLOAT, [1, 3, "h2", "w2"])
    scales = helper.make_tensor("scales", TensorProto.FLOAT, [4], [1, 1, 2, 2])
    graph = helper.make_graph([helper.make_node("Resize", ["input", "", "scales"], ["output"])], "g", [inp], [out],
                              [scales])
    path = tmp_path / "resize.onnx"
    onnx.save(helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)]), str(path))
    with pytest.raises(models.ModelError, match="scale"):
        models.inspect(path)
    folder = tmp_path / "models"
    folder.mkdir()
    models.add_package(folder, path, "resize-2x", {}, scale=2)
    assert models.list_models(folder)[0][0].scale == 2


def test_a_download_is_refused_if_the_catalog_changed_since_its_license_was_shown(tmp_path):
    from amberkit.core.session import Session, SessionError
    from amberkit.core.settings import SettingsStore

    session = Session(SettingsStore())
    session.queue._stopping = True
    try:
        entry = catalog.entries([])[0][0]
        with pytest.raises(SessionError, match="has changed"):
            session.download_model(entry["id"], "b" * 64, entry["licence"])
        with pytest.raises(SessionError, match="has changed"):
            session.download_model(entry["id"], entry["sha256"], "MIT")
    finally:
        session.close()
