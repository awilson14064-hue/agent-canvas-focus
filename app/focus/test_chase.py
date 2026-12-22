"""Offline checks on unlit RGB canvases isolate the optional traveling light."""

import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

if __package__:
    from . import chase
    from .preferences import STYLES
else:
    import chase
    from preferences import STYLES


class ChaseTests(unittest.TestCase):
    def test_circuit_has_three_connected_pulses(self):
        profile = np.array([chase._circuit_gain(u) for u in np.linspace(0, 1, 1001)])
        self.assertLess(np.abs(np.diff(profile)).max(), 0.01)
        self.assertGreater(profile.min(), 0.4)
        self.assertEqual(np.count_nonzero(np.diff((profile > 0.8).astype(int)) == 1), 2)
        self.assertEqual(profile[0], 1)

    def render(self, phase, role="main", size=(480, 320), style="relay", state="working", **kwargs):
        options = dict(
            mode="Comet",
            energy="Balanced",
            role=role,
            routes=("activity", "progress"),
            targets=(0.25, 0.75) if role == "main" else (0.5,),
            mono=False,
            palette=None,
            still=False,
        )
        options.update(kwargs)
        image = Image.new("RGB", size)
        result = chase.draw(image, style, phase, state, **options)
        self.assertIs(result, image)
        return image

    def test_inactive_and_unvisited_surfaces_are_untouched(self):
        self.assertIsNone(self.render(0.6, mode="Off").getbbox())
        self.assertIsNone(self.render(0.6, still=True).getbbox())
        self.assertIsNone(self.render(0.6, "activity").getbbox())
        self.assertIsNone(self.render(0.6, "progress").getbbox())
        self.assertIsNone(self.render(0.6, size=(20, 30)).getbbox())

    def test_every_nonworking_state_removes_the_entire_trail_on_all_panes(self):
        for mode in chase.MODES[1:]:
            for phase, role in ((0.5, "main"), (3.2, "activity"), (5.2, "progress")):
                for state in ("complete", "idle", "waiting", "attention", "unknown"):
                    with self.subTest(mode=mode, role=role, state=state):
                        self.assertIsNone(
                            self.render(phase, role, state=state, mode=mode).getbbox()
                        )

    def test_one_chase_visits_both_sides_with_main_between(self):
        routes = ("activity", "progress")
        for phase, role in (
            (0.5, "main"),
            (3.2, "activity"),
            (4.3, "main"),
            (5.2, "progress"),
            (6.5, "main"),
        ):
            expected = None if role == "main" else role
            self.assertEqual(chase.visiting(phase, routes), expected)
            for pane in ("main", *routes):
                lit = self.render(phase, pane).getbbox() is not None
                self.assertEqual(lit, pane == role, (phase, pane))

    def test_handoff_uses_right_port_and_mirrored_left_port(self):
        for when, role, row in ((2.68, "activity", 80), (4.59, "progress", 240)):
            side = self.render(when, role, size=(510, 250))
            self.assertIsNotNone(side.crop((0, 115, 20, 135)).getbbox())
            self.assertIsNone(side.crop((50, 0, 510, 250)).getbbox())
            main = self.render(when)
            self.assertIsNotNone(main.crop((466, row - 9, 480, row + 9)).getbbox())
            self.assertEqual(chase.visiting(when + 1.36, ("activity", "progress")), role)

    def test_solo_loops_and_one_side_replaces_two(self):
        for phase in (0, 0.4, 2.35, 2.9, 4.4):
            self.assertIsNotNone(self.render(phase, routes=(), targets=()).getbbox())
            self.assertIsNone(chase.visiting(phase, ()))
        self.assertEqual(chase.visiting(3.2, ("progress",)), "progress")
        self.assertIsNone(chase.visiting(5.2, ("progress",)))
        main = self.render(2.68, targets=(0.42,), routes=("progress",))
        self.assertIsNotNone(main.crop((466, 126, 480, 142)).getbbox())

    def test_styles_and_modes_are_distinct_and_stay_out_of_the_reading_area(self):
        looks = set()
        for style in STYLES:
            for mode in chase.MODES[1:]:
                image = self.render(0.61, mode=mode, style=style)
                self.assertIsNone(image.crop((32, 32, 448, 288)).getbbox())
                self.assertIsNotNone(image.getbbox())
                looks.add(image.tobytes())
        self.assertEqual(len(looks), len(STYLES) * (len(chase.MODES) - 1))

    def test_full_and_solo_cycles_keep_the_incoming_tail_at_phase_zero(self):
        for routes, targets in (((), ()), (("activity", "progress"), (0.25, 0.75))):
            for mode in chase.MODES[1:]:
                opts = dict(mode=mode, routes=routes, targets=targets)
                before = np.asarray(self.render(-0.00001, **opts), dtype="f")
                after = np.asarray(self.render(0.00001, **opts), dtype="f")
                self.assertLess(np.abs(after - before).sum(), before.sum() * 0.03)

    def test_every_corner_and_both_directions_stay_in_the_gutter(self):
        for role, start, duration in (
            ("main", 0, 2.35),
            ("activity", 2.732, 1.14),
            ("progress", 4.636, 1.14),
        ):
            for quarter in range(4):
                phase = start + duration * (quarter + 0.5) / 4
                image = self.render(phase, role, size=(320, 320), style="thread")
                self.assertIsNotNone(image.getbbox())
                self.assertIsNone(image.crop((32, 32, 288, 288)).getbbox())

    def test_wake_eases_between_crossings_with_a_fixed_tip(self):
        samples = np.linspace(0, chase._TAIL, 129)
        counts = set()
        for phase in np.linspace(0, 5, 15):
            offset = chase._braid(samples, phase, 0, 4)
            self.assertAlmostEqual(offset[0], 0)
            self.assertAlmostEqual(offset[-1], 0)
            # Changes over one millisecond are subpixel between patterns.
            next_offset = chase._braid(samples, phase + 0.001, 0, 4)
            self.assertLess(np.max(np.abs(offset - next_offset)), 0.05)
            counts.add(np.count_nonzero(offset[:-1] * offset[1:] < 0))
        self.assertGreaterEqual(max(counts) - min(counts), 2)

    def test_wake_changes_between_laps_without_moving_the_head(self):
        for mode in chase.MODES[1:]:

            def sample(phase, **kwargs):
                with patch.object(chase, "_light", wraps=chase._light) as glint:
                    image = self.render(phase, style="orbit", mode=mode, rail_phase=1.2, **kwargs)
                head = glint.call_args_list[0].args[1:3]
                return head, image.tobytes()

            head, first = sample(0.68, routes=(), targets=())
            again, second = sample(0.68 + chase._LAP, routes=(), targets=())
            np.testing.assert_allclose(head, again)
            self.assertNotEqual(first, second)
            # The same part of the main lap takes the same time in any layout.
            together, _ = sample(0.68, energy="Busy")
            np.testing.assert_allclose(head, together)

    def test_rail_phase_tracks_border_independently(self):
        first = self.render(0.68, style="orbit", rail_phase=0.68)
        self.assertEqual(first.tobytes(), self.render(0.68, style="orbit").tobytes())
        other = self.render(0.68, style="orbit", rail_phase=4.2)
        self.assertNotEqual(first.tobytes(), other.tobytes())
        for clock in (0, 4.2):
            self.assertIsNotNone(self.render(3.2, "activity", rail_phase=clock).getbbox())
            self.assertIsNone(self.render(3.2, "progress", rail_phase=clock).getbbox())

    def test_energy_only_changes_brightness_and_mono_overrides_palette(self):
        values = []
        for energy in ("Ambient", "Balanced", "Busy"):
            pixels = np.asarray(self.render(0.69, energy=energy))
            values.append(pixels.sum())
        self.assertTrue(values[0] < values[1] < values[2])
        for phase in (0.69, 2.6):
            first = np.asarray(self.render(phase, mono=True, palette="iris"))
            other = np.asarray(self.render(phase, mono=True, palette="ember"))
            np.testing.assert_array_equal(first, other)
            np.testing.assert_array_equal(first[..., 0], first[..., 1])
            np.testing.assert_array_equal(first[..., 1], first[..., 2])
        self.assertNotEqual(
            self.render(0.61).tobytes(), self.render(0.61, state="waiting").tobytes()
        )


if __name__ == "__main__":
    unittest.main()
