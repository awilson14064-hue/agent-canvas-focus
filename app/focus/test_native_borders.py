"""Geometry and motion tests, run without a terminal or display."""

import unittest
import unicodedata

if __package__:
    from .native_borders import STYLES, border, branch
else:
    from native_borders import STYLES, border, branch


class TerminalArtTests(unittest.TestCase):
    def check_cells(self, cells, w, h):
        points = set()
        for x, y, glyph, level in cells:
            self.assertTrue(0 <= x < w and 0 <= y < h)
            self.assertNotIn((x, y), points)
            points.add((x, y))
            self.assertIn(level, range(4))
            self.assertEqual(len(glyph), 1)
            self.assertTrue(glyph.isprintable())
            self.assertFalse(unicodedata.combining(glyph))
            self.assertNotIn(unicodedata.east_asian_width(glyph), ("W", "F"))
        return points

    def test_outer_ring_only_even_after_tiny_resizes(self):
        for style in STYLES:
            for w, h in (
                (0, 0),
                (0, 4),
                (4, 0),
                (1, 1),
                (1, 7),
                (7, 1),
                (2, 2),
                (3, 4),
                (30, 7),
                (122, 41),
            ):
                with self.subTest(style=style, w=w, h=h):
                    points = self.check_cells(border(style, w, h, 1.35), w, h)
                    self.assertEqual(
                        points,
                        {
                            (x, y)
                            for x in range(w)
                            for y in range(h)
                            if x in (0, w - 1) or y in (0, h - 1)
                        },
                    )

    def test_all_branches_reach_only_valid_targets_without_backtracking(self):
        for style in STYLES:
            for w, h in ((1, 1), (1, 9), (2, 9), (6, 1), (7, 8), (21, 17)):
                with self.subTest(style=style, w=w, h=h):
                    targets = [-1, 0, h // 2, h - 1, h - 1, h]
                    points = self.check_cells(branch(style, w, h, targets, 4.2), w, h)
                    reached = set()
                    pending = [(0, h // 2)]
                    while pending:
                        x, y = pending.pop()
                        if (x, y) in points and (x, y) not in reached:
                            reached.add((x, y))
                            pending.extend([(x, y - 1), (x, y + 1), (x + 1, y)])
                    self.assertEqual(reached, points)
                    for row in (0, h // 2, h - 1):
                        self.assertIn((w - 1, row), reached)
                    if w > 1:
                        self.assertEqual({y for x, y in points if x == w - 1}, {0, h // 2, h - 1})

    def test_empty_dimensions_or_invalid_targets_have_no_connector(self):
        for w, h, targets in (
            (0, 1, [0]),
            (1, 0, [0]),
            (9, 5, []),
            (5, 2, [-1, 2, None, "0", True]),
        ):
            self.assertEqual(list(branch("relay", w, h, targets, 0)), [])

    def test_static_landmarks_and_independent_motion_for_each_style(self):
        for draw, extra in ((border, ()), (branch, ([1, 10],))):
            stills = set()
            for style in STYLES:
                args = (style, 38, 12, *extra)
                quiet = tuple(draw(*args, 0, still=True))
                self.assertEqual(quiet, tuple(draw(*args, 9.8, still=True)))
                stills.add(tuple((x, y, c) for x, y, c, _ in quiet))
                first = tuple(draw(*args, 0.17))
                later = tuple(draw(*args, 0.89))
                self.assertNotEqual(first, later)
                self.assertEqual([cell[:2] for cell in first], [cell[:2] for cell in later])
                self.assertEqual(first, tuple(draw(*args, 0.17)))
            self.assertEqual(len(stills), len(STYLES))

    def test_pulses_advance_toward_outlets(self):
        for style in STYLES:

            def head(phase):
                return max(x for x, y, c, level in branch(style, 26, 5, [2], phase) if level == 3)

            self.assertGreater(head(0.9), head(0.4))


if __name__ == "__main__":
    unittest.main()
