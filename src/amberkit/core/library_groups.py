"""Per-tab Library organization. Item IDs refer to files, never move or modify them."""
from __future__ import annotations

import threading
import tomllib
import uuid
from collections.abc import Callable
from pathlib import Path

import tomli_w

from . import paths

TABS = ("recipes", "filters", "profiles", "models")
DEFAULTS = {"ungrouped": "Ungrouped", "builtin": "Built-in"}


class GroupError(ValueError):
    pass


def _group(key: str, name: str) -> dict:
    return {"id": key, "name": name, "items": [], "collapsed": False}


def _read(path: Path) -> list[dict]:
    try:
        groups = tomllib.loads(path.read_text(encoding="utf-8-sig"))["groups"]
        if not isinstance(groups, list) or not groups or groups[0]["id"] != "ungrouped":
            raise ValueError
        seen = set()
        items = set()
        for g in groups:
            if (not isinstance(g["id"], str) or not g["id"] or g["id"] in seen
                    or not isinstance(g["name"], str) or not g["name"].strip()
                    or not isinstance(g["collapsed"], bool) or not isinstance(g["items"], list)
                    or not all(isinstance(i, str) for i in g["items"])):
                raise ValueError
            seen.add(g["id"])
            for item in g["items"]:
                if item in items:
                    raise ValueError
                items.add(item)
        return groups
    except FileNotFoundError:
        return [_group("ungrouped", DEFAULTS["ungrouped"])]
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        raise GroupError(f"Could not read {path.name} in the library-groups folder. "
                         "Check the file or move it aside to start with the default groups.") from exc


def _sync(groups: list[dict], entries: dict[str, bool]) -> None:
    """Preserve manual order. Only previously unseen IDs go to the front of their default group."""
    # A temporarily unreadable file (or a disconnected models drive) keeps its place.
    known = {item for g in groups for item in g["items"]}
    own = [key for key, built in entries.items() if not built and key not in known]
    builtins = [key for key, built in entries.items() if built and key not in known]
    if own:
        groups[0]["items"][:0] = own
        groups[0]["collapsed"] = False
    if builtins:
        default = next((g for g in groups if g["id"] == "builtin"), None)
        if default is None:
            default = _group("builtin", DEFAULTS["builtin"])
            default["collapsed"] = bool(own)
            groups.append(default)
        default["items"][:0] = builtins


def _change(groups: list[dict], change: dict) -> None:
    def find(key: str) -> dict:
        for g in groups:
            if g["id"] == key:
                return g
        raise GroupError("That group is no longer in this tab. Reopen the Library.")

    def move(item: str, target: dict) -> None:
        source = next((g for g in groups if item in g["items"]), None)
        if source is None:
            raise GroupError("That item is no longer in this tab. Reopen the Library.")
        anchor = change.get("anchor")
        if anchor == item:
            return
        source["items"].remove(item)
        ids = target["items"]
        if anchor is not None and anchor not in ids:
            raise GroupError("The item you dropped onto moved. Try again.")
        index = ids.index(anchor) + bool(change.get("after")) if anchor is not None else 0
        ids.insert(index, item)

    action = change.get("action")
    if action in ("create", "rename"):
        name = change.get("name")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
            raise GroupError("Give the group a name with 1 to 80 characters.")
        name = name.strip()
        if name.casefold() in {n.casefold() for n in DEFAULTS.values()} or any(
                g["name"].casefold() == name.casefold() and (action == "create" or g["id"] != change.get("group"))
                for g in groups):
            raise GroupError("That group name is already in use. Choose another name.")
        if action == "create":
            new = _group(uuid.uuid4().hex, name)
            groups.insert(1, new)
            if "item" in change:
                move(change["item"], new)
            return

    group = find(change.get("group"))
    if action == "collapse" and isinstance(change.get("collapsed"), bool):
        group["collapsed"] = change["collapsed"]
    elif action == "move":
        move(change.get("item"), group)
    elif action == "reorder":
        anchor = find(change.get("anchor"))
        if "ungrouped" in (group["id"], anchor["id"]):
            raise GroupError("Ungrouped stays at the top.")
        if group != anchor:
            groups.remove(group)
            groups.insert(groups.index(anchor) + bool(change.get("after")), group)
    elif group["id"] in DEFAULTS:
        raise GroupError("The default groups cannot be renamed or removed.")
    elif action == "rename":
        group["name"] = name
    elif action == "remove":
        groups.remove(group)
        if group["items"]:
            groups[0]["items"][:0] = group["items"]
            groups[0]["collapsed"] = False
    else:
        raise GroupError("Unknown Library group change.")


class LibraryGroups:
    """Watch the existing lists, including additions from Work, without rescanning model files."""

    def __init__(self, loaders: dict[str, Callable] | None = None):
        self._loaders = loaders or {}
        self._lock = threading.RLock()
        self._entries: dict[str, dict[str, bool]] = {}

    def observe(self, tab: str, items: list[dict]) -> None:
        entries = {item["id"]: item.get("builtin", False) for item in items}
        with self._lock:
            if self._entries.get(tab) == entries:
                return
            self._entries[tab] = entries
            try:
                self._update(tab)
            except GroupError:
                # A damaged or read-only layout must never prevent loading or saving an item.
                # Opening the tab reports the problem and still shows the items.
                pass

    def forget(self, tab: str, item: str) -> None:
        """An explicit deletion frees the slot, so a new item with the same ID starts at the front."""
        with self._lock:
            try:
                self._update(tab, removed=item)
            except GroupError:
                # Never report an already deleted item as still present.
                pass

    def layout(self, tab: str, change: dict | None = None) -> list[dict]:
        with self._lock:
            if tab not in self._entries and tab in self._loaders:
                self._loaders[tab]()
            return self._update(tab, change)

    def _update(self, tab: str, change: dict | None = None, removed: str | None = None) -> list[dict]:
        if tab not in TABS:
            raise GroupError("Unknown Library tab.")
        path = paths.data_dir() / "library-groups" / f"{tab}.toml"
        groups = _read(path)
        before = tomli_w.dumps({"groups": groups})
        entries = self._entries.get(tab, {})
        if removed is not None:
            entries.pop(removed, None)
            for group in groups:
                if removed in group["items"]:
                    group["items"].remove(removed)
        _sync(groups, entries)
        if change is not None:
            _change(groups, change)
        text = tomli_w.dumps({"groups": groups})
        if text != before:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                partial = path.with_suffix(".toml.partial")
                partial.write_text(text, encoding="utf-8")
                partial.replace(path)
            except OSError as exc:
                raise GroupError(f"Could not save groups in {path.name}. Check that the library-groups "
                                 "folder is writable and try again.") from exc
        for group in groups:
            group["items"] = [key for key in group["items"] if key in entries]
        return groups
