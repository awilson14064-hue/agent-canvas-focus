"""Offline checks for the native veRn artwork. No live window or source."""

import unittest

import numpy as np
from PIL import Image

if __package__:
    from . import shell_art, wordmark
else:
    import shell_art
    import wordmark


class WordmarkTests(unittest.TestCase):
    def test_all_scenes_preserve_existing_borders_and_branches(self):
        self.assertEqual(wordmark.VARIANTS, ("Beam", "Halo", "Matrix", "Turn", "Checkers", "Tide", "Tilt"))
        for w, h in ((730, 664), (447, 326)):
            frame = shell_art.render("thread", w, h, 2, targets=(0.25, 0.75))
            before = np.asarray(frame)
            for variant in wordmark.VARIANTS:
                result = wordmark.composite(frame, variant, 2)
                self.assertEqual(result.mode, "RGB")
                self.assertEqual(result.size, frame.size)
                pixels = np.asarray(result)
                changed = (pixels != before).any(axis=2)
                self.assertFalse(changed[:, :32].any() or changed[:, -32:].any())
                self.assertFalse(changed[:32].any() or changed[-32:].any())
                self.assertGreater(changed.sum(), w * 4)
                self.assertLess(int(pixels[changed].max()), 118)
                np.testing.assert_array_equal(np.asarray(frame), before)

    def test_motion_and_reduced_motion_are_repeatable(self):
        frame = Image.new("RGB", (447, 326), (3, 8, 17))
        samples = set()
        for variant in wordmark.VARIANTS:

            def draw(t, still=False):
                return wordmark.composite(frame, variant, t, still=still).tobytes()

            samples.add(draw(0))
            self.assertNotEqual(draw(0.2), draw(0.6))
            self.assertEqual(draw(0), draw(23, True))
            self.assertEqual(draw(1), draw(1))
        self.assertEqual(len(samples), len(wordmark.VARIANTS))

    def test_status_palette_and_mono_do_not_leak_color(self):
        frame = Image.new("RGB", (447, 326))
        for variant in wordmark.VARIANTS:
            colors = set()
            for state in ("working", "waiting", "attention", "complete"):
                rgb = wordmark.composite(frame, variant, 2, state, palette="iris")
                colors.add(rgb.tobytes())
                gray = np.asarray(wordmark.composite(frame, variant, 2, state, mono=True))
                np.testing.assert_array_equal(gray[..., 0], gray[..., 1])
                np.testing.assert_array_equal(gray[..., 1], gray[..., 2])
            self.assertEqual(len(colors), 4)
            self.assertEqual(
                wordmark.composite(frame, variant, 1, strength=0).tobytes(), frame.tobytes()
            )

    def test_turn_releases_full_size_buffers_without_cyclic_gc(self):
        import gc
        import weakref
        from unittest.mock import patch

        references = []
        allocate = Image.new

        def observe(mode, size, *args, **kwargs):
            image = allocate(mode, size, *args, **kwargs)
            if mode == "L" and size == (640, 320):
                references.append(weakref.ref(image))
            return image

        enabled = gc.isenabled()
        gc.disable()
        try:
            with patch.object(Image, "new", observe):
                for phase in (0.1, 2.5, 3.6, 4.7, 8.3):
                    wordmark._turn(320, 160, phase)
                    self.assertTrue(references)
                    self.assertTrue(all(ref() is None for ref in references))
        finally:
            if enabled:
                gc.enable()

    def test_turn_is_periodic_and_dwells_at_the_front(self):
        frame = Image.new("RGB", (440, 320))
        self.assertEqual(
            wordmark.composite(frame, "Turn", 0).tobytes(),
            wordmark.composite(frame, "Turn", 10).tobytes(),
        )
        angle = wordmark._turn_angle
        self.assertLess(angle(1) - angle(0), angle(5) - angle(4))
        self.assertTrue(all(angle(i / 10) < angle((i + 1) / 10) for i in range(99)))

    def test_projected_back_cap_is_mirrored_and_walls_have_real_depth(self):
        front = np.asarray(wordmark._turn(600, 300, 0))
        back = np.asarray(wordmark._turn(600, 300, 5))[:, ::-1]
        overlap = (front > 12) & (back > 12)
        union = (front > 12) | (back > 12)
        self.assertGreater(overlap.sum() / union.sum(), 0.94)
        self.assertLess(back[overlap].mean(), front[overlap].mean())
        lo, hi = 0.0, 5.0
        for _ in range(32):
            mid = (lo + hi) / 2
            if wordmark._turn_angle(mid) < np.pi / 2:
                lo = mid
            else:
                hi = mid
        # A single rotating plane would disappear here. The nearest side wall
        # occludes the other letters, and perspective increases its height.
        edge = wordmark._turn(600, 300, mid)
        left, top, right, bottom = edge.getbbox()
        self.assertTrue(35 < right - left < 70)
        self.assertGreater(bottom - top, np.count_nonzero(front.max(axis=1)))
        self.assertTrue((np.asarray(edge)[105:195, 285:315] > 20).all())

    def test_detail_encoder_receives_grayscale_before_tint(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        import sys

        seen = []

        def encode(ink, detail, t):
            seen.append((ink.mode, detail, t))
            return Image.new("L", ink.size)

        frame = Image.new("RGB", (380, 260), (4, 7, 15))
        key = wordmark.__package__ + ".glyphs" if wordmark.__package__ else "glyphs"
        with patch.dict(sys.modules, {key: SimpleNamespace(encode=encode)}):
            for variant in wordmark.VARIANTS:
                image = wordmark.composite(frame, variant, 1.75, detail="Braille")
                self.assertEqual(image.tobytes(), frame.tobytes())
            wordmark.composite(frame, "Turn", 9, still=True, detail="ASCII")
            wordmark.composite(frame, "Turn", 9)
            wordmark.composite(frame, "Tide", 14, detail="Letters")
        self.assertEqual(
            seen, [("L", "Braille", 1.75)] * len(wordmark.VARIANTS) + [("L", "ASCII", 0.0), ("L", "Letters", 14.0)]
        )

    def test_light_stays_centered_when_resized_above_the_sampling_limit(self):
        for width, height in ((447, 326), (1065, 920)):
            frame = Image.new("RGB", (width, height))
            for name in ("Turn", "Beam"):
                painted = wordmark.composite(frame, name, 0)
                left, top, right, bottom = painted.getbbox()
                self.assertLessEqual(abs(left + right - width), width * 0.09)
                self.assertLessEqual(abs(top + bottom - height), height * 0.09)
                self.assertGreater(right - left, width * 0.65)
                self.assertIsNone(frame.getbbox())

    def test_new_scene_loops_join_without_a_jump(self):
        frame = Image.new("RGB", (447, 326))
        for name, period in (("Checkers", 8), ("Tide", 12), ("Tilt", 10)):
            with self.subTest(scene=name):
                start = wordmark.composite(frame, name, 0)
                end = wordmark.composite(frame, name, period)
                self.assertEqual(start.tobytes(), end.tobytes())
                last = wordmark.composite(frame, name, period - 0.001)
                delta = np.abs(np.asarray(start, dtype=int) - np.asarray(last))
                self.assertLess(float(delta.mean()), 0.1)

    def test_owned_rgb_frames_match_the_default_independent_result(self):
        original = Image.new("RGB", (383, 294), (3, 8, 17))
        for name in wordmark.VARIANTS:
            private = original.copy()
            expected = wordmark.composite(private, name, 1.25)
            self.assertIsNot(expected, private)
            self.assertEqual(private.tobytes(), original.tobytes())
            actual = wordmark.composite(private, name, 1.25, in_place=True)
            self.assertIs(actual, private)
            self.assertEqual(expected.tobytes(), actual.tobytes())
        with self.assertRaises(ValueError):
            wordmark.composite(original.convert("RGBA"), "Tilt", 1.25, in_place=True)

    def test_tilt_exposes_opposite_walls_without_going_edge_on(self):
        poses = [wordmark._tilt_pose(t) for t in (0, 2.5, 5, 7.5)]
        for axis in zip(*poses):
            self.assertLess(min(axis), 0)
            self.assertGreater(max(axis), 0)
        for t in (0, 2.5, 5, 7.5):
            box = wordmark._tilt(360, 180, t).getbbox()
            left, top, right, bottom = box
            self.assertGreater(right - left, 0.60 * 360)
            self.assertGreater(top, 0)
            self.assertLess(bottom, 180)

    def test_resize_and_invalid_inputs(self):
        small = Image.new("RGB", (90, 70), "black")
        self.assertEqual(small.tobytes(), wordmark.composite(small, "Beam", 0).tobytes())
        with self.assertRaises(ValueError):
            wordmark.composite(small, "Unsupported", 0)
        with self.assertRaises(ValueError):
            wordmark.composite(small, "Matrix", float("nan"))


if __name__ == "__main__":
    unittest.main()
