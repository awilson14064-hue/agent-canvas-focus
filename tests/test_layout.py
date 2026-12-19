import importlib.util
from pathlib import Path
import unittest


SPEC = importlib.util.spec_from_file_location("cluster_layout", Path(__file__).resolve().parents[1] / "layout.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
layout = module.layout
interpolate_rect = module.interpolate_rect


class LayoutTests(unittest.TestCase):
    def assert_cluster(self, area, count, gap=12):
        ids = ["director", *[f"agent-{n}" for n in range(1, count)]]
        result = layout(area, ids, gap)
        self.assertEqual(list(result), ids)
        self.assertEqual(result, layout(area, iter(ids), gap))
        ax, ay, aw, ah = area
        for ident, (x, y, w, h) in result.items():
            self.assertGreaterEqual(x, ax + gap, ident)
            self.assertGreaterEqual(y, ay + gap, ident)
            self.assertLessEqual(x + w, ax + aw - gap, ident)
            self.assertLessEqual(y + h, ay + ah - gap, ident)
            self.assertGreaterEqual(w, module.MIN_WIDTH, ident)
            self.assertGreaterEqual(h, module.MIN_HEIGHT, ident)
            self.assertTrue(all(type(v) is int for v in result[ident]))
        values = list(result.values())
        director_area = values[0][2] * values[0][3]
        for rect in values[1:]:
            self.assertGreaterEqual(director_area, rect[2] * rect[3])
        for index, a in enumerate(values):
            for b in values[index + 1:]:
                separated = (a[0] + a[2] + gap <= b[0] or b[0] + b[2] + gap <= a[0]
                             or a[1] + a[3] + gap <= b[1] or b[1] + b[3] + gap <= a[1])
                self.assertTrue(separated, (a, b))
        return result

    def test_supported_counts_and_screen_sizes(self):
        for area in [(0, 0, 1600, 900), (67, 32, 3773, 2128), (-3840, 32, 3840, 2160)]:
            for count in range(1, 10):
                with self.subTest(area=area, count=count):
                    self.assert_cluster(area, count)

    def test_single_uses_inset_workarea(self):
        self.assertEqual(layout((67, 32, 3773, 2128), ["director"]), {"director": (79, 44, 3749, 2104)})

    def test_director_proportions(self):
        for count, fraction in [(2, .62), (3, .62), (4, .58), (5, .50), (9, .50)]:
            with self.subTest(count=count):
                result = self.assert_cluster((0, 0, 3840, 2160), count)
                self.assertAlmostEqual(result["director"][2] / (3840 - 36), fraction, delta=.001)

    def test_odd_agent_last_row_spans_two_columns(self):
        result = self.assert_cluster((0, 0, 1600, 900), 6)
        a, b, last = result["agent-1"], result["agent-2"], result["agent-5"]
        self.assertEqual(last[0], a[0])
        self.assertEqual(last[2], a[2] + 12 + b[2])

    def test_minimum_geometry_and_zero_gap(self):
        self.assert_cluster((0, 0, 640, 180), 2, gap=0)
        self.assert_cluster((0, 0, 1008, 780), 9, gap=12)

    def test_invalid_geometry(self):
        for area in [(0, 0, 0, 900), (0, 0, 1600, -1), (0, 0, 1600.0, 900),
                     (0, 0, 1600), "abcd", (False, 0, 1600, 900)]:
            with self.subTest(area=area), self.assertRaises(ValueError):
                layout(area, ["director"])
        for area, count in [((0, 0, 320, 180), 1), ((0, 0, 660, 900), 2),
                            ((0, 0, 1600, 700), 9), ((0, 0, 990, 900), 9)]:
            with self.subTest(area=area, count=count), self.assertRaises(ValueError):
                layout(area, [str(n) for n in range(count)])
        for gap in [-1, True, 2.5]:
            with self.subTest(gap=gap), self.assertRaises(ValueError):
                layout((0, 0, 1600, 900), ["director"], gap)

    def test_invalid_ids(self):
        for ids in [[], ["director"] * 2, [""], ["  "], [1], "director", None, [str(n) for n in range(10)]]:
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                layout((0, 0, 3840, 2160), ids)

    def test_interpolation_endpoints_clamping_and_easing(self):
        start, end = (0, 0, 1000, 600), (200, 100, 400, 200)
        self.assertEqual(interpolate_rect(start, end, -1), start)
        self.assertEqual(interpolate_rect(start, end, 0), start)
        self.assertEqual(interpolate_rect(start, end, 1), end)
        self.assertEqual(interpolate_rect(start, end, 2), end)
        self.assertEqual(interpolate_rect(start, end, .5), (100, 50, 700, 400))
        self.assertLess(interpolate_rect(start, end, .1)[0], 20)
        for t in [float("nan"), float("inf"), True, "0.5"]:
            with self.subTest(t=t), self.assertRaises(ValueError):
                interpolate_rect(start, end, t)


if __name__ == "__main__":
    unittest.main()
