"""Windows host for the shared Agent Canvas Focus controller."""

import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import time

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app/focus"))
import native
from companion import Timeline, open_source
from dialogs import Chooser, ICON, QUALITIES, Studio
from live import Live
from mac_rails import parameters
from pack import LocalPack
from pane import Pane
from preferences import Preferences, STYLES, config_file
from terminal import Terminal, executable


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument("--demo", action="store_true")
    sources.add_argument("--codex", metavar="SESSION")
    sources.add_argument("--claude", type=Path, metavar="JSONL")
    sources.add_argument("--program", nargs=argparse.REMAINDER)
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--hold", action="store_true")
    parser.add_argument("--gallery", action="store_true")
    parser.add_argument("--public-updates", action="store_true")
    parser.add_argument("--still", action="store_true")
    parser.add_argument("--pack", type=Path)
    parser.add_argument("--style", choices=STYLES)
    parser.add_argument("--cwd", type=Path)
    parser.add_argument("--quality", choices=QUALITIES, default="gl")
    args = parser.parse_args(argv)
    if args.program is not None and (not args.program or args.watch):
        parser.error("Use --program with an executable and without --watch")
    args.watch = bool(args.watch or args.codex or args.claude or args.demo)
    args.director = False
    return args


class Observer:
    """Keep file and index checks off the UI thread, with one poll in flight."""

    def __init__(self, source):
        self.source = source
        self.pool = ThreadPoolExecutor(1, thread_name_prefix="activity")
        self.pending = None
        self.last = Timeline(None, getattr(source, "name", "Focus")).snapshot()

    def snapshot(self):
        if self.pending and self.pending.done():
            try:
                self.last = self.pending.result()
            except Exception:
                self.last = dict(self.last, health="unavailable", frames=[], peers=[], lastUpdate=None)
            self.pending = None
        if not self.pending:
            self.pending = self.pool.submit(self.source.snapshot)
        return self.last


class Workspace:
    def __init__(self, args):
        self.args = args
        self.area = QApplication.primaryScreen().availableGeometry()
        native.geometry(self.area.getRect(), native.VIEWS)
        self.pack = LocalPack(args.pack) if args.pack else None
        if not args.watch:
            argv = args.program or ["powershell.exe"]
            program = executable(argv[0])
            if not program:
                raise ValueError("Choose an installed Windows .exe on PATH.")
            cwd = (args.cwd or Path.home()).expanduser().resolve(strict=True)
            if not cwd.is_dir():
                raise ValueError("Choose an existing project folder.")
            source = Live([program, *argv[1:]], args.public_updates)
        elif args.codex or args.claude or args.demo:
            source = open_source(args)
        else:
            source = Timeline(None, "No live source")
        self.observer = Observer(source)
        self.session = native.Session(self.observer, args, Preferences(config_file(), bool(self.pack)))
        self.main = Pane(self, "main")
        self.panes = {"main": self.main, **{n: Pane(self, n, self.main) for n in native.VIEWS}}
        if args.gallery:
            self.panes["progress"].panel.panel = "Guide"
            self.panes["progress"].panel.guide = "grid"
            self.session.manual["progress"] = True
        self.terminal = self.studio = None
        self.closed = False
        self.places = {}
        self.pool = ThreadPoolExecutor(1, thread_name_prefix="artwork")
        self.gpu = self.job = None
        self.stamps = deque(maxlen=121)
        self.next_art = self.next_text = 0
        self.dirty = True
        self.accelerated = False
        self.fallback = ""
        if args.quality == "gl":
            try:
                from artwork import Artwork
                self.gpu = self.pool.submit(Artwork).result()
            except Exception as exc:
                self.fallback = "OpenGL unavailable"
                print("Focus is using CPU artwork.", exc, file=sys.stderr)
        self.session.update(time.monotonic())
        self.arrange(self.area)
        if not args.watch:
            terminal = self.terminal = self.main.terminal = Terminal(self.main, source.argv, cwd)
            terminal.started.connect(source.attach)
            terminal.command.connect(lambda key: self.action("main", key))
            terminal.failed.connect(self.error)
            terminal.ended.connect(lambda: self.finish(force=True))
        self.main.show()
        self.main.activateWindow()
        if self.terminal:
            self.terminal.view.setFocus()
        self.timer = QTimer(self.main)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start(4)
        self.tick()

    def arrange(self, area):
        self.area = area
        self.places = native.geometry(area.getRect(), self.session.wanted())
        for name, pane in self.panes.items():
            if name in self.places:
                pane.setGeometry(*self.places[name])
                if name != "main":
                    pane.show()
            else:
                pane.hide()
        self.dirty = True
        self.next_text = 0

    def action(self, sender, key):
        if self.closed:
            return
        if key == "q" and sender == "main":
            self.main.close()
            return
        self.session.key(sender, key)
        self.next_text = 0
        self.dirty = True
        self.tick()
        if self.session.panel:
            if self.studio:
                self.studio.close()
            self.studio = Studio(self, self.session.panel)
            self.session.panel = None
            self.studio.finished.connect(self.studio.timer.stop)
            self.studio.show()
            self.studio.activateWindow()

    def performance(self):
        if self.session.still or self.session.paused:
            return "Motion paused"
        mode = "OpenGL" if self.accelerated else self.fallback or "CPU"
        return mode + "   ·   " + native.delivery_summary(self.stamps, time.monotonic())

    def size(self, name, accelerated):
        pane = self.panes[name]
        w, h = pane.width(), pane.height()
        if accelerated or self.args.quality == "native":
            scale = pane.devicePixelRatioF()
        elif self.args.quality == "1x":
            scale = 1
        else:
            scale = min(1, (560 if name == "main" else 340) / max(w, h))
        return round(w * scale), round(h * scale)

    def render(self, jobs, accelerated, data):
        result = {}
        for name, size, params in jobs:
            if accelerated:
                params[:2] = size
                result[name] = (size, self.gpu.draw(params), True)
            else:
                targets = tuple(params[23:23 + int(params[17])]) if name == "main" else (0.5,)
                pixels = native.prepare_pixels((0, 0, *size), data, targets, data["phase"], self.pack, name)
                result[name] = (*pixels, False)
        return result

    def tick(self):
        if self.closed or self.main.isMinimized():
            return
        now = time.monotonic()
        if self.job and self.job.done():
            done, self.job = self.job, None
            try:
                for name, frame in done.result().items():
                    if name in self.places:
                        self.panes[name].frame(*frame)
                self.stamps.append(now)
            except Exception as exc:
                if self.gpu is None:
                    self.error(f"Unable to render the workspace. {exc}")
                    return
                self.pool.submit(self.gpu.close)
                self.gpu = None
                self.fallback = "OpenGL stopped"
                self.dirty = True
                print("Focus switched to CPU artwork.", exc, file=sys.stderr)
        if now < self.next_text and (self.job or now < self.next_art):
            return
        s = self.session
        data = s.update(now)
        if list(self.places) != ["main", *s.wanted()]:
            self.arrange(self.area)
        if now >= self.next_text:
            for name in self.places:
                self.panes[name].update_text(data)
            self.next_text = now + 0.08
        if self.job or (not self.dirty and (now < self.next_art or s.still or s.paused)):
            return
        values = parameters(data, self.places, s, native.stripe_visible(data))
        self.accelerated = bool(self.gpu and values[0][0])
        jobs = [(name, self.size(name, self.accelerated), p)
                for name, p in zip(self.panes, values) if name in self.places]
        if not self.accelerated:
            data = dict(data, pulses=tuple(s.pulses), routes=tuple(s.wanted()))
        self.job = self.pool.submit(self.render, jobs, self.accelerated, data)
        interval = 1 / (60 if self.accelerated else s.fps)
        self.next_art = max(now, self.next_art + interval) if not self.dirty else now + interval
        self.dirty = False

    def error(self, message):
        self.timer.stop()
        QMessageBox.critical(self.main, "Agent Canvas Focus", message)
        self.finish(force=True)

    def finish(self, force=False):
        if self.closed:
            return True
        if self.terminal and not force:
            reply = QMessageBox.question(self.main, "Close workspace?",
                "Closing the workspace stops the running CLI. Close it now?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel)
            if reply != QMessageBox.StandardButton.Yes:
                return False
        self.closed = True
        self.timer.stop()
        if self.studio:
            self.studio.close()
        for pane in self.panes.values():
            pane.hide()
        if self.terminal:
            self.terminal.stop()
        self.observer.pool.shutdown(wait=False, cancel_futures=True)
        if self.gpu:
            self.pool.submit(self.gpu.close)
        self.pool.shutdown()
        QApplication.quit()
        return True


def main(argv):
    args = arguments(argv)
    app = QApplication([sys.argv[0]])
    app.setApplicationName("Agent Canvas Focus")
    app.setWindowIcon(QIcon(str(ICON)))
    app.setQuitOnLastWindowClosed(False)
    if not argv:
        chooser = Chooser(args)
        if not chooser.exec():
            return 0
    try:
        workspace = Workspace(args)
    except (OSError, ValueError, RuntimeError) as exc:
        QMessageBox.critical(None, "Agent Canvas Focus", str(exc))
        return 1
    app.aboutToQuit.connect(lambda: workspace.finish(force=True))
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
