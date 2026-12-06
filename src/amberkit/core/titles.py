"""Episode titles from an online service: TVMaze (no key) or TMDB (a free key of your own).

Both are off until turned on in Settings > Metadata (decision 31). Only what is typed into the
lookup (a show's name) and the TMDB key are sent; nothing about the files. Requests use the standard
library, UTF-8 throughout, with a generic client name.
"""
from __future__ import annotations

import json
import os
import re
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from . import paths

SERVICES = ("tvmaze", "tmdb")
USER_AGENT = "Amberkit (episode titles)"
TIMEOUT = 15


class TitleError(RuntimeError):
    """A lookup that could not be done, in words for the window."""


# ---------------------------------------------------------------- the TMDB key


def keys_file() -> Path:
    """Where service keys are kept: a file of their own beside the settings, never in the settings file,
    so sharing settings never shares a key."""
    return paths.config_dir() / "keys.toml"


def read_key(service: str) -> str:
    try:
        data = tomllib.loads(keys_file().read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return ""
    return str(data.get(service) or "").strip()


def write_key(service: str, key: str) -> None:
    """Keep (or with an empty ``key``, forget) a service's key. The file is readable by its owner only."""
    path = keys_file()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        data = {}
    key = key.strip()
    if key:
        data[service] = key
    else:
        data.pop(service, None)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "# Keys for online services (Settings > Metadata). Do not share this file.\n" + "".join(
        f"{name} = {json.dumps(value)}\n" for name, value in sorted(data.items()) if re.match(r"^[a-z]+$", name))
    partial = path.with_name(path.name + ".partial")
    partial.unlink(missing_ok=True)
    # Created readable by its owner only from the start (Windows keeps the user's folder private anyway).
    fd = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    partial.replace(path)


# ---------------------------------------------------------------- requests


def _get(url: str, headers: dict[str, str] | None = None) -> Any:
    """GET ``url`` and read its JSON. Errors become TitleError, in plain words."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json",
                                                   **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise TitleError("The service refused the key. Check the TMDB key in Settings > Metadata.") from None
        if exc.code == 404:
            raise TitleError("The service has no such show or season.") from None
        if exc.code == 429:
            raise TitleError("The service asked to slow down. Try again in a few seconds.") from None
        raise TitleError(f"The service answered with an error ({exc.code}). Try again later.") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise TitleError("Could not reach the service. Check the internet connection.") from None
    except ValueError:
        raise TitleError("The service sent something Amberkit could not read. Try again later.") from None


def _tmdb(path: str, key: str, **params: str) -> Any:
    if not key:
        raise TitleError("TMDB needs a key of your own (free from themoviedb.org). Add it in Settings > Metadata.")
    headers = {}
    # A long "read access token" goes in a header; a short API key goes in the address.
    if key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {key}"
    else:
        params["api_key"] = key
    return _get(f"https://api.themoviedb.org/3{path}?{urllib.parse.urlencode(params)}", headers)


def search(service: str, query: str, key: str = "") -> list[dict[str, Any]]:
    """Shows matching ``query``: [{"id", "name", "year", "seasons"?}], best match first."""
    query = " ".join(query.split())
    if not query:
        raise TitleError("Type the show's name to look it up.")
    if service == "tvmaze":
        found = _get(f"https://api.tvmaze.com/search/shows?{urllib.parse.urlencode({'q': query})}")
        out = []
        for hit in found if isinstance(found, list) else []:
            show = hit.get("show") if isinstance(hit, dict) else None
            if isinstance(show, dict) and show.get("id"):
                out.append({"id": str(show["id"]), "name": str(show.get("name") or ""),
                            "year": str(show.get("premiered") or "")[:4]})
        return out
    if service == "tmdb":
        found = _tmdb("/search/tv", key, query=query)
        results = found.get("results") if isinstance(found, dict) else None
        return [{"id": str(r["id"]), "name": str(r.get("name") or ""), "year": str(r.get("first_air_date") or "")[:4]}
                for r in results or [] if isinstance(r, dict) and r.get("id")]
    raise TitleError("Title lookup is off. Choose TVMaze or TMDB in Settings > Metadata.")


#: TMDB's kinds of episode group.
GROUP_KINDS = {1: "air date order", 2: "absolute order", 3: "DVD order", 4: "digital order", 5: "story arcs",
               6: "production order", 7: "TV order"}


def _check_show(show: str) -> None:
    if not re.fullmatch(r"\d{1,12}", str(show)):
        raise TitleError("Pick a show from the list first.")


def orders(service: str, show: str, key: str = "") -> dict[str, Any]:
    """The ways a show's episodes are numbered: the service's own seasons, and (TMDB) the episode groups
    people made, such as one with the seasons a long anime was broadcast in when TMDB lists it as a single
    season. {"seasons": [numbers], "groups": [{"id", "name", "kind", "seasons", "episodes"}]}."""
    _check_show(show)
    if service != "tmdb":
        return {"seasons": [], "groups": []}
    found = _tmdb(f"/tv/{show}", key)
    seasons = sorted(int(s["season_number"]) for s in found.get("seasons", []) if isinstance(s, dict)
                     and isinstance(s.get("season_number"), int)) if isinstance(found, dict) else []
    listed = _tmdb(f"/tv/{show}/episode_groups", key)
    groups = [{"id": str(g["id"]), "name": str(g.get("name") or ""), "kind": GROUP_KINDS.get(g.get("type"), ""),
               "seasons": int(g.get("group_count") or 0), "episodes": int(g.get("episode_count") or 0)}
              for g in (listed.get("results") or [] if isinstance(listed, dict) else [])
              if isinstance(g, dict) and re.fullmatch(r"[0-9a-f]{24}", str(g.get("id") or ""))]
    return {"seasons": seasons, "groups": groups}


def _group_season(group: dict[str, Any]) -> int:
    """The season number of one part of an episode group: "Season 3: Part 1" is 3, "Specials" 0, and
    anything else its place in the group."""
    name = str(group.get("name") or "")
    m = re.search(r"season\s*(\d+)", name, re.I)
    if m:
        return int(m.group(1))
    if re.search(r"special", name, re.I):
        return 0
    return int(group.get("order") or 0)


def episodes(service: str, show: str, seasons: list[int], key: str = "", group: str = "") -> list[dict[str, Any]]:
    """Episode titles of a show: [{"season", "episode", "title"}], for the seasons asked (every season when
    the list is empty, for TVMaze). With a TMDB episode ``group``, numbered as that group has them."""
    _check_show(show)
    wanted = {int(s) for s in seasons if int(s) >= 0}
    out: list[dict[str, Any]] = []
    if service == "tmdb" and group:
        if not re.fullmatch(r"[0-9a-f]{24}", group):
            raise TitleError("Pick an episode order from the list.")
        found = _tmdb(f"/tv/episode_group/{group}", key)
        parts = [p for p in (found.get("groups", []) if isinstance(found, dict) else []) if isinstance(p, dict)]
        parts.sort(key=lambda p: p.get("order") or 0)
        seen: dict[int, int] = {}
        for part in parts:
            season = _group_season(part)
            if wanted and season not in wanted:
                continue
            eps = sorted((e for e in part.get("episodes", []) if isinstance(e, dict)),
                         key=lambda e: e.get("order") if e.get("order") is not None else 0)
            offset = seen.get(season, 0)
            high = offset
            for i, ep in enumerate(eps):
                order = ep.get("order")
                num = offset + (int(order) if order is not None else i) + 1
                high = max(high, num)
                out.append({"season": season, "episode": num, "title": str(ep.get("name") or "")})
            seen[season] = high
        return out
    if service == "tvmaze":
        found = _get(f"https://api.tvmaze.com/shows/{show}/episodes?specials=1")
        for ep in found if isinstance(found, list) else []:
            if not isinstance(ep, dict) or ep.get("number") is None:
                continue
            season = int(ep.get("season") or 0)
            if not wanted or season in wanted:
                out.append({"season": season, "episode": int(ep["number"]), "title": str(ep.get("name") or "")})
        return out
    if service == "tmdb":
        for season in sorted(wanted or {1}):
            found = _tmdb(f"/tv/{show}/season/{season}", key)
            for ep in found.get("episodes", []) if isinstance(found, dict) else []:
                if isinstance(ep, dict) and ep.get("episode_number") is not None:
                    out.append({"season": season, "episode": int(ep["episode_number"]),
                                "title": str(ep.get("name") or "")})
        return out
    raise TitleError("Title lookup is off. Choose TVMaze or TMDB in Settings > Metadata.")
