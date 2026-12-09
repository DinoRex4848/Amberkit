"""Desktop notifications on Linux, through the freedesktop notification service that KDE, GNOME and the other
desktops provide. Qt's own route (a tray icon) shows nothing on desktops without a tray, such as GNOME as it
comes, so the service is called directly: with busctl (systemd), or with notify-send (libnotify) when busctl
is missing. Windows uses a tray icon instead (see window.py).
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

SERVICE = ("org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications")


def command(title: str, text: str, icon: Path | None, seconds: int = 10) -> list[str] | None:
    """The command that shows the notification, or None when neither tool is installed."""
    icon_arg = icon.as_uri() if icon and icon.is_file() else "dialog-information"
    busctl = shutil.which("busctl")
    if busctl:
        # Notify(app_name s, replaces_id u, app_icon s, summary s, body s, actions as, hints a{sv}, timeout i):
        # busctl takes the signature and then each value as its own argument, so no quoting is needed.
        return [busctl, "--user", "call", *SERVICE, "Notify", "susssasa{sv}i",
                "Amberkit", "0", icon_arg, title, text, "0", "0", str(seconds * 1000)]
    notify_send = shutil.which("notify-send")
    if notify_send:
        return [notify_send, "--app-name=Amberkit", f"--icon={icon_arg}", f"--expire-time={seconds * 1000}",
                "--", title, text]
    return None


def show(title: str, text: str, icon: Path | None = None) -> bool:
    """Show a notification. Returns False when it could not be shown (no tool, no notification service)."""
    cmd = command(title, text, icon)
    if not cmd:
        return False
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0
