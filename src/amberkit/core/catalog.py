"""The model catalog: models that can be downloaded when the user asks (decisions 11 and the milestone 5 plan).

Amberkit carries a catalog (``data/catalog.toml``); more catalogs, in the same format, can be added in
Settings > Models & engines > Catalog addresses. Nothing in a catalog ships with Amberkit: a model downloads
from its author's own release when asked for, with its license shown first, and is checked against the size
and SHA-256 the catalog gives before anything is done with it. Weights are then converted to ONNX; an
.onnx file becomes a model package as it is. Either way the package's model.toml records where it came from,
its author and its license.
"""
from __future__ import annotations

import hashlib
import http.client
import re
import tomllib
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from . import paths

FORMAT = 1
USER_AGENT = "Amberkit (model catalog)"
#: Catalog files are small; anything larger is not one.
CATALOG_LIMIT = 1 << 20
#: Ids become folder and file names: no trailing dot, and none of the names Windows keeps for devices.
_ID = re.compile(r"^[a-z0-9](?:[a-z0-9._-]{0,78}[a-z0-9_-])?$")
_RESERVED = re.compile(r"^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\.|$)")
_SHA = re.compile(r"^[0-9a-f]{64}$")
WEIGHTS = (".pth", ".pt", ".safetensors", ".ckpt")


class CatalogError(RuntimeError):
    """A catalog or download problem, in words for the window."""


def _entry(raw: Any, where: str) -> dict[str, Any] | str:
    """A checked catalog entry, or why it was left out."""
    if not isinstance(raw, dict):
        return f"{where}: an entry is not a table"
    mid = str(raw.get("id") or "")
    if not _ID.match(mid) or _RESERVED.match(mid):
        return f"{where}: {mid or 'an entry'} has no usable id (lower-case letters, digits, . _ -)"
    url = str(raw.get("url") or "")
    if not url.startswith("https://"):
        return f"{where}: {mid} must download over https"
    last = url.split("?")[0].split("#")[0].rsplit("/", 1)[-1].lower()
    ext = next((e for e in (".onnx", *WEIGHTS) if last.endswith(e)), "")
    if not ext:
        return f"{where}: {mid} is neither an .onnx file nor model weights"
    kind = "onnx" if ext == ".onnx" else "weights"
    # The downloaded file is named after the id (already checked), never after the address.
    name = mid + ext
    sha = str(raw.get("sha256") or "").lower()
    if not _SHA.match(sha):
        return f"{where}: {mid} has no SHA-256 to check the download against"
    try:
        size = int(raw.get("size") or 0)
        scale = int(raw.get("scale") or 0)
    except (TypeError, ValueError, OverflowError):
        return f"{where}: {mid} has a size or scale that is not a number"
    if size <= 0:
        return f"{where}: {mid} has no size"
    if scale not in (0, 1, 2, 3, 4, 8):
        return f"{where}: {mid} has a scale Amberkit cannot use ({scale})"
    license_name = str(raw.get("license") or raw.get("licence") or "").strip()
    if not license_name:
        return f"{where}: {mid} is missing a license"

    def text(key: str, limit: int = 500) -> str:
        return " ".join(str(raw.get(key) or "").split())[:limit]

    # Keep the existing API keys for clients that read catalog entries.
    links = {"licence_url": str(raw.get("license_url") or raw.get("licence_url") or ""),
             "page": str(raw.get("page") or "")}
    return {"id": mid, "name": text("name", 120) or mid, "author": text("author", 120), "scale": scale,
            "description": text("description"), "licence": license_name[:120],
            **{k: v if v.startswith("https://") else "" for k, v in links.items()},
            "url": url, "file": name, "kind": kind, "size": size, "sha256": sha, "catalog": where}


def parse(text: str, where: str) -> tuple[list[dict[str, Any]], list[str]]:
    """The entries of a catalog file, and problems with it (each bad entry is left out, saying why)."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        return [], [f"{where} could not be read: {exc}"]
    try:
        newer = int(data.get("format", FORMAT) or FORMAT) > FORMAT
    except (TypeError, ValueError, OverflowError):
        return [], [f"{where} has a format that is not a number."]
    if newer:
        return [], [f"{where} was written for a newer Amberkit."]
    out, problems = [], []
    for raw in data.get("model", []) if isinstance(data.get("model"), list) else []:
        got = _entry(raw, where)
        (problems.append if isinstance(got, str) else out.append)(got)
    return out, problems


def _fetch(url: str) -> str:
    if not url.startswith("https://"):
        raise CatalogError(f"{url}: catalog addresses must start with https://")
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with _open(request, timeout=15) as response:
            data = response.read(CATALOG_LIMIT + 1)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, http.client.HTTPException) as exc:
        raise CatalogError(f"{url} could not be read ({getattr(exc, 'reason', exc)}).") from None
    if len(data) > CATALOG_LIMIT:
        raise CatalogError(f"{url} is too large to be a catalog.")
    return data.decode("utf-8", errors="replace")


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    """Follows redirects only to https addresses (catalog files have no checksum to protect them)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        if not newurl.startswith("https://"):
            raise urllib.error.URLError(f"it redirects to an address that is not https ({newurl.split('?')[0]})")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(request: urllib.request.Request, timeout: float):  # noqa: ANN202
    return urllib.request.build_opener(_HttpsOnly()).open(request, timeout=timeout)


def entries(addresses: list[str], fetch: Callable[[str], str] = _fetch) -> tuple[list[dict[str, Any]], list[str]]:
    """Every catalog's entries, Amberkit's own first; an id seen before is not listed again."""
    own = (paths.builtin_data() / "catalog.toml").read_text(encoding="utf-8")
    found, problems = parse(own, "Amberkit's catalog")
    for url in addresses:
        if not url.startswith("https://"):
            problems.append(f"{url}: catalog addresses must start with https://")
            continue
        try:
            more, why = parse(fetch(url), url)
        except CatalogError as exc:
            problems.append(str(exc))
            continue
        found += more
        problems += why
    seen: set[str] = set()
    unique = []
    for e in found:
        if e["id"] not in seen:
            seen.add(e["id"])
            unique.append(e)
    return unique, problems


def addresses(text: Any) -> list[str]:
    """The catalog addresses from the setting, separated by spaces, commas or lines."""
    return [part for part in re.split(r"[\s,]+", str(text or "")) if part][:20]


def installed(models_folder: Path) -> tuple[set[str], set[str]]:
    """Catalog ids and source checksums of the model packages in the folder, to tell what is installed."""
    ids, sums = set(), set()
    for manifest in models_folder.glob("*/model.toml") if models_folder.is_dir() else []:
        try:
            data = tomllib.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
            continue
        source = data.get("source") if isinstance(data.get("source"), dict) else {}
        if source.get("catalog"):
            ids.add(str(source["catalog"]))
        if source.get("sha256"):
            sums.add(str(source["sha256"]).lower())
    return ids, sums


def download(entry: dict[str, Any], folder: Path, progress: Callable[[int, int], None],
             stop: Callable[[], bool]) -> Path | None:
    """Download ``entry``'s file into ``folder`` and check it against the catalog's size and SHA-256.
    ``progress(done, total)`` is told as it goes; ``stop()`` true gives up (None is returned). Writes
    ``.partial`` first; a file that does not match is removed and refused."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / entry["file"]
    partial = target.with_name(target.name + ".partial")
    request = urllib.request.Request(entry["url"], headers={"User-Agent": USER_AGENT})
    h = hashlib.sha256()
    done = 0
    try:
        with _open(request, timeout=30) as response, open(partial, "wb") as out:
            while True:
                if stop():
                    out.close()
                    partial.unlink(missing_ok=True)
                    return None
                chunk = response.read(1 << 20)
                if not chunk:
                    break
                done += len(chunk)
                if done > entry["size"]:
                    raise CatalogError(f"{entry['name']} is larger than the catalog says. It was not kept.")
                h.update(chunk)
                out.write(chunk)
                progress(done, entry["size"])
    except urllib.error.HTTPError as exc:
        partial.unlink(missing_ok=True)
        raise CatalogError(f"{entry['name']} could not be downloaded: its address answered {exc.code} "
                           f"({exc.reason}). The file may have moved; the catalog needs updating.") from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, http.client.HTTPException) as exc:
        partial.unlink(missing_ok=True)
        raise CatalogError(f"{entry['name']} could not be downloaded ({getattr(exc, 'reason', exc)}). Check the "
                           "internet connection and try again.") from None
    except CatalogError:
        partial.unlink(missing_ok=True)
        raise
    if done < entry["size"]:
        partial.unlink(missing_ok=True)
        raise CatalogError(f"The download of {entry['name']} stopped before the end. Check the internet connection "
                           "and try again.")
    if h.hexdigest() != entry["sha256"]:
        partial.unlink(missing_ok=True)
        raise CatalogError(f"{entry['name']} did not match the catalog's checksum, so it was not used. The file "
                           "may have changed at its source; the catalog needs updating.")
    partial.replace(target)
    return target


def manifest_extra(entry: dict[str, Any]) -> dict[str, Any]:
    """What a downloaded model's model.toml records about it: who made it, its license, and where it came
    from."""
    return {
        "model": {k: v for k, v in (("name", entry["name"]), ("author", entry["author"]),
                                    ("description", entry["description"]), ("license", entry["licence"]),
                                    ("license_url", entry["licence_url"]), ("page", entry["page"])) if v},
        "source": {"catalog": entry["id"], "url": entry["url"], "sha256": entry["sha256"]},
    }
