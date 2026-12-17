from __future__ import annotations

import secrets
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit

from .. import __version__
from ..core import paths

try:
    from PySide6.QtCore import QByteArray, QIODevice, QMimeData, QObject, QSaveFile, Qt, QTimer, QUrl, Signal, Slot
    from PySide6.QtGui import QColor, QDesktopServices, QIcon, QImage
    from PySide6.QtWebEngineCore import (
        QWebEnginePage,
        QWebEngineProfile,
        QWebEngineSettings,
        QWebEngineUrlRequestInterceptor,
    )
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow, QMessageBox, QSystemTrayIcon
except ImportError as exc:  # pragma: no cover - depends on the environment
    raise RuntimeError(
        "The Amberkit window needs PySide6. Install it with `uv sync --extra desktop`, "
        "or run `amberkit serve` to use a browser instead."
    ) from exc

import shiboken6

from ..server.app import create_app
from . import notify as desktop_notify
from ..server.runner import LoopbackServer

WINDOW_BG = "#161616"


def same_origin(url: str, origin: str) -> bool:
    """True for our own loopback server, over HTTP or its WebSocket."""
    # Everything that can raise is inside the try, so a strange URL is refused.
    try:
        a, b = urlsplit(url), urlsplit(origin)
        scheme = {"ws": "http", "wss": "https"}.get(a.scheme, a.scheme)
        return (scheme, a.hostname, a.port) == (b.scheme, b.hostname, b.port) and a.username is None
    except ValueError:
        return False


class Bridge(QObject):
    """Runs native dialogs on the Qt thread for requests from server threads."""

    _pick = Signal(object)
    _reveal = Signal(str)
    _copy_image = Signal(object)
    _notify = Signal(str, str)
    _quit = Signal()

    def __init__(self, window: QMainWindow):
        super().__init__()
        self.window = window
        self._pick.connect(self._do_pick, Qt.ConnectionType.QueuedConnection)
        self._reveal.connect(self._do_reveal, Qt.ConnectionType.QueuedConnection)
        self._copy_image.connect(self._do_copy_image, Qt.ConnectionType.QueuedConnection)
        self._notify.connect(self._do_notify, Qt.ConnectionType.QueuedConnection)
        self._tray: QSystemTrayIcon | None = None
        self._quit.connect(self._do_quit, Qt.ConnectionType.QueuedConnection)

    # Called from server worker threads.
    def pick_folder(self, title: str, start: str) -> str | None:
        job = {"title": title, "start": start, "result": None, "done": threading.Event()}
        self._pick.emit(job)
        job["done"].wait()
        return job["result"]

    def pick_files(self, title: str, start: str, filter: str) -> list[str]:
        job = {"title": title, "start": start, "filter": filter, "files": True, "result": [],
               "done": threading.Event()}
        self._pick.emit(job)
        job["done"].wait()
        return job["result"]

    def save_shortcuts(self, text: str) -> str | None:
        job = {"title": "Export shortcuts", "start": str(Path.home() / "amberkit-shortcuts.toml"),
               "shortcuts": text, "result": None, "done": threading.Event()}
        self._pick.emit(job)
        job["done"].wait()
        if "error" in job:
            raise ValueError(job["error"])
        return job["result"]

    def reveal(self, path: Path) -> None:
        self._reveal.emit(str(path))

    def copy_image(self, data: bytes, path: Path) -> None:
        job = {"data": data, "path": str(path), "error": "", "done": threading.Event()}
        self._copy_image.emit(job)
        job["done"].wait()
        if job["error"]:
            raise RuntimeError(job["error"])

    def notify(self, title: str, text: str) -> None:
        self._notify.emit(title, text)

    def quit(self) -> None:
        """The page finished saving and the user approved stopping any running job."""
        self._quit.emit()

    @Slot()
    def _do_quit(self) -> None:
        self.window.close_confirmed = True
        self.window.close()

    @Slot(object)
    def _do_pick(self, job: dict) -> None:
        try:
            start = job["start"] or str(Path.home())
            if "shortcuts" in job:
                chosen, _ = QFileDialog.getSaveFileName(self.window, job["title"], start, "Shortcuts (*.toml)")
                if not chosen:
                    return
                if Path(chosen).suffix.lower() != ".toml":
                    job["error"] = "Choose a file name ending in .toml."
                    return
                data = job["shortcuts"].encode("utf-8")
                target = QSaveFile(chosen)
                if (not target.open(QIODevice.OpenModeFlag.WriteOnly)
                        or target.write(data) != len(data) or not target.commit()):
                    job["error"] = f"Could not save the shortcuts. {target.errorString()}"
                    return
                job["result"] = chosen
            elif job.get("files"):
                chosen, _ = QFileDialog.getOpenFileNames(self.window, job["title"], start, job["filter"])
                job["result"] = chosen
            else:
                chosen = QFileDialog.getExistingDirectory(self.window, job["title"], start)
                job["result"] = chosen or None
        finally:
            job["done"].set()

    @Slot(str)
    def _do_reveal(self, path: str) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    @Slot(object)
    def _do_copy_image(self, job: dict) -> None:
        try:
            raw: bytes = job["data"]
            image = QImage.fromData(raw, "PNG")
            if image.isNull():
                job["error"] = "Could not read the frame image."
                return
            mime = QMimeData()
            mime.setData("image/png", QByteArray(raw))
            mime.setImageData(image)
            url = QUrl.fromLocalFile(job["path"])
            mime.setUrls([url])
            if sys.platform != "win32":
                # GNOME Files, Thunar and Nemo look for this format when pasting a file into a folder.
                mime.setData("x-special/gnome-copied-files", QByteArray(b"copy\n" + url.toEncoded()))
            QApplication.clipboard().setMimeData(mime)
        except Exception as exc:
            job["error"] = f"Could not copy the image to the clipboard: {exc}"
        finally:
            job["done"].set()

    @Slot(str, str)
    def _do_notify(self, title: str, text: str) -> None:
        """A desktop notification, only when Amberkit is not the window in front (Settings > General)."""
        if self.window.isActiveWindow() and not self.window.isMinimized():
            return
        QApplication.alert(self.window)  # the taskbar entry asks for attention too
        if sys.platform == "win32":
            # Windows shows a tray icon's message as a notification. The icon is shown only for it.
            if self._tray is None:
                self._tray = QSystemTrayIcon(QApplication.windowIcon(), self)
                self._tray.setToolTip("Amberkit")
                self._tray.messageClicked.connect(self._bring_forward)
            self._tray.show()
            self._tray.showMessage(title, text, QSystemTrayIcon.MessageIcon.Information, 10000)
            QTimer.singleShot(15000, self._tray.hide)
        else:
            icon = paths.builtin_data() / "icon.svg"
            threading.Thread(target=desktop_notify.show, args=(title, text, icon), daemon=True).start()

    @Slot()
    def _bring_forward(self) -> None:
        self.window.showNormal()
        self.window.raise_()
        self.window.activateWindow()


class LocalOnly(QWebEngineUrlRequestInterceptor):
    def __init__(self, origin: str, parent=None):
        super().__init__(parent)
        self.origin = origin

    def interceptRequest(self, info):  # noqa: N802 (Qt name)
        url = info.requestUrl().toString()
        if not (same_origin(url, self.origin) or url.startswith(("data:", "blob:"))):
            info.block(True)


class Page(QWebEnginePage):
    def __init__(self, profile, origin: str, parent=None):
        super().__init__(profile, parent)
        self.origin = origin

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):  # noqa: N802
        text = url.toString()
        if same_origin(text, self.origin):
            return True
        # Links to docs and the like open in the system browser, never in the app.
        if url.scheme() in ("http", "https") and nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
            QDesktopServices.openUrl(url)
        return False

    def createWindow(self, _type):  # noqa: N802
        # A link that opens a new window (target="_blank"): a page that is never shown takes it and hands its
        # address to the system browser. Scripts cannot open windows (JavascriptCanOpenWindows is off).
        return Forward(self.profile(), self)


class Forward(QWebEnginePage):
    """Stands in for a new window: its first navigation opens in the system browser, then it goes away."""

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):  # noqa: N802
        if url.scheme() in ("http", "https"):
            QDesktopServices.openUrl(url)
        self.deleteLater()
        return False


class Window(QMainWindow):
    def __init__(self, server: LoopbackServer, token: str):
        super().__init__()
        self.server = server
        self.setWindowTitle("Amberkit")
        self.resize(1480, 920)
        self.setMinimumSize(1000, 640)

        self.profile = QWebEngineProfile(self)  # off the record: nothing stored on disk
        self.interceptor = LocalOnly(server.origin, self)
        self.profile.setUrlRequestInterceptor(self.interceptor)
        self.page = Page(self.profile, server.origin, self)
        self.page.setBackgroundColor(QColor(WINDOW_BG))
        settings = self.page.settings()
        for name in ("JavascriptCanOpenWindows", "LocalContentCanAccessFileUrls", "LocalContentCanAccessRemoteUrls",
                     "NavigateOnDropEnabled", "PluginsEnabled", "ScreenCaptureEnabled"):
            settings.setAttribute(getattr(QWebEngineSettings.WebAttribute, name), False)
        self.page.permissionRequested.connect(lambda permission: permission.deny())

        self.view = QWebEngineView(self)
        self.view.setPage(self.page)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setCentralWidget(self.view)
        self.view.setUrl(QUrl(f"{server.origin}/?token={token}"))

    close_confirmed = False
    _asking_close = False

    def closeEvent(self, event):  # noqa: N802
        session = self.server.server.config.app.state.session
        running = [j for j in session.queue.snapshot() if j["state"] == "running"]
        if not self.close_confirmed:
            # The page acknowledges immediately, then saves and calls /api/shell/quit.
            # The timeout only covers a missing acknowledgment, never the save itself.
            event.ignore()
            if self._asking_close:
                return
            self._asking_close = True
            answered_once = False

            def answered(handled=None) -> None:
                nonlocal answered_once
                if answered_once or self.close_confirmed:
                    return
                answered_once = True
                self._asking_close = False
                if handled is True:
                    return
                # Before the page has loaded there is no project edit to flush.
                if running or handled is not False:
                    warning = "Amberkit could not confirm that your latest changes were saved."
                    if running:
                        warning += f" Closing stops {running[0]['name']} and deletes its unfinished output."
                    if QMessageBox.question(self, "Close Amberkit?", warning + " Close anyway?",
                                            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                            QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                        return
                self.close_confirmed = True
                QTimer.singleShot(0, self.close)

            self.page.runJavaScript(
                "typeof window.__amberkitAskClose === 'function' ? "
                f"(window.__amberkitAskClose({'true' if running else 'false'}), true) : false",
                0, answered,
            )
            QTimer.singleShot(2000, answered)
            return
        session.close()
        self.server.stop()
        super().closeEvent(event)
        # The page must go before its profile, or Qt WebEngine warns at exit.
        # Children are deleted in creation order (profile first), so do it here.
        shiboken6.delete(self.view)
        shiboken6.delete(self.page)


def run(port: int = 0) -> int:
    QApplication.setApplicationName("Amberkit")
    QApplication.setApplicationVersion(__version__)
    QApplication.setDesktopFileName("amberkit")
    app = QApplication(sys.argv[:1])
    icon = paths.builtin_data() / "icon.svg"
    if icon.is_file():
        app.setWindowIcon(QIcon(str(icon)))

    token = secrets.token_urlsafe(24)
    holder: dict = {}

    class LateBridge:
        """The bridge needs the window, the window needs the server: resolve lazily."""

        def pick_folder(self, title, start):
            return holder["bridge"].pick_folder(title, start)

        def pick_files(self, title, start, filter):
            return holder["bridge"].pick_files(title, start, filter)

        def save_shortcuts(self, text):
            return holder["bridge"].save_shortcuts(text)

        def reveal(self, path):
            holder["bridge"].reveal(path)

        def copy_image(self, data, path):
            holder["bridge"].copy_image(data, path)

        def notify(self, title, text):
            holder["bridge"].notify(title, text)

        def quit(self):
            holder["bridge"].quit()

    server = LoopbackServer(create_app(token, shell=LateBridge()), port)
    server.start()
    window = Window(server, token)
    holder["bridge"] = Bridge(window)
    window.show()
    return app.exec()
