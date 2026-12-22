"""Native Windows smoke test. Uses a temporary synthetic CLI, never a real chat."""

import itertools
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from focus import Workspace, arguments, configure
from preferences import Preferences, config_file
from PySide6.QtCore import QEventLoop, QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from surface import buttons

ID = "11111111-1111-1111-1111-111111111111"
OTHER = "22222222-2222-2222-2222-222222222222"

# Compile a tiny interactive native process with the .NET Framework included
# in Windows. The name exists only in the isolated temporary directory.
FIXTURE = r"""
using System;
using System.IO;
class Fixture {
    static void Main(string[] args) {
        if (args.Length == 1 && args[0] == "--help") { Console.WriteLine("  --no-daemon"); return; }
        if (args.Length != 1 || args[0] != "--no-daemon") return;
        using (var file = new FileStream("sessions/rollout-11111111-1111-1111-1111-111111111111.jsonl",
                          FileMode.Append, FileAccess.Write, FileShare.ReadWrite)) {
            Console.WriteLine("Ready");
            while (true) {
                string input = Console.ReadLine();
                if (input == null || input == "exit") break;
                if (input == "group") Console.WriteLine("MAIN_ONLY");
                if (input == "size") Console.WriteLine("COLUMNS_" + Console.WindowWidth);
            }
        }
    }
}
"""


def fixture(root):
    (root / "sessions").mkdir()
    with sqlite3.connect(root / "state_test.sqlite") as db:
        db.execute("create table threads(id text, rollout_path text, agent_path text)")
        db.execute("create table thread_spawn_edges(child_thread_id text)")
        for ident in (ID, OTHER):
            path = root / "sessions" / f"rollout-{ident}.jsonl"
            db.execute("insert into threads values(?, ?, null)", (ident, "\\\\?\\" + str(path)))
            event = {
                "timestamp": "2026-12-12T00:00:00Z",
                "type": "event_msg",
                "payload": {"type": "task_started", "turn_id": ident},
            }
            path.write_text(json.dumps(event) + "\n")
    db.close()
    source = root / "Fixture.cs"
    source.write_text(FIXTURE)
    exe = root / "codex.exe"
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([csc, "/nologo", f"/out:{exe}", source], cwd=root, check=True)
    return exe


def until(condition, timeout=8):
    end = time.perf_counter() + timeout
    while not condition():
        if time.perf_counter() > end:
            raise AssertionError(f"Timed out at line {sys._getframe(1).f_lineno}")
        # Give the reader and observer threads time outside the GUI test loop.
        QApplication.processEvents()
        time.sleep(0.005)


def select(pane, key):
    for x, y, _label, command in buttons(pane.name, pane.snapshot, *pane.grid):
        if command == key:
            point = QPoint(
                round(pane.x0 + (x + 0.5) * pane.dx), round(pane.y0 + (y + 0.5) * pane.dy)
            )
            QTest.mouseClick(pane, Qt.MouseButton.LeftButton, pos=point)
            return
    raise AssertionError(f"Missing control {key}")


def fast_motion(work):
    """Check that all three panes maintain 2× motion with Busy enabled."""
    work.action("main", "set/energy/2")
    for _ in range(4):
        QTest.keyClick(work.main, Qt.Key.Key_Equal)
    assert work.session.speed == 2 and work.session.energy == "Busy"
    assert work.session.style == "phi"
    QTest.qWait(500)
    frames = {name: [] for name in work.panes}

    def sample(art, rows):
        # Qt may also swap existing artwork to refresh an exposed text layer.
        if art.params is not None and (not rows or rows[-1][1] is not art.params):
            rows.append((time.perf_counter(), art.params))

    for name, pane in work.panes.items():
        pane.art.frameSwapped.connect(lambda a=pane.art, r=frames[name]: sample(a, r))
    loop = QEventLoop()
    QTimer.singleShot(4500, loop.quit)
    loop.exec()
    for name, rows in frames.items():
        assert len(rows) > 10
        gaps = sorted(1000 * (b[0] - a[0]) for a, b in itertools.pairwise(rows))
        steps = [b[1][30] - a[1][30] for a, b in itertools.pairwise(rows)]
        assert min(steps) > 0, f"{name}: repeated or reversed animation clock"
        duration = rows[-1][0] - rows[0][0]
        speed = sum(steps) / duration
        assert abs(speed - 2) < 0.1, (name, speed)
        print(
            f"{name} {speed:.2f}x, {len(gaps) / duration:.2f} GL frames/s, "
            f"p95 {gaps[int(0.95 * len(gaps))]:.1f} ms"
        )


def exercise(work, replay):
    main, side, lower = work.panes.values()
    session = work.session
    until(
        lambda: all(p.isVisible() and p.art and len(p.art.stamps) > 5 for p in work.panes.values())
    )
    assert all(p.geometry().getRect() == work.places[p.name] for p in work.panes.values())
    assert all(work.bounds.contains(p.geometry()) for p in work.panes.values())
    assert work.main.geometry().bottom() == work.bounds.bottom() - 12
    print("Work area", work.bounds.getRect(), "main", work.places["main"])
    assert work.accelerated and side.terminal is lower.terminal is None
    if replay:
        session.index = 2
        session.due = session.clock() + 60
        until(lambda: len(side.snapshot["frames"]) == 3)
        point = QPoint(round(main.x0 + main.dx * 17.5), round(main.y0 + main.dy * 6.5))
        QTest.mouseClick(main, Qt.MouseButton.LeftButton, pos=point)
        assert session.review["seq"] == 2
        assert side.snapshot["review"] == lower.snapshot["review"] == session.review
        # Updating just the changed rows must match a complete repaint.
        for pane in work.panes.values():
            partial = pane.overlay.copy()
            pane.lines = None
            pane.update_text(session.data)
            assert pane.overlay == partial, pane.name
        QTest.keyClick(side, Qt.Key.Key_X)
        assert not session.review
        select(side, "set/insight/2")
        assert session.insight == "Details"
        QTest.keyClick(lower, Qt.Key.Key_Tab)
        assert lower.snapshot["lower"] == "Map"
        session.index = 10  # +00:40, Web fetch
        until(lambda: len(lower.snapshot["frames"]) == 11)
        select(lower, "panel/Guide")
        assert lower.snapshot["lower"] == "Guide"
        assert "developer.mozilla.org" in "".join(lower.lines)
        QTest.keyClick(lower, Qt.Key.Key_Return)
        assert lower.snapshot["guide"] == "flow"
        assert "developer.mozilla.org" in "".join(lower.lines)
        side.pointer(QPoint(100, 100), 64)
        assert session.review["seq"] == 9 and "test_shortcuts.py" in "".join(lower.lines)
        assert "developer.mozilla.org" not in "".join(lower.lines)
        side.pointer(QPoint(100, 100), 65)
        assert session.review is None
        select(lower, "panel/Inside")
        assert "developer.mozilla.org" in "".join(lower.lines)
        QTest.keyClick(main, Qt.Key.Key_4)
    else:
        output = []
        terminal = work.terminal
        terminal.output.connect(output.append)
        until(lambda: session.data["health"] == "connected" and session.data["frames"])
        assert work.observer.source.bound == ID
        assert session.data["frames"][-1]["kind"] == "start"
        assert ID not in str(session.data) and OTHER not in str(session.data)
        surface = terminal.view.focusProxy()
        mods = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
        QTest.keyClick(surface, Qt.Key.Key_4, mods)
        until(lambda: session.style == "phi")
        QTest.keyClicks(surface, "gr")
        QTest.keyClick(side, Qt.Key.Key_L)
        QTest.keyClicks(surface, "oup")
        QTest.keyClick(surface, Qt.Key.Key_Return)
        until(lambda: "MAIN_ONLY" in "".join(output))
        assert "MAIN_ONLY" not in str(session.data) and session.style == "phi"

        def columns():
            import re

            output.clear()
            terminal.input("size\r")
            until(lambda: re.search(r"COLUMNS_\d+\r", "".join(output)))
            return int(re.search(r"COLUMNS_(\d+)", "".join(output))[1])

        width = columns()

    assert Preferences(config_file()).common["style"] == "phi"
    QTest.keyClick(side, Qt.Key.Key_S)
    assert work.studio.isVisible()
    work.studio.change("set/wordmark/3")
    assert session.wordmark == "Turn"
    work.studio.accept()
    QTest.keyClick(side, Qt.Key.Key_Space)
    phase = session.phase
    QTest.qWait(200)
    assert session.paused and session.phase == phase
    QTest.keyClick(side, Qt.Key.Key_Space)
    until(lambda: session.phase > phase)
    original = work.area
    work.arrange(original.adjusted(25, 20, -90, -60))
    QTest.qWait(300)
    if not replay:
        assert columns() < width
    assert all(p.geometry().getRect() == work.places[p.name] for p in work.panes.values())
    QTest.keyClick(side, Qt.Key.Key_N)
    assert not side.isVisible() and not lower.isVisible()
    work.action("main", "n")
    until(lambda: lower.isVisible() and side.isVisible())
    work.arrange(original)
    work.arrange(original.translated(0, 150))
    assert work.area == original and all(
        work.bounds.contains(p.geometry()) for p in work.panes.values()
    )
    work.action("main", "set/wordmark/0")
    work.action("main", "set/edge/1")
    until(lambda: main.background and main.art.isHidden())
    work.action("main", "set/edge/0")
    until(lambda: work.accelerated and main.art.isVisible())
    if replay:
        fast_motion(work)
        QTest.keyClick(main, Qt.Key.Key_Q)
    else:
        terminal.input("exit\r")
    until(lambda: work.closed)
    assert not any(p.isVisible() for p in work.panes.values())
    if not replay:
        assert not terminal.owner.is_running()


def main():
    configure()
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    with tempfile.TemporaryDirectory(prefix="Focus test ") as directory:
        root = Path(directory)
        os.environ.update(
            CODEX_HOME=directory,
            CODEX_THREAD_ID=OTHER,
            AGENT_CANVAS_SETTINGS=str(root / "settings.json"),
        )
        replay = "--demo" in sys.argv
        opts = ["--demo"] if replay else ["--cwd", directory, "--program", str(fixture(root))]
        work = Workspace(arguments(["--hold", *opts]))
        try:
            exercise(work, replay)
        finally:
            work.finish(force=True)
            app.processEvents()
    print(
        "Windows guided replay passed" if replay else "Windows ConPTY and synthetic writer passed"
    )


if __name__ == "__main__":
    main()
