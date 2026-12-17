import pytest
from fastapi.testclient import TestClient

from amberkit.core import paths, recipes
from amberkit.core.library_groups import GroupError, LibraryGroups, TABS
from amberkit.server.app import create_app


@pytest.mark.parametrize("tab", TABS)
def test_manual_order_membership_and_fold_survive_restart(tab):
    items = [{"id": key} for key in ("a", "b", "c")]
    store = LibraryGroups()
    store.observe(tab, items)

    def edit(action, **fields):
        return store.layout(tab, {"action": action, **fields})

    first = edit("create", name="Blu-Ray", item="a")[1]["id"]
    second = edit("create", name="Web Rip")[1]["id"]
    edit("reorder", group=first, anchor=second, after=False)
    edit("move", group=first, item="c")
    assert edit("move", group=first, item="b", anchor="a")[1]["items"] == ["c", "b", "a"]
    assert edit("move", group=first, item="c", anchor="b", after=True)[1]["items"] == ["b", "c", "a"]
    edit("collapse", group=first, collapsed=True)
    edit("rename", group=first, name="Blu-ray 版")
    store = LibraryGroups()
    store.observe(tab, items)
    loose, blu, web = store.layout(tab)
    assert loose["items"] == [] and web["id"] == second
    assert blu == {"id": first, "name": "Blu-ray 版", "collapsed": True, "items": ["b", "c", "a"]}
    store.observe(tab, items + [{"id": "delta"}])
    store.observe(tab, items + [{"id": "delta"}, {"id": "zeta"}])
    assert store.layout(tab)[0]["items"] == ["zeta", "delta"]
    loose, web = edit("remove", group=first)
    assert loose["items"] == ["b", "c", "a", "zeta", "delta"] and not loose["collapsed"]
    assert web["name"] == "Web Rip"


def test_defaults_do_not_override_custom_choices():
    built = [{"id": "crop", "builtin": True}, {"id": "resize", "builtin": True}]
    store = LibraryGroups()
    store.observe("filters", built)
    assert not store.layout("filters")[1]["collapsed"]
    store.observe("recipes", [*built, {"id": "mine"}])
    assert store.layout("recipes")[1]["collapsed"]
    store.layout("filters", {"action": "move", "item": "crop", "group": "ungrouped"})
    store.observe("filters", [*built, {"id": "mine"}])
    loose, builtin = store.layout("filters")
    assert loose["items"] == ["mine", "crop"] and builtin["items"] == ["resize"]
    assert store.layout("recipes")[1]["items"] == ["crop", "resize"]


def test_bad_edits_leave_layout_intact_and_a_bad_file_is_preserved():
    store = LibraryGroups()
    store.observe("models", [{"id": "m"}])
    layout = store.layout("models", {"action": "create", "name": "Films"})
    for change in [
        {"action": "create", "name": " films "}, {"action": "create", "name": "  "},
        {"action": "remove", "group": "ungrouped"}, {"action": "create", "name": "built-IN"},
        {"action": "rename", "group": "missing", "name": "Test"},
        {"action": "move", "item": "m", "group": layout[1]["id"], "anchor": "gone"},
        {"action": "create", "name": "New", "item": "gone"},
    ]:
        with pytest.raises(GroupError):
            store.layout("models", change)
        assert store.layout("models") == layout
    file = paths.data_dir() / "library-groups" / "models.toml"
    file.write_text("oops", encoding="utf-8")
    store.observe("models", [{"id": "new"}])
    with pytest.raises(GroupError, match="Could not read"):
        store.layout("models")
    assert file.read_text(encoding="utf-8") == "oops"


def test_api_grouping_never_changes_item_files_or_work_order(tmp_path):
    app = create_app("test", web_dir=tmp_path)
    client = TestClient(app, base_url="http://127.0.0.1:1", headers={"x-amberkit-token": "test"})
    url = "/api/library/groups/recipes"
    try:
        data = client.get("/api/bootstrap").json()
        order = data["project"]["recipes"]
        for tab in TABS:
            assert client.get(f"/api/library/groups/{tab}").json()[0]["id"] == "ungrouped"
        assert client.get("/api/library/groups/other").status_code == 400
        item = recipes.store.find(order[0]["id"])
        before = item.path.read_bytes()
        response = client.post(url, json={"action": "create", "name": "Other", "item": item.id})
        assert response.json()[1]["items"] == [item.id]
        assert client.post(url, json={"action": "create", "name": "OTHER"}).status_code == 400
        assert client.get("/api/recipes").json()["recipes"] == order
        assert item.path.read_bytes() == before
        for name in ("Alpha", "Zebra"):
            assert client.post("/api/recipes/save", json={"recipe": order[0]["recipe"], "name": name}).is_success
        assert client.get(url).json()[0]["items"] == ["zebra", "alpha"]
    finally:
        app.state.session.close()


def test_temporarily_unavailable_models_keep_their_place_but_deleted_ones_do_not():
    store = LibraryGroups()
    models = [{"id": "first"}, {"id": "second"}]
    store.observe("models", models)
    store.layout("models", {"action": "create", "name": "Favorites", "item": "second"})
    store.observe("models", [])
    assert store.layout("models")[1]["items"] == []
    store.observe("models", models)
    assert store.layout("models")[1]["items"] == ["second"]
    store.forget("models", "second")
    store.observe("models", models)
    assert store.layout("models")[0]["items"] == ["second", "first"]
