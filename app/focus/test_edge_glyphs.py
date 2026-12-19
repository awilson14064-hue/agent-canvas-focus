"""Offline tests for the shell frame's ribbon-only glyph pass."""

import unittest

from PIL import Image, ImageChops

if __package__:
    from . import edge_glyphs, shell_art
    from .preferences import DETAILS
else:
    import edge_glyphs
    import shell_art
    from preferences import DETAILS


class EdgeGlyphTests(unittest.TestCase):
    def test_all_details_preserve_outer_line_and_center(self):
        src = shell_art.render("relay", 447, 326, 1.1, targets=(0.25, 0.75))
        shell_art.draw_outer(src, "relay", 1.1, "working", targets=(0.25, 0.75))
        src.paste((41, 222, 22), (17, 17, 430, 309))
        results = set()
        for detail in DETAILS:
            with self.subTest(detail=detail):
                frame = src.copy()
                self.assertIs(edge_glyphs.apply(frame, detail, 1.1), frame)
                results.add(frame.crop((3, 3, 444, 17)).tobytes())
                diff = ImageChops.difference(src, frame)
                if detail == "Smooth":
                    self.assertIsNone(diff.getbbox())
                    continue
                left, top, right, bottom = diff.getbbox()
                self.assertGreaterEqual(min(left, top, 447 - right, 326 - bottom), 3)
                self.assertIsNone(diff.crop((17, 17, 430, 309)).getbbox())
                for box in (
                    (3, 3, 444, 17),
                    (3, 309, 444, 323),
                    (3, 17, 17, 309),
                    (430, 17, 444, 309),
                ):
                    self.assertIsNotNone(diff.crop(box).getbbox())
        self.assertEqual(len(results), len(DETAILS))

    def test_mono_and_phase(self):
        src = shell_art.render("thread", 730, 664, 0.4, mono=True)
        frames = [edge_glyphs.apply(src.copy(), "Letters", t, mono=True) for t in (0, 0, 1)]
        self.assertEqual(frames[0], frames[1])
        self.assertNotEqual(frames[1], frames[2])
        for frame in frames:
            r, g, b = frame.split()
            self.assertEqual(r, g)
            self.assertEqual(g, b)

    def test_ribbons_do_not_light_one_another(self):
        src = Image.new("RGB", (187, 144), (3, 8, 17))
        src.paste((190, 244, 240), (3, 3, 184, 17))
        for detail in DETAILS:
            with self.subTest(detail=detail):
                frame = edge_glyphs.apply(src.copy(), detail, 0)
                self.assertEqual(frame.crop((0, 17, 187, 144)), src.crop((0, 17, 187, 144)))

    def test_smallest_frames(self):
        for size in ((1, 17), (31, 155), (32, 32), (33, 39)):
            src = Image.new("RGB", size, (95, 227, 109))
            for detail in DETAILS:
                frame = edge_glyphs.apply(src.copy(), detail, 0)
                self.assertEqual(frame.size, size)
                if min(size) < 32:
                    self.assertEqual(frame, src)

    def test_invalid_inputs(self):
        for mode, detail, phase in (
            ("L", "Letters", 0),
            ("RGB", "bogus", 0),
            ("RGB", "Shade", float("nan")),
        ):
            with self.assertRaises(ValueError):
                edge_glyphs.apply(Image.new(mode, (73, 67)), detail, phase)


if __name__ == "__main__":
    unittest.main()
