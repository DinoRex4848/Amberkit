"""Episode titles from TVMaze or TMDB (opt-in). The network is never touched: answers are stood in."""
import os
import sys

import pytest

from amberkit.core import titles


@pytest.fixture
def answers(monkeypatch):
    """Stand in for the network: ``answers[url_start] = json``; the URLs asked for are kept in ``asked``."""
    table: dict = {}
    asked: list = []

    def fake(url, headers=None):
        asked.append((url, headers or {}))
        for start, value in table.items():
            if url.startswith(start):
                if isinstance(value, Exception):
                    raise value
                return value
        raise AssertionError(f"unexpected request {url}")

    monkeypatch.setattr(titles, "_get", fake)
    table["__asked__"] = asked
    return table


def test_tvmaze_search_and_episodes(answers):
    answers["https://api.tvmaze.com/search/shows"] = [
        {"score": 0.9, "show": {"id": 41164, "name": "Jujutsu Kaisen", "premiered": "2020-10-03"}}, {"bad": 1}]
    answers["https://api.tvmaze.com/shows/41164/episodes"] = [
        {"season": 1, "number": 1, "name": "Ryomen Sukuna"}, {"season": 1, "number": 2, "name": "For Myself"},
        {"season": 2, "number": 1, "name": "Hidden Inventory"}, {"season": 0, "number": None, "name": "Special"}]
    assert titles.search("tvmaze", "  jujutsu   kaisen ") == [{"id": "41164", "name": "Jujutsu Kaisen", "year": "2020"}]
    assert "q=jujutsu+kaisen" in answers["__asked__"][0][0]
    eps = titles.episodes("tvmaze", "41164", [1])
    assert eps == [{"season": 1, "episode": 1, "title": "Ryomen Sukuna"}, {"season": 1, "episode": 2, "title": "For Myself"}]


def test_tmdb_uses_the_key_and_asks_per_season(answers):
    answers["https://api.themoviedb.org/3/search/tv"] = {"results": [{"id": 95479, "name": "Jujutsu Kaisen",
                                                                       "first_air_date": "2020-10-03"}]}
    answers["https://api.themoviedb.org/3/tv/95479/season/2"] = {"episodes": [{"episode_number": 1, "name": "Hidden Inventory"}]}
    assert titles.search("tmdb", "Jujutsu Kaisen", "abc123")[0]["id"] == "95479"
    assert "api_key=abc123" in answers["__asked__"][-1][0]
    assert titles.episodes("tmdb", "95479", [2], "eyJlong.token")[0]["title"] == "Hidden Inventory"
    url, headers = answers["__asked__"][-1]
    assert "api_key" not in url and headers["Authorization"] == "Bearer eyJlong.token"
    with pytest.raises(titles.TitleError, match="needs a key"):
        titles.search("tmdb", "x", "")


def test_tmdb_episode_groups_number_episodes_their_own_way(answers):
    """A long anime TMDB lists as one season, with its broadcast seasons in an episode group."""
    answers["https://api.themoviedb.org/3/tv/95479/episode_groups"] = {"results": [
        {"id": "64a3fc4fe9da6900ae2fa807", "type": 6, "name": "Seasons", "group_count": 4, "episode_count": 64},
        {"id": "../bad", "type": 6, "name": "x"}]}
    answers["https://api.themoviedb.org/3/tv/95479"] = {"seasons": [{"season_number": 0}, {"season_number": 1}]}
    answers["https://api.themoviedb.org/3/tv/episode_group/64a3fc4fe9da6900ae2fa807"] = {"groups": [
        {"order": 0, "name": "Specials", "episodes": [{"order": 0, "name": "New Year's Special"}]},
        {"order": 3, "name": "Season 3: Part 1", "episodes": [{"order": 1, "name": "One More Time"},
                                                              {"order": 0, "name": "Execution"}]},
        {"order": 4, "name": "Season 3: Part 2", "episodes": [{"order": None, "name": "Part 2 Ep 1"},
                                                              {"order": 1, "name": "Part 2 Ep 2"}]}]}
    found = titles.orders("tmdb", "95479", "abc")
    assert found["seasons"] == [0, 1]
    assert found["groups"] == [{"id": "64a3fc4fe9da6900ae2fa807", "name": "Seasons", "kind": "production order",
                                "seasons": 4, "episodes": 64}]
    eps = titles.episodes("tmdb", "95479", [3], "abc", "64a3fc4fe9da6900ae2fa807")
    assert eps == [
        {"season": 3, "episode": 1, "title": "Execution"},
        {"season": 3, "episode": 2, "title": "One More Time"},
        {"season": 3, "episode": 3, "title": "Part 2 Ep 1"},
        {"season": 3, "episode": 4, "title": "Part 2 Ep 2"},
    ]
    with pytest.raises(titles.TitleError, match="episode order"):
        titles.episodes("tmdb", "95479", [3], "abc", "../x")
    assert titles.orders("tvmaze", "41164") == {"seasons": [], "groups": []}


def test_lookup_problems_are_plain(answers):
    with pytest.raises(titles.TitleError, match="Type the show"):
        titles.search("tvmaze", "   ")
    with pytest.raises(titles.TitleError, match="is off"):
        titles.search("none", "x")
    with pytest.raises(titles.TitleError, match="Pick a show"):
        titles.episodes("tvmaze", "../etc", [])


def test_http_errors_become_plain_words(monkeypatch):
    import urllib.error

    def refuse(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 401, "no", {}, None)

    monkeypatch.setattr(titles.urllib.request, "urlopen", refuse)
    with pytest.raises(titles.TitleError, match="refused the key"):
        titles.search("tmdb", "x", "bad")

    def offline(request, timeout):
        raise urllib.error.URLError("down")

    monkeypatch.setattr(titles.urllib.request, "urlopen", offline)
    with pytest.raises(titles.TitleError, match="Could not reach"):
        titles.search("tvmaze", "x")


def test_the_key_has_a_file_of_its_own(tmp_path, monkeypatch):
    monkeypatch.setattr(titles.paths, "config_dir", lambda: tmp_path)
    assert titles.read_key("tmdb") == ""
    titles.write_key("tmdb", "  secret  ")
    assert titles.read_key("tmdb") == "secret"
    assert "secret" in (tmp_path / "keys.toml").read_text(encoding="utf-8")
    if sys.platform != "win32":
        assert oct(os.stat(tmp_path / "keys.toml").st_mode & 0o777) == "0o600"
    titles.write_key("tmdb", "")
    assert titles.read_key("tmdb") == ""


def test_lookup_needs_a_service_chosen(tmp_path):
    from amberkit.core.session import Session, SessionError
    from amberkit.core.settings import SettingsStore

    session = Session(SettingsStore())
    session.queue._stopping = True
    try:
        with pytest.raises(SessionError, match="Title lookup is off"):
            session.title_search("Jujutsu Kaisen")
    finally:
        session.close()
