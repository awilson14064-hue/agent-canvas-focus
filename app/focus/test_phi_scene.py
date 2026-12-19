"""Portable rendering checks for the Mac Phi geometry."""
import unittest

from PIL import Image
import phi_scene
import shell_art
from native import phi_active, render_shell
from test_native import make_session


class PhiTests(unittest.TestCase):
    def test_bands_and_hinges(self):
        hinges = list(phi_scene.plates(3.5, phi_scene.STEP))
        self.assertEqual(len(hinges), 26)
        for i, (pin, tip, ridge, wing, *_) in enumerate(hinges):
            radius = 0.315 if i < 5 else 0.512 if i < 13 else 0.717
            self.assertAlmostEqual(abs(pin), radius, delta=0.0321)
            self.assertAlmostEqual(((tip-pin) / wing).real, 0)
            self.assertAlmostEqual((ridge-pin) / (tip-pin), 0.418)

    def test_field_changes_with_role_and_time(self):
        def sample(t, role):
            image = Image.new("RGB", (320, 240))
            phi_scene.paint(image, t, role, shell_art.PALETTES["working"], 1)
            self.assertIsNotNone(image.getbbox())
            return image.tobytes()

        frames = {sample(t, r) for r in ("main", "activity", "progress") for t in (0, 3)}
        self.assertEqual(len(frames), 6)

    def test_inner_override_and_still_clock(self):
        session = make_session(hold=True)
        session.key("main", "4")
        view = session.update(session.epoch)
        view.update(wordmark="Off", light="Off", react=False)
        self.assertTrue(phi_active(view))
        self.assertFalse(phi_active(dict(view, inner="orbit")))
        for bg in ("Plain", "Pack"):
            self.assertFalse(phi_active(dict(view, background=bg)))

        def center(bg, t):
            data = dict(view, style="relay", inner="phi", background=bg)
            frame = render_shell((0, 0, 480, 360), data, (), t)
            return frame.crop((120, 70, 360, 290)).tobytes()

        self.assertEqual(center("Still", 0), center("Still", 2))
        self.assertNotEqual(center("Still", 0), center("Plain", 0))
        self.assertNotEqual(center("Flow", 0), center("Flow", 2))
