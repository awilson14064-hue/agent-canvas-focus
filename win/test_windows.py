"""Offline tests using synthetic, local evidence only."""

import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from itertools import pairwise
from pathlib import Path
from unittest.mock import Mock, patch

if os.name != "nt":
    raise unittest.SkipTest("Windows host tests")

import psutil
import pythoncom
from branding import APP_ID, APP_NAME, DESCRIPTION, ICON
from focus import arguments, native
from gl_scene import timed_parameters
from graphics import presentation_time
from install import build, shortcut
from live import Live, _writers, indexed_root
from PySide6.QtCore import QRect
from PySide6.QtGui import QImageReader
from win32com.propsys import propsys, pscon
from win32com.shell import shell
from workarea import constrain, inset_taskbar

FIRST = "11111111-1111-1111-1111-111111111111"
SECOND = "22222222-2222-2222-2222-222222222222"


class MotionTests(unittest.TestCase):
    def test_tick_jitter_does_not_change_fast_animation_steps(self):
        interval = 1 / 60
        deadline = 120.0
        times = []
        for late in (0.0, 0.002, 0.007, 0.001, 0.005):
            ready = deadline + late
            target = presentation_time(ready, deadline, interval)
            params = [0.0] * 36
            params[2:6] = [ready * 2.64, 2.64, ready * 2.64, 2.64]
            params[30], params[33] = ready * 2, 2
            projected = timed_parameters(params, (100, 200), target - ready)
            times.append(projected[30])
            self.assertAlmostEqual(projected[2], target * 2.64)
            self.assertAlmostEqual(projected[4], target * 2.64)
            deadline = target + interval / 2
        for a, b in pairwise(times):
            self.assertAlmostEqual(b - a, 2 * interval)
        self.assertEqual(presentation_time(150, deadline, interval), 150)

    def test_fast_motion_and_replay_use_one_clock(self):
        clock = Mock(return_value=1250.0)
        session = native.Session(None, arguments(["--demo"]), clock=clock)
        session.speed = 2.0
        session.update(clock())
        for step in range(1, 9):
            clock.return_value = 1250.0 + step / 240
            data = session.update(clock())
            self.assertAlmostEqual(data["phase"], step / 120)
        for key in (" ", " ", "d", "r"):
            session.key("main", key)
            self.assertAlmostEqual(session.due, clock() + 3)


class LauncherTests(unittest.TestCase):
    def test_icon_has_small_and_high_dpi_frames(self):
        reader = QImageReader(str(ICON))
        sizes = set()
        while reader.canRead():
            frame = reader.read()
            self.assertFalse(frame.isNull())
            self.assertEqual(frame.width(), frame.height())
            sizes.add(frame.width())
            if not reader.jumpToNextImage():
                break
        self.assertTrue({16, 20, 24, 32, 48, 64, 80, 256} <= sizes, sizes)

    def test_install_twice_preserves_launch_identity(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="Canvas test ")))
        exe = build(folder)
        path = folder / f"{APP_NAME}.lnk"
        shortcut(path, exe)
        shortcut(path, exe)
        with self.assertRaises(FileExistsError):
            shortcut(path, folder / "other.exe")
        link = pythoncom.CoCreateInstance(
            shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink
        )
        link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(path))
        self.assertEqual(Path(link.GetPath(shell.SLGP_RAWPATH)[0]), exe)
        self.assertEqual(link.GetIconLocation(), (str(exe), 0))
        self.assertEqual(link.GetDescription(), DESCRIPTION)
        store = link.QueryInterface(propsys.IID_IPropertyStore)
        self.assertEqual(store.GetValue(pscon.PKEY_AppUserModel_ID).GetValue(), APP_ID)


class WorkAreaTests(unittest.TestCase):
    def test_auto_hide_high_dpi_and_visible_bar(self):
        screen = QRect(0, 0, 1536, 864)
        work = QRect(0, 0, 1536, 816)
        for y in (1020, 1078):
            bar = 3, (0, y, 1920, y + 60)
            self.assertEqual(inset_taskbar(screen, screen, 1.25, bar), work)
            self.assertEqual(inset_taskbar(screen, work, 1.25, bar), work)
        self.assertEqual(constrain(screen.translated(0, 65), work), work)

    def test_left_top_right_and_other_reserved_space(self):
        screen = QRect(0, 0, 1600, 900)
        available = QRect(0, 0, 1600, 850)
        for edge, bar, rect in [
            (0, (0, 0, 72, 900), QRect(72, 0, 1528, 850)),
            (1, (0, 0, 1600, 52), QRect(0, 52, 1600, 798)),
            (2, (1528, 0, 1600, 900), QRect(0, 0, 1528, 850)),
        ]:
            self.assertEqual(inset_taskbar(screen, available, 1, (edge, bar)), rect)
        self.assertEqual(inset_taskbar(screen, available, 1, None), available)


class BindingTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.sessions = self.root / "sessions"
        self.sessions.mkdir()
        self.paths = [self.sessions / f"rollout-{ident}.jsonl" for ident in (FIRST, SECOND)]
        self.db = self.enterContext(closing(sqlite3.connect(self.root / "state_test.sqlite")))
        self.db.execute("create table threads(id text, rollout_path text, agent_path text)")
        self.db.execute("create table thread_spawn_edges(child_thread_id text)")
        for ident, path in zip((FIRST, SECOND), self.paths, strict=True):
            self.db.execute("insert into threads values(?, ?, null)", (ident, str(path)))
            path.touch()
        self.db.commit()

    def test_writer_requires_write_access_and_expected_root(self):
        proc = psutil.Process()
        with self.paths[0].open("rb"), self.paths[1].open("ab"):
            self.assertEqual(set(_writers(proc, self.sessions)), {self.paths[1]})
            self.assertEqual(list(_writers(proc, self.root / "elsewhere")), [])
        self.assertEqual(list(_writers(proc, self.sessions)), [])

    def test_multiple_roots_and_helpers(self):
        self.assertIsNone(indexed_root(self.root, self.paths))
        self.db.execute("insert into thread_spawn_edges values(?)", (SECOND,))
        self.db.commit()
        self.assertEqual(indexed_root(self.root, self.paths), FIRST)
        self.assertIsNone(indexed_root(self.root, self.paths[1:]))

    def test_no_inherited_session_or_shell_link(self):
        with patch.dict(os.environ, CODEX_HOME=str(self.root), CODEX_THREAD_ID=FIRST):
            cli = Live(["codex.exe", "--no-daemon"])
            self.assertEqual(cli.snapshot()["health"], "unlinked")
            self.assertEqual(Live(["powershell.exe"]).snapshot()["health"], "unlinked")
            self.assertTrue(arguments(["--demo"]).watch)

    def test_claude_generated_id_must_be_unique_and_alive(self):
        with patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(self.root)):
            cli = Live(["claude.exe"])
        self.assertEqual(cli.argv[1:], ["--session-id", cli.ident])
        cli.owner = Mock()
        for directory in ("a", "b"):
            path = self.root / "projects" / directory / (cli.ident + ".jsonl")
            path.parent.mkdir(parents=True)
            path.touch()
            if directory == "a":
                self.assertEqual(cli._resolve(), path)
        self.assertIsNone(cli._resolve())
        path.unlink()
        cli.owner.is_running.return_value = False
        self.assertIsNone(cli._resolve())


if __name__ == "__main__":
    unittest.main()
