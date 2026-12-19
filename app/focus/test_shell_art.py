"""Offline image checks. No display, application launch or file output."""

import unittest

import numpy as np
from PIL import Image

if __package__:
    from .shell_art import (
        PALETTE_NAMES,
        PALETTES,
        STYLES,
        _phi_fold,
        composite_field,
        draw_outer,
        field,
        render,
    )
else:
    from shell_art import (
        PALETTE_NAMES,
        PALETTES,
        STYLES,
        _phi_fold,
        composite_field,
        draw_outer,
        field,
        render,
    )


class ShellArtTests(unittest.TestCase):
    def test_four_distinct_rgb_borders_with_a_readable_center(self):
        self.assertEqual(STYLES, ("relay", "orbit", "thread", "phi"))
        for w, h in ((1000, 640), (1440, 900)):
            samples = set()
            for style in STYLES:
                image = render(style, w, h, 1.2, targets=(0.25, 0.75))
                self.assertIsInstance(image, Image.Image)
                self.assertEqual(image.mode, "RGB")
                self.assertEqual(image.size, (w, h))
                pixels = np.asarray(image)
                center = pixels[40:-40, 48:-48]
                self.assertLessEqual(int(center.max()), 26)
                self.assertLess(float(center.mean()), 12)
                self.assertGreater(float(center.std(axis=(0, 1)).max()), 0)
                for edge in (pixels[:24], pixels[-24:], pixels[:, :24], pixels[:, -24:]):
                    self.assertGreater(int(edge.max()), 120)
                samples.add(pixels[:24, 30:310].tobytes())
            self.assertEqual(len(samples), len(STYLES))

    def test_phi_folds_keep_fibonacci_hinges_fixed_and_join_across_wrap(self):
        pins = np.cumsum([0, 5, 8, 13, 21, 34, 55, 89])
        midpoints = (pins[:-1] + pins[1:]) / 2
        length = pins[-1] * 3
        for t in (0.0, 1.5):
            rise, distance = _phi_fold(pins, length, t)
            np.testing.assert_array_equal(rise, 0)
            np.testing.assert_array_equal(distance, 0)
            rise, distance = _phi_fold(midpoints, length, t)
            np.testing.assert_allclose(distance, np.diff(pins) / 2)
            self.assertTrue(np.all(rise > 0))
            wrapped = _phi_fold(midpoints + length, length, t)
            np.testing.assert_allclose(wrapped, (rise, distance), atol=1e-5)
        self.assertFalse(np.allclose(rise, _phi_fold(midpoints, length, 0.0)[0]))

    def test_motion_is_local_repeatable_and_can_be_frozen(self):
        for style in STYLES:

            def draw(time, still=False):
                return np.asarray(render(style, 640, 420, time, still=still, targets=(0.2, 0.8)))

            start = draw(0.25)
            later = draw(0.25 + 1 / 12)
            self.assertGreater(np.count_nonzero(start != later), 500)
            np.testing.assert_array_equal(start[32:-32, 32:-32], later[32:-32, 32:-32])
            np.testing.assert_array_equal(start, draw(0.25))
            np.testing.assert_array_equal(draw(0.25, True), draw(137, True))

    def test_branch_nodes_touch_only_the_right_edge_and_supplied_rows(self):
        for style in STYLES:

            def draw(rows):
                return np.asarray(render(style, 900, 600, 0.31, targets=rows))

            bare = draw(())
            linked = draw((0.25, 0.75))
            changed = np.any(linked != bare, axis=2)
            self.assertFalse(changed[:, :-32].any())
            self.assertFalse(changed[:135].any())
            self.assertFalse(changed[465:].any())
            for row in (150, 450):
                self.assertTrue(changed[row - 2 : row + 3, -3:].any())
            self.assertTrue(changed[300, -25:-15].any())
            np.testing.assert_array_equal(linked, draw((0.75, 0.25, 0.75)))
            self.assertFalse(np.any(draw((0.25,))[320:] != bare[320:]))

    def test_state_changes_and_monochrome_also_apply_to_branches(self):
        colors = set()
        for state in PALETTES:
            color = render("orbit", 490, 310, 8, state, targets=(0.2, 0.9))
            colors.add(color.crop((0, 0, 490, 20)).tobytes())
            mono = np.asarray(render("relay", 490, 310, 8, state, mono=True, targets=(0.25, 0.75)))
            np.testing.assert_array_equal(mono[..., 0], mono[..., 1])
            np.testing.assert_array_equal(mono[..., 1], mono[..., 2])
        self.assertEqual(len(colors), len(PALETTES))

    def test_caller_owns_the_returned_frame_during_resize(self):
        for size in ((1, 1), (32, 67), (213, 97), (600, 400)):
            result = render("thread", *size, 0, targets=(0, 0.5, 1))
            self.assertEqual(result.size, size)
            result.putpixel((0, 0), (255, 255, 255))
            again = render("thread", *size, 0, targets=(0, 0.5, 1))
            self.assertNotEqual(again.getpixel((0, 0)), (255, 255, 255))

    def test_invalid_geometry_is_rejected_before_rendering(self):
        for dimensions in ((0, 4), (-1, 32), (640.5, 60), (8000, 8000)):
            with self.assertRaises(ValueError):
                render("relay", *dimensions, 0)
        for targets in ((-0.1,), (1.1,), (float("nan"),), ("row",), [0] * 17):
            with self.assertRaises(ValueError):
                render("relay", 640, 480, 0, targets=targets)
        with self.assertRaises(ValueError):
            render("relay", 640, 480, float("inf"))


class OuterEdgeTests(unittest.TestCase):
    def test_exact_outer_edge_and_interior_protection_on_every_style(self):
        bare = Image.new("RGB", (420, 255), (3, 8, 17))
        for style in STYLES:
            framed = np.asarray(draw_outer(bare, style, 0.65))
            for edge in (framed[0], framed[-1], framed[:, 0], framed[:, -1]):
                self.assertGreater(int(edge.max(axis=1).min()), 24)
            np.testing.assert_array_equal(framed[3:-3, 3:-3], np.asarray(bare)[3:-3, 3:-3])
        self.assertEqual(bare.getpixel((0, 0)), (3, 8, 17))

    def test_outer_pulse_stays_aligned_with_the_main_relay(self):
        for t in (1.0, 2.0, 2.7, 3.0):
            inner = render("relay", 1100, 720, t)
            outer = draw_outer(inner, "relay", t)
            # At unit scale the pulse starts at the 36 px top-left tangent
            # offset by 21 px. Its horizontal velocity is 91 pixels per second.
            center = round(36 + 91 * t - 21)
            region = slice(center - 10, center + 11)
            rail = np.asarray(inner)[3:13, region, 1].max(axis=0)
            line = np.asarray(outer)[0, region, 1]
            self.assertLessEqual(abs(int(rail.argmax()) - int(line.argmax())), 2)
            self.assertGreater(int(line[10]) - int(line[0]), 45)

    def test_outer_static_mono_and_fractional_outlets(self):
        bare = Image.new("RGB", (360, 180))

        def frame(t, targets=()):
            return np.asarray(draw_outer(bare, "thread", t, "complete", True, True, targets))

        linked = frame(1, (0.25, 0.75))
        np.testing.assert_array_equal(linked, frame(3, (0.75, 0.25, 0.25)))
        np.testing.assert_array_equal(linked[..., 0], linked[..., 2])
        changed = np.any(linked != frame(1), axis=2)
        self.assertTrue(changed[45, -1] and changed[135, -1])
        self.assertFalse(changed[:, :-3].any())
        self.assertFalse(changed[70:110].any())


class ArtworkFieldTests(unittest.TestCase):
    def test_alpha_and_dimming_preserve_the_frame_and_source(self):
        source = Image.new("RGBA", (135, 135), (255, 255, 255, 255))
        frame = render("orbit", 800, 500, 1, targets=(0.25, 0.75))
        original = np.asarray(frame)
        blended = np.asarray(composite_field(frame, source))
        self.assertTrue(np.all(blended[250, 400] > original[250, 400]))
        self.assertLessEqual(int(blended[250, 400].max()), 70)
        changed = (blended != original).any(axis=2)
        self.assertFalse(changed[:, :24].any() or changed[:, -24:].any())
        self.assertFalse(changed[:24].any() or changed[-24:].any())
        np.testing.assert_array_equal(np.asarray(frame), original)
        np.testing.assert_array_equal(np.asarray(composite_field(frame, source, 1)), original)
        clear = Image.new("RGBA", frame.size, (255, 255, 255, 0))
        np.testing.assert_array_equal(np.asarray(composite_field(frame, clear)), original)

    def test_center_crop_and_independence_of_the_outer_effect(self):
        frame = render("thread", 360, 240, 0.72, mono=True)
        image = Image.new("RGB", (1200, 240), "blue")
        image.paste("red", (420, 0, 780, 240))
        field = composite_field(frame, image, 0)
        self.assertEqual(field.getpixel((75, 120)), (255, 0, 0))
        first = draw_outer(composite_field(frame, image, mono=True), "thread", 0.72, mono=True)
        second = composite_field(draw_outer(frame, "thread", 0.72, mono=True), image, mono=True)
        np.testing.assert_array_equal(np.asarray(first), np.asarray(second))
        np.testing.assert_array_equal(np.asarray(first)[..., 0], np.asarray(first)[..., 1])

    def test_bad_input_fails_before_painting(self):
        frame = Image.new("RGB", (90, 64))
        with self.assertRaises(TypeError):
            composite_field(frame, "unexpected-file.png")
        for dim in (-1, 2, float("nan"), True):
            with self.assertRaises(ValueError):
                composite_field(frame, frame, dim)
        with self.assertRaises(ValueError):
            draw_outer(frame, "relay", 0, targets=[1.1])
        with self.assertRaises(ValueError):
            draw_outer(frame, "relay", float("nan"))


class AnimatedFieldTests(unittest.TestCase):
    def test_each_theme_moves_inward_and_protects_both_center_and_rails(self):
        frame = Image.new("RGB", (640, 420), (3, 8, 17))
        samples = set()
        for style in STYLES:
            bare = np.asarray(frame)
            first = np.asarray(field(frame, style, 0.2))
            second = np.asarray(field(frame, style, 1.6))
            changed = np.any(first != bare, axis=2)
            self.assertTrue(changed.any())
            self.assertFalse(changed[105:315, 160:480].any())
            self.assertFalse(changed[:, :20].any() or changed[:, -20:].any())
            self.assertFalse(changed[:20].any() or changed[-20:].any())
            self.assertGreater(np.count_nonzero(first != second), 250)
            self.assertLess(int(first.max()), 62)
            samples.add(first.tobytes())
        self.assertEqual(len(samples), len(STYLES))

    def test_strength_static_and_mono(self):
        frame = Image.new("RGB", (345, 211), (8, 8, 8))
        for style in STYLES:
            off = field(frame, style, 0.1, strength=0)
            self.assertEqual(frame.tobytes(), off.tobytes())
            quiet = np.asarray(field(frame, style, 0, "attention", True, True, 2))
            late = np.asarray(field(frame, style, 91, "attention", True, True, 2))
            np.testing.assert_array_equal(quiet, late)
            np.testing.assert_array_equal(quiet[..., 0], quiet[..., 2])
            self.assertGreater(int(quiet.max()), 15)
        with self.assertRaises(ValueError):
            field(frame, "relay", 2, strength=float("nan"))


class RuntimePaletteTests(unittest.TestCase):
    def test_all_layers_accept_an_independent_runtime_palette(self):
        self.assertEqual(PALETTE_NAMES, ("tide", "ember", "iris"))
        image = Image.new("RGB", (400, 240), (3, 8, 17))
        for draw, args in (
            (render, ("relay", 400, 240, 0.45)),
            (draw_outer, (image, "orbit", 0.45)),
            (field, (image, "thread", 0.45)),
        ):
            default = draw(*args).tobytes()
            samples = {draw(*args, palette=key).tobytes() for key in PALETTE_NAMES}
            self.assertEqual(len(samples), 3)
            self.assertNotIn(default, samples)
            self.assertEqual(draw(*args, palette=None).tobytes(), default)
            with self.assertRaises(ValueError):
                draw(*args, palette="unsupported")

    def test_status_hues_on_the_shared_branch_node(self):
        for palette in (None, *PALETTE_NAMES):

            def node(state):
                image = render(
                    "relay", 760, 500, 0.62, state, targets=(0.25, 0.75), palette=palette
                )
                return image.getpixel((742, 250))

            wait, alert, done = node("waiting"), node("attention"), node("complete")
            self.assertGreater(wait[0], wait[1])
            self.assertGreater(wait[1], wait[2] + 55)
            self.assertGreater(wait[1], alert[1] + 40)
            self.assertGreater(alert[0], max(alert[1:]) + 70)
            self.assertGreater(done[1], max(done[0], done[2]) + 40)

    def test_mono_discards_palette_hues_for_every_layer(self):
        def frame(key):
            options = dict(palette=key, state="waiting", mono=True)
            image = render("orbit", 400, 240, 0.6, targets=(0.25, 0.75), **options)
            image = field(image, "orbit", 0.6, **options)
            return draw_outer(image, "orbit", 0.6, targets=(0.25, 0.75), **options)

        expected = np.asarray(frame(None))
        for palette in PALETTE_NAMES:
            pixels = np.asarray(frame(palette))
            np.testing.assert_array_equal(expected, pixels)
            np.testing.assert_array_equal(pixels[..., 0], pixels[..., 1])
            np.testing.assert_array_equal(pixels[..., 1], pixels[..., 2])

    def test_edit_keeps_phase_and_still_mode(self):
        def paired(palette, t, still=False):
            image = render("thread", 400, 240, t, still=still, palette=palette)
            return draw_outer(image, "thread", t, still=still, palette=palette).tobytes()

        first = paired("tide", 2)
        self.assertNotEqual(first, paired("ember", 2))
        self.assertEqual(first, paired("tide", 2))
        self.assertNotEqual(first, paired("tide", 3))
        self.assertEqual(paired("iris", 3, True), paired("iris", 16, True))



class EnergyTests(unittest.TestCase):
    def test_ordered_brightness_and_motion_with_still_override(self):
        def frame(style, t, energy, still=False):
            opts = dict(energy=energy, still=still)
            rows = (0.25, 0.75)
            image = render(style, 640, 420, t, targets=rows, **opts)
            field(image, style, t, in_place=True, **opts)
            draw_outer(image, style, t, targets=rows, in_place=True, **opts)
            return np.asarray(image)

        for style in STYLES:
            light, motion = [], []
            for energy in ("Ambient", "Balanced", "Busy"):
                a = frame(style, 0.60, energy)[:14].astype("f")
                b = frame(style, 0.65, energy)[:14]
                light.append(a.mean())
                motion.append(np.abs(a - b).mean())
                np.testing.assert_array_equal(
                    frame(style, 0, energy, True), frame(style, 14, energy, True)
                )
            self.assertTrue(light[0] < light[1] < light[2], (style, light))
            self.assertTrue(motion[0] < motion[1] < motion[2], (style, motion))

    def test_in_place_matches_copy_and_only_reuses_rgb(self):
        for layer in (field, draw_outer):
            for mode in ("RGB", "RGBA"):
                image = Image.new(mode, (480, 300))
                original = image.tobytes()
                expected = layer(image, "orbit", 2.3, energy="Busy")
                self.assertIsNot(expected, image)
                self.assertEqual(image.tobytes(), original)
                actual = layer(image, "orbit", 2.3, energy="Busy", in_place=True)
                self.assertEqual(actual.mode, "RGB")
                self.assertEqual(actual.tobytes(), expected.tobytes())
                self.assertEqual(actual is image, mode == "RGB")
                if mode == "RGBA":
                    self.assertEqual(image.tobytes(), original)

    def test_invalid_energy_fails_before_drawing(self):
        image = Image.new("RGB", (350, 210))
        for energy in ("Fast", None):
            with self.assertRaises(ValueError):
                render("relay", 350, 210, 0, energy=energy)
            for layer in (draw_outer, field):
                with self.assertRaises(ValueError):
                    layer(image, "relay", 0, energy=energy, in_place=True)
        self.assertIsNone(image.getbbox())


if __name__ == "__main__":
    unittest.main()
