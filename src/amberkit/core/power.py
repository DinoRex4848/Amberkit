"""Putting the computer to sleep or shutting it down when the queue finishes (Settings > General).

Nothing happens at once: a countdown runs first (``WhenDone``), which the window shows with a Cancel button,
so someone still at the computer can stop it. Adding work to the queue meanwhile stops it too.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

#: How long the countdown gives someone to cancel, in seconds.
COUNTDOWN = 60

ACTIONS = {"sleep": "Putting the computer to sleep", "shutdown": "Shutting down the computer"}


def _systemctl() -> str | None:
    found = shutil.which("systemctl")
    if found:
        return found
    for folder in ("/usr/bin", "/bin"):
        if Path(folder, "systemctl").is_file():
            return str(Path(folder, "systemctl"))
    return None


def command(action: str) -> list[str] | None:
    """The command for ``action`` on this system, or None when it is done another way (sleep on Windows) or
    cannot be done."""
    if sys.platform == "win32":
        if action == "shutdown":
            root = os.environ.get("SystemRoot", r"C:\Windows")
            return [str(Path(root, "System32", "shutdown.exe")), "/s", "/t", "0"]
        return None
    systemctl = _systemctl()
    if not systemctl:
        return None
    return [systemctl, "suspend" if action == "sleep" else "poweroff"]


def perform(action: str) -> str:
    """Sleep or shut down now. Returns "" when it was asked of the system, else what went wrong."""
    if action not in ACTIONS:
        return f"There is no such action as {action!r}."
    if sys.platform == "win32" and action == "sleep":
        try:
            import ctypes

            # SetSuspendState(hibernate=False, force=False, wakeup events disabled=False). With hibernation
            # switched on in Windows, this hibernates instead (a Windows quirk).
            if not ctypes.windll.powrprof.SetSuspendState(False, False, False):
                return "Windows did not go to sleep."
            return ""
        except (OSError, AttributeError) as exc:
            return f"Windows could not be put to sleep ({exc})."
    cmd = command(action)
    if not cmd:
        return "This system has no systemctl, so Amberkit cannot do that here."
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"The system did not answer ({exc})."
    if done.returncode != 0:
        said = (done.stderr or done.stdout).strip().splitlines()
        return said[-1] if said else f"It stopped with code {done.returncode}."
    return ""


class WhenDone:
    """The countdown before sleeping or shutting down. ``emit`` tells the window ({"type": "when_done", ...});
    ``busy`` says whether the queue has work again, which stops it; ``log`` records what happened."""

    def __init__(self, emit: Callable[[dict], None], busy: Callable[[], bool], log: Callable[[str, str], None],
                 perform: Callable[[str], str] = perform):
        self._emit = emit
        self._busy = busy
        self._log = log
        self._perform = perform
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None
        self._action = ""
        self._at = 0.0

    def state(self) -> dict:
        """What the window shows: the action and when it happens (seconds since the epoch), or nothing."""
        with self._lock:
            return {"type": "when_done", "action": self._action, "at": self._at} if self._timer else \
                {"type": "when_done", "action": "", "at": 0}

    def start(self, action: str, seconds: float = COUNTDOWN) -> None:
        if action not in ACTIONS:
            return
        with self._lock:
            if self._timer:
                self._timer.cancel()
            self._action, self._at = action, time.time() + seconds
            self._timer = threading.Timer(seconds, self._fire)
            self._timer.daemon = True
            self._timer.start()
        self._log(f"{ACTIONS[action]} in {int(seconds)} seconds (Settings > General > When the queue finishes). "
                  "Cancel it in the window.", "warn")
        self._emit(self.state())

    def cancel(self, why: str = "Cancelled.") -> bool:
        """Stop the countdown. Returns False when none was running."""
        with self._lock:
            timer, action = self._timer, self._action
            self._timer, self._action, self._at = None, "", 0.0
        if not timer:
            return False
        timer.cancel()
        self._log(f"{ACTIONS[action]}: {why}", "info")
        self._emit(self.state())
        return True

    def _fire(self) -> None:
        with self._lock:
            if self._timer is None:
                return
            action = self._action
            self._timer, self._action, self._at = None, "", 0.0
        self._emit(self.state())
        if self._busy():
            self._log(f"{ACTIONS[action]}: not done, because the queue has work again.", "info")
            return
        self._log(f"{ACTIONS[action]} now.", "warn")
        problem = self._perform(action)
        if problem:
            self._log(f"{ACTIONS[action]} did not work. {problem}", "danger")
