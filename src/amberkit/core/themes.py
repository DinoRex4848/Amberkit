"""Colour themes.

A theme is one TOML file giving a value for every colour token (rule 6).
Built-in themes ship in ``amberkit/data/themes``; user themes are dropped
into the user themes folder and override a built-in theme with the same id.
"""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

import tomli_w

from . import paths

TOKENS: tuple[str, ...] = (
    "bg", "panel", "panel-2", "stage", "raised", "input", "line", "line-2",
    "text", "label", "muted", "dim",
    "accent", "accent-hover", "on-accent",
    "ok", "danger", "warn",
    "kind-video", "kind-encode", "kind-tracks",
)

# Tokens a theme may leave out, with the value used when it does. New tokens
# start here, so theme files written for an older Amberkit keep working.
OPTIONAL_TOKENS: dict[str, str] = {
    "shade": "#000000",
}
ALL_TOKENS: tuple[str, ...] = TOKENS + tuple(OPTIONAL_TOKENS)

DEFAULT_THEME = "amber"

_HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


class ThemeError(ValueError):
    pass


@dataclass(frozen=True)
class Theme:
    id: str
    name: str
    description: str
    tokens: dict[str, str]
    builtin: bool

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "tokens": dict(self.tokens),
            "builtin": self.builtin,
        }


def load_theme(path: Path, *, builtin: bool = False) -> Theme:
    try:
        # utf-8-sig: Windows editors often start a UTF-8 file with a byte-order mark.
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except UnicodeDecodeError:
        raise ThemeError(f"Could not read theme file {path.name}: save it as UTF-8 text.") from None
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ThemeError(f"Could not read theme file {path.name}: {exc}") from exc

    meta = data.get("theme", {})
    if not isinstance(meta, dict):
        raise ThemeError(f"{path.name}: [theme] must be a table.")
    theme_id = meta.get("id", "")
    if not isinstance(theme_id, str) or not _ID.match(theme_id):
        raise ThemeError(f"{path.name}: [theme] id must be lowercase letters, digits and dashes.")
    name = meta.get("name") or theme_id
    tokens = data.get("tokens", {})
    if not isinstance(tokens, dict):
        raise ThemeError(f"{path.name}: [tokens] must be a table.")

    missing = [t for t in TOKENS if t not in tokens]
    if missing:
        raise ThemeError(f"{path.name}: missing colour tokens: {', '.join(missing)}.")
    tokens = {**OPTIONAL_TOKENS, **tokens}
    unknown = [t for t in tokens if t not in ALL_TOKENS]
    if unknown:
        raise ThemeError(f"{path.name}: unknown colour tokens: {', '.join(unknown)}.")
    bad = [t for t in ALL_TOKENS if not isinstance(tokens[t], str) or not _HEX.match(tokens[t])]
    if bad:
        raise ThemeError(f"{path.name}: these tokens are not #rgb, #rrggbb or #rrggbbaa colours: {', '.join(bad)}.")

    return Theme(
        id=theme_id,
        name=str(name),
        description=str(meta.get("description", "")),
        tokens={t: tokens[t] for t in ALL_TOKENS},
        builtin=builtin,
    )


def list_themes() -> tuple[list[Theme], list[str]]:
    """All usable themes, plus plain-language problems with any that were skipped."""
    themes: dict[str, Theme] = {}
    problems: list[str] = []
    sources = [(paths.builtin_data() / "themes", True), (paths.user_themes_dir(), False)]
    for folder, builtin in sources:
        if not folder.is_dir():
            continue
        for file in sorted(folder.glob("*.toml")):
            try:
                theme = load_theme(file, builtin=builtin)
            except ThemeError as exc:
                problems.append(str(exc))
                continue
            themes[theme.id] = theme
    ordered = sorted(themes.values(), key=lambda t: (t.id != DEFAULT_THEME, not t.builtin, t.name.lower()))
    return ordered, problems


def create_copy(base_id: str) -> Theme:
    """Write a new user theme file copied from ``base_id`` and return it.

    The new theme gets a free id such as ``amber-copy`` or ``amber-copy-2`` and
    lands in the user themes folder, where it can be edited.
    """
    found, _ = list_themes()
    base = next((t for t in found if t.id == base_id), None)
    if base is None:
        raise ThemeError(f"There is no theme called {base_id!r} to copy.")
    taken = {t.id for t in found}
    folder = paths.user_themes_dir()
    folder.mkdir(parents=True, exist_ok=True)
    for n in range(1, 1000):
        suffix = "copy" if n == 1 else f"copy-{n}"
        # Shorten the base, never the suffix, so every candidate id is different.
        new_id = f"{base.id[:39 - len(suffix)].rstrip('-')}-{suffix}"
        if new_id not in taken and not (folder / f"{new_id}.toml").exists():
            break
    else:
        raise ThemeError("There are too many copies of this theme. Delete some from the themes folder first.")
    name = f"{base.name} copy" if n == 1 else f"{base.name} copy {n}"
    header = (
        f"# Amberkit theme, copied from {base.name}.\n"
        "# Change the colours below, then reopen Settings to see them.\n"
        "# What each token is used for: docs/guides/themes.md\n\n"
    )
    body = tomli_w.dumps({
        "theme": {"id": new_id, "name": name, "description": f"Based on {base.name}."},
        "tokens": dict(base.tokens),
    })
    path = folder / f"{new_id}.toml"
    try:
        path.write_text(header + body, encoding="utf-8")
    except OSError as exc:
        raise ThemeError(f"Could not write the new theme to the themes folder ({exc.strerror or exc}).") from exc
    return load_theme(path)
