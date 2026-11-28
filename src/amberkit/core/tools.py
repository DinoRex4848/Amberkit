"""External programs: finding them and running them the same way on every system.

Rule 10: no bare tool names. Every program is resolved to a full path once,
from Settings > Tools & runtime or from the system, and every subprocess runs
with UTF-8 text and, on Windows, without a console window flashing up.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

#: On Windows, keep child processes from opening a console window.
CREATE_FLAGS = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

_EXE = ".exe" if sys.platform == "win32" else ""


class ToolError(RuntimeError):
    pass


def find(name: str, folder: str | Path | None = None) -> Path:
    """Full path of ``name`` (``ffmpeg``, ``ffprobe``), from ``folder`` or the system.

    "Managed" FFmpeg arrives with the installer (milestone 6); until then the
    system's copy is used, or the folder set in Settings.
    """
    if folder:
        candidate = Path(folder) / f"{name}{_EXE}"
        if candidate.is_file():
            return candidate
        raise ToolError(f"{name} was not found in {folder}. Check the folder in Settings > Tools & runtime.")
    found = shutil.which(name)
    if not found:
        raise ToolError(
            f"{name} was not found. Install FFmpeg, or set its folder in Settings > Tools & runtime."
        )
    # Not resolved: a wrapper or shim (Scoop, Chocolatey, a script) must be run as itself.
    return Path(found).absolute()


def run(args: list[str | Path], *, timeout: float | None = None) -> subprocess.CompletedProcess[str]:
    """Run a program to completion and capture its output as UTF-8 text."""
    return subprocess.run(
        [str(a) for a in args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=CREATE_FLAGS,
        check=False,
    )


def popen_group() -> dict:
    """Popen arguments that start a child in its own process group, so ``kill_tree`` can end it and its children."""
    if sys.platform == "win32":
        return {"creationflags": CREATE_FLAGS | subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def kill_tree(proc: subprocess.Popen, grace: float = 5.0) -> None:
    """End a process and everything it started (a worker and its FFmpeg).

    On Linux the group is asked to stop, and killed outright if it is still there after ``grace`` seconds.
    Returns at once; the forced kill happens in the background.
    """
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
        subprocess.run([str(taskkill), "/T", "/F", "/PID", str(proc.pid)], capture_output=True,
                       creationflags=CREATE_FLAGS, check=False)
        return
    import signal
    import threading

    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return

    def force() -> None:
        try:
            proc.wait(timeout=grace)
        except subprocess.TimeoutExpired:
            pass
        try:
            # Children can outlive the worker itself, so the group is killed either way.
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    threading.Thread(target=force, name="amberkit-kill", daemon=True).start()


def python_env() -> dict[str, str]:
    """Environment for child Python processes: UTF-8 everywhere."""
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env
