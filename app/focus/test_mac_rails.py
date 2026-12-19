"""Offline checks for the Mac presentation clocks and timing readout."""

import json
import tempfile
import time
import unittest
from pathlib import Path

import mac_rails
from test_native import make_session


class Rails(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.places = {
            "main": (0, 0, 870, 850),
            "activity": (880, 0, 530, 420),
            "progress": (880, 430, 530, 420),
        }
        self.s = make_session(hold=True)
        self.data = self.s.update(self.s.epoch + 4)

    def params(self):
        mac_rails.publish(self.path, self.data, self.places, self.s, True)
        return json.loads((self.path / "rails.json").read_text())[1]

    def test_shared_clock_and_roles(self):
        params = self.params()
        self.assertEqual(len({tuple(p[2:6]) for p in params}), 1)
        self.assertEqual([p[6] for p in params], [0, 1, 2])
        self.assertEqual([p[18] for p in params], [0, 0, 1])
        self.assertEqual(params[0][23:25], [210 / 850, 640 / 850])
        self.assertNotIn("public", (self.path / "rails.json").read_text())

    def test_pause_and_fallbacks(self):
        self.data["paused"] = True
        self.assertTrue(all(p[3] == p[5] == 0 for p in self.params()))
        for key, val in [("edge", "Braille"), ("background", "Pack")]:
            self.data = self.s.update(self.s.epoch + 5)
            self.data[key] = val
            self.assertFalse(any(p[0] for p in self.params()))

    def test_phi_and_center(self):
        self.data.update(
            style="phi",
            inner="Match",
            wordmark="Tilt",
            arrangement="Drift",
            speed=1.5,
            strength=2.0,
            background="Flow",
            detail="Edges",
        )
        self.s.pulses.append(("progress", 1.2))
        main, side, other = self.params()
        self.assertEqual(len(main), 36)
        self.assertEqual((main[7], main[25]), (3, 3))
        self.assertEqual(main[27:], [2.0, 6, 2, self.data["phase"], 3, 0, 1.5, 1.2, 1])
        self.assertEqual(side[28], 7)
        self.assertEqual(other[28], 7)
        self.data.update(placement="All", inner="orbit")
        self.assertTrue(all(p[28] == 6 and p[25] == 1 for p in self.params()))

    def test_static_art_keeps_metal(self):
        self.data["still"] = True
        for p in self.params():
            self.assertEqual(p[0], 1)
            self.assertEqual(p[2:6], [0, 0, 0, 0])
            self.assertEqual((p[16], p[30], p[33]), (0, 0, 0))

    def test_report_uses_slowest_pane(self):
        now = time.monotonic()
        for folder, hz in [(self.path, 60), (self.path / "1", 40)]:
            folder.mkdir(exist_ok=True)
            (folder / "presented.json").write_text(
                json.dumps([now - i / hz for i in range(299, -1, -1)])
            )
        self.assertIn("40.0 fps", mac_rails.performance(self.path))
