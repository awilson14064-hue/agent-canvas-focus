"""The timing comparison can be verified without a Mac or real session."""

import unittest

from mac.check_rails import overlaps, percentile


class Pacing(unittest.TestCase):
    def test_percentile_nearest_rank(self):
        self.assertEqual(percentile(range(1, 101)), 95)
        self.assertEqual(percentile([4]), 4)
        self.assertIsNone(percentile([]))

    def test_gaps_counted_once(self):
        self.assertEqual(overlaps([(1.0, 1.08)], [(0.96, 1.02), (1.04, 1.09)]), 1)
        self.assertEqual(overlaps([(1.0, 1.08)], [(0.96, 1.002)]), 0)
        self.assertEqual(overlaps([(1.0, 1.08)], []), 0)

    def test_wait_overlapping_several_gaps(self):
        self.assertEqual(
            overlaps([(1, 1.06), (1.06, 1.14), (1.14, 1.2)], [(1.03, 1.13)]), 2
        )
