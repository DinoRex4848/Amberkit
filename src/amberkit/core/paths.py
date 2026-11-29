"""Where Amberkit keeps its files.

Per-user folders by default. ``AMBERKIT_HOME`` puts everything under one
folder instead, which is used by tests now and by portable mode later.
Nothing is ever written into the install folder (rule 10).
"""
from __future__ import annotations

import os
from importlib import resources
from pathlib import Path

from platformdirs import PlatformDirs

APP_NAME = "Amberkit"

_dirs = PlatformDirs(APP_NAME, appauthor=False, roaming=True)


def _home() -> Path | None:
    value = os.environ.get("AMBERKIT_HOME")
    return Path(value) if value else None


def config_dir() -> Path:
    home = _home()
    return home / "config" if home else Path(_dirs.user_config_dir)


def data_dir() -> Path:
    home = _home()
    return home / "data" if home else Path(_dirs.user_data_dir)


def cache_dir() -> Path:
    """Things Amberkit can make again, such as BestSource's frame indexes. Safe to delete."""
    home = _home()
    return home / "cache" if home else Path(_dirs.user_cache_dir)


def index_dir() -> Path:
    """Where BestSource keeps the frame index of each video it has opened."""
    return cache_dir() / "index"


def user_themes_dir() -> Path:
    return data_dir() / "themes"


def builtin_data() -> Path:
    """Read-only data files shipped inside the package."""
    return Path(str(resources.files("amberkit") / "data"))
