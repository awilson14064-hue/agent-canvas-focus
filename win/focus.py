"""Agent Canvas for Windows."""

import argparse
import sys
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox
from win32com.shell import shell

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app/focus"))
import native
from branding import APP_ID, APP_NAME, ICON
from companion import Timeline, open_source
from dialogs import QUALITIES, Chooser, Studio
from gl_scene import timed_parameters
from graphics import configure, presentation_time
from live import Live
from mac_rails import parameters
from pack import LocalPack
from pane import Pane
from preferences import STYLES, Preferences, config_file
from terminal import Terminal, executable
from workarea import constrain, workarea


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

    def collect(self):
        if self.pending and self.pending.done():
            try:
                self.last = self.pending.result()
            except Exception:
                self.last = dict(
                    self.last, health="unavailable", frames=[], peers=[], lastUpdate=None
                )
            self.pending = None

    def snapshot(self):
        self.collect()
        if not self.pending:
            self.pending = self.pool.submit(self.source.snapshot)
        return self.last


class Workspace:
    def __init__(self, args):
        self.args = args
        self.area = self.bounds = workarea()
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
        # On Windows Python 3.12 monotonic() advances in ~15.6 ms steps.
        # Use QueryPerformanceCounter for both the session and the frame timer.
        self.session = native.Session(
            self.observer,
            args,
            Preferences(config_file(), bool(self.pack)),
            clock=time.perf_counter,
        )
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
        self.gpu = args.quality == "gl"
        self.job = None
        self.stamps = deque(maxlen=121)
        self.next_art = self.next_text = 0
        self.pending_text = deque()
        self.text_source = None
        self.dirty = True
        self.accelerated = False
        self.fallback = ""
        self.session.update(self.session.clock())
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
        self.desktop = QTimer(self.main)
        self.desktop.timeout.connect(self.check_bounds)
        self.desktop.start(1200)
        self.tick()

    def check_bounds(self):
        bounds = workarea()
        if bounds != self.bounds and bounds.width() >= 690 and bounds.height() >= 415:
            was_full = self.area == self.bounds
            self.bounds = bounds
            self.arrange(bounds if was_full else self.area)

    def arrange(self, area):
        self.area = constrain(area, self.bounds)
        self.places = native.geometry(self.area.getRect(), self.session.wanted())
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
                self.studio.deleteLater()
            self.studio = Studio(self, self.session.panel)
            self.session.panel = None
            self.studio.finished.connect(self.studio.timer.stop)
            self.studio.show()
            self.studio.activateWindow()

    def performance(self):
        if self.session.still or self.session.paused:
            return "Motion paused"
        mode = "OpenGL" if self.accelerated else self.fallback or "CPU"
        stamps = self.main.art.stamps if self.accelerated else self.stamps
        return mode + "   ·   " + native.delivery_summary(stamps, time.perf_counter())

    def size(self, name):
        pane = self.panes[name]
        w, h = pane.width(), pane.height()
        if self.args.quality == "native":
            scale = pane.devicePixelRatioF()
        elif self.args.quality == "1x":
            scale = 1
        else:
            scale = min(1, (560 if name == "main" else 340) / max(w, h))
        return round(w * scale), round(h * scale)

    def render(self, jobs, data):
        result = {}
        for name, size, params in jobs:
            targets = tuple(params[23 : 23 + int(params[17])]) if name == "main" else (0.5,)
            result[name] = native.prepare_pixels(
                (0, 0, *size), data, targets, data["phase"], self.pack, name
            )
        return result

    def tick(self):
        if self.closed or self.main.isMinimized():
            return
        now = time.perf_counter()
        if self.job and self.job.done():
            done, self.job = self.job, None
            try:
                for name, frame in done.result().items():
                    if name in self.places:
                        self.panes[name].frame(*frame)
                self.stamps.append(now)
            except Exception as exc:
                self.error(f"Unable to render the workspace. {exc}")
                return
        s = self.session
        if now < self.next_text and (
            self.job or now < self.next_art or (not self.dirty and (s.still or s.paused))
        ):
            return
        if not s.paused and not s.demo and self.observer.pending and self.observer.pending.done():
            self.observer.collect()
            s.live = self.observer.last
            self.next_text = 0
        data = s.update(now)
        if list(self.places) != ["main", *s.wanted()]:
            self.arrange(self.area)
        # Show input changes and new layouts immediately. Spread periodic
        # diagram refreshes across frames to leave room for the GL paints.
        immediate = self.next_text == 0 or self.text_source != s.observed
        if immediate or not self.accelerated or s.still or s.paused:
            self.pending_text.clear()
            if immediate or now >= self.next_text:
                for name in self.places:
                    self.panes[name].update_text(data)
                self.text_source = s.observed
                self.next_text = now + 0.08
        elif now >= self.next_text or self.pending_text:
            if not self.pending_text:
                self.pending_text.extend(self.places)
                self.next_text = now + 0.08
            self.panes[self.pending_text.popleft()].update_text(data)
        if self.job or (not self.dirty and (now < self.next_art or s.still or s.paused)):
            return
        values = parameters(data, self.places, s, native.stripe_visible(data))
        if self.gpu:
            for name in self.places:
                art = self.panes[name].art
                if art.problem or (art.isVisible() and not art.isValid()):
                    self.fallback = "CPU (OpenGL unavailable)"
                    print(self.fallback, art.problem, file=sys.stderr)
                    self.gpu = False
                    break
        self.accelerated = bool(self.gpu and values[0][0])
        jobs = [
            (name, self.size(name), p)
            for name, p in zip(self.panes, values, strict=True)
            if name in self.places
        ]
        if self.accelerated:
            interval = 1 / 60
            ready = time.perf_counter()
            target = presentation_time(ready, ready if self.dirty else self.next_art, interval)
            self.next_art = target + interval / 2
            for name, _, p in jobs:
                art = self.panes[name].art
                art.params = timed_parameters(p, p[:2], target - data["sampleTime"])
                art.setVisible(True)
                art.update()
        else:
            data = dict(data, pulses=tuple(s.pulses), routes=tuple(s.wanted()))
            self.job = self.pool.submit(self.render, jobs, data)
            interval = 1 / s.fps
            self.next_art = now + interval if self.dirty else max(now, self.next_art + interval)
        self.dirty = False

    def error(self, message):
        self.timer.stop()
        QMessageBox.critical(self.main, APP_NAME, message)
        self.finish(force=True)

    def finish(self, force=False):
        if self.closed:
            return True
        if self.terminal and not force:
            reply = QMessageBox.question(
                self.main,
                "Close workspace?",
                "Closing the workspace stops the running CLI. Close it now?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return False
        self.closed = True
        self.timer.stop()
        self.desktop.stop()
        if self.studio:
            self.studio.close()
        for pane in self.panes.values():
            pane.hide()
        if self.terminal:
            self.terminal.stop()
        self.observer.pool.shutdown(wait=False, cancel_futures=True)
        for pane in self.panes.values():
            if pane.art:
                pane.art.release()
        self.pool.shutdown()
        QApplication.quit()
        return True


def main(argv):
    args = arguments(argv)
    shell.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    configure()
    app = QApplication([sys.argv[0]])
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(QIcon(str(ICON)))
    app.setQuitOnLastWindowClosed(False)
    if not argv:
        chooser = Chooser(args)
        if not chooser.exec():
            return 0
    try:
        workspace = Workspace(args)
    except (OSError, ValueError, RuntimeError) as exc:
        QMessageBox.critical(None, APP_NAME, str(exc))
        return 1
    app.aboutToQuit.connect(lambda: workspace.finish(force=True))
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
