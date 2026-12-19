"""Confine the real CLI to one ConPTY and one local xterm.js instance."""

import os
import shutil
import subprocess
import threading
from pathlib import Path

import psutil
from native import SHORTCUTS
from prepare import ASSETS
from PySide6.QtCore import Property, QFile, QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QColor
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from winpty import PTY, Backend, WinptyError

HOST_FLAGS = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (HOST_FLAGS + " --disable-gpu").strip()


def executable(name):
    result = shutil.which(name)
    if not result:
        for folder in [
            Path.home() / ".local/bin",
            Path(os.environ["LOCALAPPDATA"]) / "Programs/OpenAI/Codex/bin",
        ]:
            result = shutil.which(name, path=str(folder))
            if result:
                break
    if result and Path(result).suffix.lower() == ".exe":
        return str(Path(result).resolve())


def terminal_html():
    channel = QFile(":/qtwebchannel/qwebchannel.js")
    if not channel.open(QFile.OpenModeFlag.ReadOnly):
        raise RuntimeError("Missing Qt web channel")
    scripts = [
        bytes(channel.readAll()).decode(),
        (ASSETS / "xterm.js").read_text("utf-8"),
        (ASSETS / "addon-fit.js").read_text("utf-8"),
        Path(__file__).with_suffix(".js").read_text("utf-8"),
    ]
    return (
        """<!doctype html><meta charset="utf-8">
        <meta http-equiv="Content-Security-Policy"
        content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
        <style>"""
        + (ASSETS / "xterm.css").read_text("utf-8")
        + """
        html,body,#terminal { margin:0; width:100%; height:100%; overflow:hidden; }
        .xterm, .xterm .xterm-viewport, .xterm .xterm-screen, .xterm-rows {
            background:transparent !important; scrollbar-width:none;
        }
        </style><div id="terminal"></div>"""
        + "".join(f"<script>{script}\n</script>" for script in scripts)
    )


class LocalPage(QWebEnginePage):
    allowed = True

    def acceptNavigationRequest(self, url, kind, main):
        if (
            self.allowed
            and main
            and url.scheme() == "data"
            and kind == self.NavigationType.NavigationTypeTyped
        ):
            self.allowed = False
            return True
        return False


class Terminal(QObject):
    output = Signal(str)
    ended = Signal()
    failed = Signal(str)
    started = Signal(object)
    command = Signal(str)

    def __init__(self, parent, argv, cwd):
        super().__init__(parent)
        self.argv, self.cwd = argv, cwd
        self.pty = self.owner = self.reader = None
        self.stopping = threading.Event()
        self.capacity = threading.Semaphore(16)
        self.view = QWebEngineView(parent)
        self.view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.view.setAcceptDrops(False)
        profile = QWebEngineProfile(self.view)
        self.page = LocalPage(profile, self.view)
        self.page.setBackgroundColor(QColor(Qt.GlobalColor.transparent))
        self.view.setPage(self.page)
        self.profile = profile
        for key in (
            "LocalContentCanAccessFileUrls",
            "LocalContentCanAccessRemoteUrls",
            "JavascriptCanOpenWindows",
            "LocalStorageEnabled",
        ):
            self.page.settings().setAttribute(getattr(QWebEngineSettings.WebAttribute, key), False)
        self.channel = QWebChannel(self.page)
        self.channel.registerObject("pty", self)
        self.page.setWebChannel(self.channel)
        self.view.setHtml(terminal_html())
        QTimer.singleShot(10000, self.check_ready)

    def check_ready(self):
        if not self.pty and not self.stopping.is_set():
            self.failed.emit("The local terminal could not start. Run setup again.")

    @Property(str, constant=True)
    def shortcuts(self):
        return SHORTCUTS + " "

    @Slot(str)
    def shortcut(self, key):
        if len(key) == 1 and key in self.shortcuts:
            self.command.emit(key)

    @Slot(int, int)
    def start(self, cols, rows):
        if self.pty or self.stopping.is_set():
            return
        try:
            env = dict(os.environ, TERM="xterm-256color", COLORTERM="truecolor")
            if HOST_FLAGS:
                env["QTWEBENGINE_CHROMIUM_FLAGS"] = HOST_FLAGS
            else:
                env.pop("QTWEBENGINE_CHROMIUM_FLAGS", None)
            env.pop("CODEX_THREAD_ID", None)
            env.pop("CODEX_TURN_ID", None)
            block = "\0".join(f"{k}={v}" for k, v in sorted(env.items())) + "\0"
            self.pty = PTY(cols, rows, backend=Backend.ConPTY)
            cmdline = " " + subprocess.list2cmdline(self.argv[1:]) if len(self.argv) > 1 else None
            self.pty.spawn(self.argv[0], cmdline=cmdline, cwd=str(self.cwd), env=block)
            self.owner = psutil.Process(self.pty.pid)
            self.started.emit(self.owner)
            self.reader = threading.Thread(target=self._read, daemon=True)
            self.reader.start()
        except (OSError, WinptyError, psutil.Error) as exc:
            self.failed.emit(f"Could not open the CLI. {exc}")

    def _read(self):
        # Keep bounded output in flight even during a burst of terminal traffic.
        try:
            while not self.stopping.is_set():
                data = self.pty.read(blocking=True)
                if not data and not self.pty.isalive():
                    break
                if data:
                    self.capacity.acquire()
                    if self.stopping.is_set():
                        break
                    self.output.emit(data)
        except (WinptyError, EOFError, OSError):
            pass
        if not self.stopping.is_set():
            self.ended.emit()

    @Slot()
    def consumed(self):
        self.capacity.release()

    @Slot(str)
    def input(self, text):
        if self.pty and not self.stopping.is_set():
            try:
                self.pty.write(text)
            except (WinptyError, OSError):
                self.ended.emit()

    @Slot(int, int)
    def resize(self, cols, rows):
        if self.pty and 1 < cols <= 1000 and 0 < rows <= 500 and not self.stopping.is_set():
            try:
                self.pty.set_size(cols, rows)
            except (WinptyError, OSError):
                self.ended.emit()

    def stop(self):
        self.stopping.set()
        self.capacity.release()
        if self.owner and self.owner.is_running():
            try:
                self.owner.terminate()
            except psutil.Error:
                pass
        if self.reader:
            self.reader.join(timeout=0.5)
        self.page.deleteLater()
