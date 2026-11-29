"""A folder pair of data files: the ones Amberkit ships, and the user's own.

Recipes, VS filters and encoder profiles are all kept this way (rule 6): one
TOML file per item, built-in files read-only inside the package, the user's in
their data folder. Built-in items are never replaced: a changed copy is saved
under its own name.
"""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import tomli_w

SUFFIX = ".toml"


class LibraryError(ValueError):
    pass


@dataclass
class Item:
    id: str
    name: str
    description: str
    builtin: bool
    path: Path
    data: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "description": self.description, "builtin": self.builtin}


#: Names Windows keeps for devices: a file called ``nul.toml`` cannot be made there.
WINDOWS_DEVICES = {"con", "prn", "aux", "nul", *(f"com{n}" for n in range(1, 10)), *(f"lpt{n}" for n in range(1, 10))}


def slug(text: str, fallback: str = "item") -> str:
    """A file name for an item: letters (in any script) and digits, joined by dashes."""
    out = re.sub(r"[\W_]+", "-", text.lower()).strip("-")[:60].strip("-") or fallback
    return f"{out}-{fallback}" if out in WINDOWS_DEVICES else out


def _clean(value: Any) -> Any:
    """TOML has no null: drop None values."""
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_clean(v) for v in value if v is not None]
    return value


class Store:
    def __init__(self, kind: str, builtin: Callable[[], Path], user: Callable[[], Path], header: str = ""):
        #: "recipe", "VS filter", "encoder profile": used in messages.
        self.kind = kind
        self._builtin = builtin
        self._user = user
        self.header = header

    @property
    def user_dir(self) -> Path:
        return self._user()

    def read_file(self, path: Path) -> dict[str, Any]:
        try:
            return tomllib.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            raise LibraryError(f"{path.name} could not be read as a {self.kind} ({exc}).") from exc

    def items(self) -> tuple[list[Item], list[str]]:
        """Built-in items in their shipped order, then the user's by name, plus problems with files."""
        problems: list[str] = []
        found: dict[str, Item] = {}
        for folder, builtin in ((self._builtin(), True), (self._user(), False)):
            if not folder.is_dir():
                continue
            mine = []
            for path in sorted(folder.glob(f"*{SUFFIX}")):
                try:
                    data = self.read_file(path)
                except LibraryError as exc:
                    problems.append(str(exc))
                    continue
                mine.append(Item(path.stem, str(data.get("name") or path.stem), str(data.get("description") or ""),
                                 builtin, path, data))
            for item in mine:
                found.setdefault(item.id, item)  # a built-in id cannot be taken by a user's file
        builtins = sorted((i for i in found.values() if i.builtin), key=lambda i: (int(i.data.get("order", 999)),
                                                                                    i.name.lower()))
        users = sorted((i for i in found.values() if not i.builtin), key=lambda i: i.name.lower())
        return builtins + users, problems

    def find(self, item_id: str) -> Item:
        for item in self.items()[0]:
            if item.id == item_id:
                return item
        raise LibraryError(f"There is no {self.kind} called {item_id!r}.")

    def _stored_name(self, path: Path) -> str:
        try:
            return str(self.read_file(path).get("name") or path.stem)
        except LibraryError:
            return path.stem

    def _id_for(self, name: str) -> str:
        """The file id for ``name``: its slug, or the slug with a number when another item already has that
        file (two names can give the same slug: "Shrink!" and "Shrink?", or names in another script)."""
        base = slug(name, self.kind.split()[-1])
        candidate, n = base, 2
        while True:
            if not (self._builtin() / f"{candidate}{SUFFIX}").exists():
                user = self._user() / f"{candidate}{SUFFIX}"
                if not user.exists() or self._stored_name(user).strip().lower() == name.lower():
                    return candidate
            candidate = f"{base}-{n}"
            n += 1

    def write(self, name: str, data: dict[str, Any], *, overwrite: bool = False, item_id: str = "") -> Item:
        """Save the user's item. With ``item_id`` it is written to that file (saving over the user's own item,
        even after a rename); otherwise to the file for ``name``."""
        name = name.strip()
        if not name:
            raise LibraryError(f"Give the {self.kind} a name.")
        builtins = self._builtin()
        if builtins.is_dir() and any(self._stored_name(p).strip().lower() == name.lower()
                                     for p in builtins.glob(f"*{SUFFIX}")):
            raise LibraryError(f"{name} is the name of a built-in {self.kind}. Choose another name.")
        item_id = item_id or self._id_for(name)
        if (builtins / f"{item_id}{SUFFIX}").exists():
            raise LibraryError(f"{name} would replace a built-in {self.kind}. Choose another name.")
        target = self._user() / f"{item_id}{SUFFIX}"
        if target.exists() and not overwrite:
            raise LibraryError(f"You already have a {self.kind} called {name}. Choose another name, or replace it.")
        data = _clean({**data, "name": name})
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(target.name + ".partial")
        partial.write_text(self.header + tomli_w.dumps(data), encoding="utf-8")
        partial.replace(target)
        return Item(item_id, name, str(data.get("description") or ""), False, target, data)

    def rename(self, item_id: str, name: str, description: str | None = None) -> Item:
        """Give the user's own item a new name (and description). Its file and id stay the same, so recipes
        and projects that refer to it keep working."""
        item = self.find(item_id)
        if item.builtin:
            raise LibraryError(f"{item.name} is built in and cannot be renamed. Duplicate it to make your own.")
        name = name.strip()
        if not name:
            raise LibraryError(f"Give the {self.kind} a name.")
        if any(o.name.lower() == name.lower() and o.id != item.id for o in self.items()[0]):
            raise LibraryError(f"There is already a {self.kind} called {name}. Choose another name.")
        data = {**item.data, "name": name}
        if description is not None:
            data["description"] = description.strip()
        return self.write(name, data, overwrite=True, item_id=item.id)

    def free_name(self, name: str) -> str:
        """``name``, or ``name (2)``, ``name (3)`` … if the user already has one called that."""
        taken = {i.name.strip().lower() for i in self.items()[0]}
        candidate, n = name, 2
        while candidate.strip().lower() in taken:
            candidate = f"{name} ({n})"
            n += 1
        return candidate

    def delete(self, item_id: str) -> None:
        item = self.find(item_id)
        if item.builtin:
            raise LibraryError(f"{item.name} is built in and cannot be deleted. Save a copy to change it.")
        item.path.unlink(missing_ok=True)
