from amberkit.core import paths, themes


def test_builtin_themes_load_with_every_token():
    found, problems = themes.list_themes()
    assert problems == []
    ids = [t.id for t in found]
    assert ids[0] == "amber"  # default first
    assert "dino" in ids
    for theme in found:
        assert set(theme.tokens) == set(themes.ALL_TOKENS)


def test_user_theme_is_picked_up_and_bad_one_reported():
    folder = paths.user_themes_dir()
    folder.mkdir(parents=True)
    amber = (paths.builtin_data() / "themes" / "amber.toml").read_text(encoding="utf-8")
    (folder / "mine.toml").write_text(amber.replace('id = "amber"', 'id = "mine"').replace('name = "Amber"', 'name = "Mine"'),
                                      encoding="utf-8")
    (folder / "broken.toml").write_text('[theme]\nid = "broken"\n[tokens]\nbg = "#000"\n', encoding="utf-8")
    found, problems = themes.list_themes()
    assert "mine" in [t.id for t in found]
    assert not next(t for t in found if t.id == "mine").builtin
    assert len(problems) == 1 and "missing colour tokens" in problems[0]


def test_bad_colour_is_rejected(tmp_path):
    amber = (paths.builtin_data() / "themes" / "amber.toml").read_text(encoding="utf-8")
    bad = tmp_path / "bad.toml"
    bad.write_text(amber.replace('"#161616"', '"red"'), encoding="utf-8")
    try:
        themes.load_theme(bad)
    except themes.ThemeError as exc:
        assert "bg" in str(exc)
    else:
        raise AssertionError("expected ThemeError")


def test_create_copy_makes_unique_user_theme():
    first = themes.create_copy("amber")
    second = themes.create_copy("amber")
    assert (first.id, second.id) == ("amber-copy", "amber-copy-2")
    assert first.tokens == next(t for t in themes.list_themes()[0] if t.id == "amber").tokens
    assert not first.builtin
    assert (paths.user_themes_dir() / "amber-copy.toml").is_file()


def test_optional_token_has_a_default(tmp_path):
    amber = (paths.builtin_data() / "themes" / "amber.toml").read_text(encoding="utf-8")
    older = tmp_path / "older.toml"
    older.write_text("\n".join(l for l in amber.splitlines() if not l.startswith("shade")), encoding="utf-8")
    assert themes.load_theme(older).tokens["shade"] == themes.OPTIONAL_TOKENS["shade"]


def test_byte_order_mark_and_bad_encoding(tmp_path):
    amber = (paths.builtin_data() / "themes" / "amber.toml").read_text(encoding="utf-8")
    bom = tmp_path / "bom.toml"
    bom.write_text(amber, encoding="utf-8-sig")
    assert themes.load_theme(bom).id == "amber"
    utf16 = tmp_path / "utf16.toml"
    utf16.write_text(amber, encoding="utf-16")
    import pytest
    with pytest.raises(themes.ThemeError, match="UTF-8"):
        themes.load_theme(utf16)
    table = tmp_path / "table.toml"
    table.write_text("theme = 5\n", encoding="utf-8")
    with pytest.raises(themes.ThemeError, match="table"):
        themes.load_theme(table)


def test_create_copy_never_loops_on_long_ids():
    ids = []
    base = "amber"
    for _ in range(12):  # copies of copies until the id hits the length limit
        base = themes.create_copy(base).id
        ids.append(base)
    assert len(set(ids)) == len(ids) and all(len(i) <= 40 for i in ids)
    again = themes.create_copy(base)
    assert again.id not in ids


def test_create_copy_unknown_base():
    import pytest
    with pytest.raises(themes.ThemeError):
        themes.create_copy("nope")
