"""Offline checks for the controller, presentation, and icon history."""

from collections import deque
from pathlib import Path
import json
import re
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native import Session, delivery_summary, frame_deadline, seed_frame, prepare_pixels, present
from companion import Timeline
from preferences import Preferences, STYLES, OPTIONS, DETAILS
from surface import draw, click, buttons
from wordmark import VARIANTS
from pack import LocalPack


def make_session(storage=None, **overrides):
    options = dict(demo=True, style=None, pack=None, hold=False, watch=True, still=False)
    options.update(overrides)
    return Session(Timeline(None, "Offline"), SimpleNamespace(**options), Preferences(storage))


class ViewControllerTests(unittest.TestCase):
    def test_linked_codex_ready_is_green_at_rest_without_a_fake_completion(self):
        import shell_art
        from surface import clock_state
        from mac_rails import parameters

        s = make_session(demo=False)
        s.source = Timeline(Mock(poll=Mock(return_value=[])), "Codex")
        d = s.update(s.epoch)
        self.assertEqual(clock_state(d), "ready")
        self.assertEqual(d["frames"], [])
        self.assertIsNone(s.stopped_at)
        self.assertEqual(clock_state(dict(d, health="unavailable")), "unknown")
        self.assertEqual(clock_state(dict(d, health="unlinked")), "unknown")
        self.assertEqual(clock_state(dict(d, frames=[{"state": "unknown"}])), "unknown")
        done = dict(d, frames=[{"state": "complete"}])
        box = (0, 0, 480, 320)
        self.assertEqual(parameters(d, {"main": box}, s, False),
                         parameters(done, {"main": box}, s, False))
        self.assertEqual(prepare_pixels(box, d, (), 1.0), prepare_pixels(box, done, (), 1.0))
        self.assertEqual(s.border_rate, shell_art._motion(1, False, "complete", s.energy)[0])
        self.assertEqual(s.travel_rate, 0)

    def test_auto_waits_for_completion_then_folds_while_keep_open_remains(self):
        s = make_session()
        now = s.epoch
        s.update(now)
        self.assertEqual(s.wanted(), [])
        s.update(now + 4)
        self.assertEqual(s.wanted(), ["activity"])
        s.update(now + 8)
        s.update(now + 12)
        self.assertEqual(s.wanted(), ["activity", "progress"])
        for i in range(4, len(s.example) - 1):
            s.update(now + i * 4)
        self.assertEqual(s.data["frames"][-1]["state"], "complete")
        self.assertEqual(s.wanted(), ["activity", "progress"])
        s.update(now + 4 * (len(s.example) - 2) + 13)
        self.assertEqual(s.wanted(), [])
        s.key("main", "f")
        self.assertEqual(s.wanted(), ["activity", "progress"])
        s.key("main", "set/layout/2")
        self.assertEqual(s.wanted(), [])

    def test_burst_learn_click_keeps_only_the_label_and_live_task_continues(self):
        s = make_session()
        s.index = 2
        d = s.update(s.epoch)
        # The first line of a step on the main timeline.
        key = click("main", d, 68, 32, b"\x1b[<0;18;7M\x1b[<0;18;7m")
        self.assertEqual(key, "review/2")
        s.key("main", key)
        d = s.update(s.epoch + 4)
        self.assertEqual(d["frames"][-1]["kind"], "update")
        self.assertEqual(d["review"]["kind"], "read")
        self.assertNotIn("public", d["review"])
        self.assertIn("Example", "".join(draw("activity", d, 51, 17, 0)))
        self.assertIn("Back to live", "".join(draw("activity", d, 51, 17, 0)))
        s.key("activity", "[")
        self.assertEqual(s.review["kind"], "search")
        s.key("activity", "]")
        self.assertEqual(s.review["kind"], "read")
        s.key("activity", "x")
        self.assertIsNone(s.review)
        self.assertIsNone(s.update(s.epoch + 5)["review"])

    def test_details_wheel_and_click_inspect_real_receipt_then_return_live(self):
        from native_content import details_hits

        s = make_session()
        s.index = 9
        s.key("main", "l")
        data = s.update(s.epoch)
        data["frames"][-2].update(
            kind="check", toolName="Test", durationMs=475, exitCode=0, outcome="success"
        )
        row = next(y for y, seq in details_hits(data, 45, 10).items() if seq == 8)
        key = click("activity", data, 51, 17, f"\x1b[<0;9;{row + 5}M".encode())
        self.assertEqual(key, "review/8")
        self.assertEqual(click("activity", data, 51, 17, b"\x1b[<64;18;7M"), key)
        s.key("activity", key)
        selected = s.update(s.epoch)
        self.assertEqual(selected["review"]["exitCode"], 0)
        panel = "".join(draw("activity", selected, 51, 17, 0))
        for label in ("TEST", "475 ms", "Exit code", "Success"):
            self.assertIn(label, panel)
        key = click("activity", selected, 51, 17, b"\x1b[<65;18;7M")
        self.assertEqual(key, "x")
        s.key("activity", key)
        self.assertIsNone(s.update(s.epoch)["review"])

    def test_l_cycles_insight_and_persists_each_mode(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "settings.json"
            s = make_session(path)
            self.assertEqual(s.insight, "Learn")
            for mode, learn, details in (
                ("Details", True, True),
                ("Status", False, False),
                ("Learn", True, False),
            ):
                with self.subTest(mode=mode):
                    before = s.update(s.epoch)
                    actions = {
                        key: label for _, _, label, key in buttons("activity", before, 51, 17)
                    }
                    self.assertEqual(actions["l"], "L " + mode)
                    s.key("activity", "l")
                    after = s.update(s.epoch)
                    self.assertEqual(after["frames"], before["frames"])
                    saved = json.loads(path.read_text())
                    self.assertEqual(saved["insight"], mode)
                    self.assertNotIn("learn", saved)
                    self.assertNotIn("review", saved)
                    s = make_session(path)
                    for data in (after, s.update(s.epoch)):
                        self.assertEqual(data["insight"], mode)
                        self.assertIs(data["learn"], learn)
                        self.assertIs(data["details"], details)

    def test_legacy_learning_preference_and_pinned_review(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "settings.json"
            path.write_text('{"version":1,"learn":false}')
            self.assertEqual(make_session(path).insight, "Status")
            path.write_text('{"version":1,"learn":false,"insight":"Learn"}')
            s = make_session(path)
            s.index = 2
            s.update(s.epoch)
            s.key("main", "review/2")
            s.key("activity", "l")
            data = s.update(s.epoch + 4)
            self.assertTrue(data["details"])
            self.assertEqual(data["review"]["seq"], 2)
            self.assertNotEqual(data["frames"][-1]["seq"], 2)
            self.assertIn("Nearby steps", "".join(draw("activity", data, 51, 17, 0)))
            restored = make_session(path)
            self.assertEqual(restored.insight, "Details")
            self.assertIsNone(restored.review)

    def test_buttons_match_pointer_coordinates(self):
        s = make_session()
        d = s.update(s.epoch)
        for role in ("main", "activity", "progress"):
            for x, y, _, key in buttons(role, d, 68, 22):
                event = f"\x1b[<0;{x + 1};{y + 1}M".encode()
                self.assertEqual(click(role, d, 68, 22, event), key)
                self.assertEqual(click(role, d, 68, 22, event[:-1] + b"m"), "")

    def test_provider_gap_or_silence_cannot_complete_a_turn(self):
        feed = Mock()
        feed.poll.side_effect = [
            [dict(id=1, time=1, kind="start"), dict(id=2, time=2, kind="read")],
            [],
            OSError(),
        ]
        s = make_session(demo=False)
        s.source = Timeline(feed, "Codex")
        s.update(s.epoch)
        s.update(s.epoch + 1000)
        self.assertEqual(s.data["frames"][-1]["state"], "working")
        s.update(s.epoch + 2000)
        self.assertEqual(s.data["health"], "unavailable")
        self.assertEqual(s.wanted(), ["activity"])

    def test_no_terminal_control_strings_in_rendered_labels(self):
        s = make_session()
        d = s.update(s.epoch)
        d["source"] = "x\x1b]0;x\a"
        d["frames"][0]["public"] = "x\x1b[3A\x00\b\a\r"
        for role in ("main", "progress", "activity"):
            for line in draw(role, d, 58, 20, 0):
                safe = re.sub(r"\033\[[0-9;]+m", "", line)
                self.assertNotRegex(safe, r"[\x00-\x1f\x7f]")

    def test_scene_and_glyph_are_independent_of_phase_and_border(self):
        self.assertEqual(OPTIONS["wordmark"], (*VARIANTS, "Off"))
        s = make_session()
        s.update(s.epoch + 2)
        s.key("main", "set/wordmark/3")
        for idx, mode in enumerate(DETAILS):
            self.assertEqual(s.detail, mode)
            self.assertEqual(s.wordmark, "Turn")
            self.assertEqual(s.style, "relay")
            self.assertEqual(s.phase, 2)
            s.key("main", "y")
        self.assertEqual(s.detail, "Smooth")
        for variant in (*VARIANTS[4:], "Off"):
            s.key("main", "w")
            self.assertEqual(s.wordmark, variant)
        self.assertEqual(s.wordmark, "Off")
        s.key("main", "w")
        self.assertEqual(s.wordmark, "Beam")

    def test_clickable_activity_tabs_and_border_motion(self):
        s = make_session()
        for mode in ("Status", "Learn", "Details"):
            d = s.update(s.epoch)
            x, y, label, _ = next(
                b for b in buttons("activity", d, 51, 17) if b[1] == 2 and mode in b[2]
            )
            event = f"\x1b[<0;{x + 4};{y + 1}M".encode()
            s.key("activity", click("activity", d, 51, 17, event))
            self.assertEqual(s.insight, mode)
        for energy in ("Busy", "Ambient", "Balanced"):
            s.key("main", "u")
            self.assertEqual(s.energy, energy)
        for arrangement in ("Tiles", "Drift", "Single"):
            s.key("main", "k")
            self.assertEqual(s.arrangement, arrangement)

    def test_stripe_stops_on_completion_and_returns_only_on_live_work(self):
        from native import render_shell, stripe_visible

        s = make_session(hold=True)
        start = s.update(s.epoch)
        self.assertTrue(stripe_visible(start))
        before = s.update(s.epoch + 2)
        s.index = len(s.example) - 2
        done = s.update(s.epoch + 2)
        self.assertEqual(done["frames"][-1]["state"], "complete")
        self.assertEqual(before["travel"], done["travel"])
        self.assertFalse(stripe_visible(done))
        self.assertFalse(s.pulses)
        later = s.update(s.epoch + 20)
        self.assertEqual(later["travel"], done["travel"])
        self.assertEqual(later["velocity"], 0)
        self.assertGreater(later["phase"], done["phase"])
        self.assertGreater(later["borderPhase"], done["borderPhase"])
        for data in (
            done,
            dict(before, health="unlinked"),
            dict(before, health="unavailable"),
            dict(before, paused=True),
            dict(before, still=True),
        ):
            with patch("chase.draw") as render:
                render_shell((0, 0, 390, 235), data, (0.5,), data["phase"])
                render.assert_not_called()
        s.key("activity", "r")
        again = s.update(s.epoch + 21)
        self.assertTrue(stripe_visible(again))
        self.assertEqual(again["light"], before["light"])
        self.assertEqual(again["velocity"], before["velocity"])
        self.assertGreater(s.update(s.epoch + 22)["travel"], again["travel"])

    def test_energy_setting_and_turn_state_change_speed_without_skipping_distance(self):
        import shell_art

        s = make_session()
        t = s.epoch + 124.0
        s.update(t)
        original = s.border_position
        s.key("main", "set/energy/0")
        s.index = 6
        data = s.update(t)
        self.assertEqual(data["frames"][-1]["state"], "waiting")
        pos, _ = shell_art._motion(data["borderPhase"], False, "waiting", "Ambient")
        self.assertAlmostEqual(pos, original)
        s.update(t + 0.5)
        self.assertGreater(s.border_position, pos)
        self.assertLess(s.border_position - pos, 0.5)
        self.assertAlmostEqual(s.phase, 124.5)

    def test_action_pulse_is_local_short_lived_and_respects_still_mode(self):
        import dynamics

        s = make_session(hold=True)
        s.update(s.epoch)
        data = s.update(s.epoch + 4)
        data.update(routes=tuple(s.wanted()), pulses=tuple(s.pulses))
        self.assertEqual(s.pulses[-1][0], "activity")

        def illumination(age, **changes):
            layer = Image.new("RGB", (730, 664))
            dynamics.react(layer, dict(data, **changes), (0.25, 0.75), 4 + age, "working", None)
            return layer.getbbox()

        left, top, right, bottom = illumination(0.85)
        self.assertGreater(left, 670)
        self.assertLess(bottom, 332)
        self.assertIsNone(illumination(1.5))
        self.assertIsNone(illumination(0.85, still=True))
        self.assertIsNone(illumination(0.85, react=False))
        self.assertIsNone(illumination(0.85, health="unavailable"))
        s.index = 5
        s.update(s.epoch + 4.2)
        self.assertEqual(s.pulses[-1][0], "progress")

    def test_tiled_wordmarks_use_one_3d_frame_and_protect_edges(self):
        import dynamics, wordmark

        for arrangement in ("Tiles", "Drift"):

            def draw(t, still=False):
                img = Image.new("RGB", (730, 664))
                with patch.object(wordmark, "composite", wraps=wordmark.composite) as renderer:
                    dynamics.arrangement(img, arrangement, "Tilt", t, still=still)
                    self.assertEqual(renderer.call_count, 1)
                left, top, right, bottom = img.getbbox()
                self.assertGreaterEqual(min(left, top, 730 - right, 664 - bottom), 32)
                return img.tobytes()

            self.assertNotEqual(draw(0), draw(2))
            self.assertEqual(draw(0, True), draw(2, True))

    def test_all_styles_persist_independently_without_session_data(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "settings.json"
            s = make_session(path, hold=True)
            s.update(s.epoch)
            for n, style in enumerate(STYLES):
                self.assertEqual(s.style, style)
                s.key("main", f"set/palette/{n}")
                s.key("main", f"set/detail/{n + 1}")
                s.key("main", "g")
            d = json.loads(path.read_text())
            self.assertEqual(d["layout"], "Auto")  # CLI pin is not persisted
            self.assertNotIn("frames", d)
            self.assertNotIn("source", d)
            s = make_session(path)
            for n, style in enumerate(STYLES):
                s.key("main", str(n + 1))
                self.assertEqual(s.style, style)
                self.assertEqual(s.palette, OPTIONS["palette"][n])
                self.assertEqual(s.detail, DETAILS[n + 1])
            s.key("main", "reset")
            self.assertEqual(s.palette, "Signal")
            self.assertEqual(s.detail, "Smooth")

    def test_phi_can_be_added_to_a_three_style_profile_without_changing_other_looks(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "settings.json"
            prior = {
                "relay": {"palette": "iris"},
                "orbit": {"speed": 1.5},
                "thread": {"outer": False},
            }
            path.write_text(json.dumps({"version": 1, "style": "orbit", "looks": prior}))
            s = make_session(path)
            self.assertEqual(s.style, "orbit")
            s.key("main", "4")
            self.assertEqual((s.style, s.light), ("phi", "Comet"))
            s.key("main", "set/inner/4")
            restored = make_session(path)
            self.assertEqual((restored.style, restored.inner), ("phi", "phi"))
            for style, settings in prior.items():
                for key, value in settings.items():
                    self.assertEqual(restored.prefs.looks[style][key], value)

    def test_malformed_options_are_ignored(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "prefs.json"
            path.write_text(
                '{"version":1,"style":"untrusted","looks":{"relay":{"speed":true,"background":"Pack"}}}'
            )
            s = make_session(path)
            s.key("main", "set/speed/-1")
            s.key("main", "set/style/100")
            s.key("main", "set/unknown/0")
            self.assertEqual((s.style, s.speed, s.background), ("relay", 1.0, "Flow"))

    def test_all_scene_glyph_pairs_preserve_the_border(self):
        from wordmark import composite

        img = Image.new("RGB", (447, 326), (3, 8, 17))
        for variant in VARIANTS:
            digests = set()
            for detail in DETAILS:
                output = composite(img, variant, 0.9, detail=detail)
                self.assertEqual(
                    output.crop((0, 0, 447, 30)).tobytes(), img.crop((0, 0, 447, 30)).tobytes()
                )
                self.assertNotEqual(output.tobytes(), img.tobytes())
                digests.add(output.tobytes())
            self.assertEqual(len(digests), len(DETAILS))

    def test_local_pack_stays_below_its_root_and_still_mode_holds(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            for n in [1, 2]:
                Image.new("RGB", (90, 60), (n * 100, 0, 0)).save(root / f"{n}.png")
            pack = root / "art.json"
            pack.write_text(json.dumps(dict(version=1, frames=["1.png", "2.png"], fps=1)))
            art = LocalPack(pack)
            self.assertNotEqual(art.frame(0).tobytes(), art.frame(1).tobytes())
            self.assertEqual(art.frame(0).tobytes(), art.frame(1, True).tobytes())
            s = make_session(still=True, pack=pack)
            view = s.update(s.epoch)
            for time in [0, 1]:
                seed_frame(root, (0, 0, 350, 220), view, (0.5,), time, pack=art)
                if time == 0:
                    first = (root / "layer.png").read_bytes()
            self.assertEqual(first, (root / "layer.png").read_bytes())
            sub = root / "child"
            sub.mkdir()
            (sub / "art.json").write_text('{"version":1,"frames":["../1.png"]}')
            with self.assertRaises(ValueError):
                LocalPack(sub / "art.json")


class FrameDeliveryTests(unittest.TestCase):
    def test_deadlines_absorb_small_delays_and_skip_stale_frames(self):
        deadline = 1.0
        interval = 0.05
        self.assertEqual(frame_deadline(0.98, deadline, interval, False), deadline)
        self.assertEqual(frame_deadline(1.005, deadline, interval, True), deadline)
        self.assertAlmostEqual(frame_deadline(1.005, deadline, interval, False), 1.05)
        self.assertAlmostEqual(frame_deadline(1.02, deadline, interval, True), 1.05)
        for busy in (True, False):
            self.assertAlmostEqual(frame_deadline(1.40, deadline, interval, busy), 1.45)

    def test_cadence_needs_recent_acknowledgements_and_positive_duration(self):
        wait = "Waiting for frames"
        self.assertEqual(delivery_summary([], now=10), wait)
        self.assertEqual(delivery_summary([1, 2, 3, 4], now=4), wait)
        self.assertEqual(delivery_summary([1] * 8, now=1), wait)
        self.assertEqual(delivery_summary([1, 2, 3, 4, 5], now=8), wait)
        # Only the last 120 intervals contribute. One late frame changes the
        # average rate but cannot dominate the 95th percentile.
        stamps = deque([0] + [10 + i / 25 for i in range(121)])
        summary = delivery_summary(stamps, stamps[-1])
        self.assertIn("25.0 fps", summary)
        self.assertIn("40 ms", summary)
        stamps[-1] += 0.2
        summary = delivery_summary(stamps, stamps[-1])
        self.assertIn("24.0 fps", summary)
        self.assertIn("40 ms", summary)

    def test_styled_rails_are_opaque_even_after_rgb_palette_mapping(self):
        s = make_session(hold=True)
        view = dict(
            s.update(s.epoch), edge="ASCII", routes=("activity", "progress"), light="Circuit"
        )
        size, rgba = prepare_pixels((0, 0, 730, 664), view, (0.25, 0.75), 1.0, None, "main")
        self.assertEqual(size, (730, 664))
        self.assertEqual(rgba[3::4], b"\xff" * (730 * 664))

    def test_twins_share_pixels_but_fall_back_to_png_independently(self):
        session = make_session()
        view = dict(
            session.update(session.epoch),
            background="Plain",
            outer=False,
            wordmark="Off",
            light="Off",
        )
        size = (200, 120)
        image = Image.new("RGB", size, (21, 34, 55))
        with tempfile.TemporaryDirectory() as work:
            left, right = Path(work) / "activity", Path(work) / "progress"
            left.mkdir()
            right.mkdir()
            deliveries = {left: [], right: []}

            def acknowledge(folder, path):
                self.assertEqual(path.parent, folder)
                self.assertFalse((folder / ("new" + path.suffix)).exists())
                deliveries[folder].append(path.name)
                if path.suffix == ".rgba":
                    payload = path.read_bytes()
                    self.assertEqual(struct.unpack("<II", payload[:8]), size)
                    self.assertEqual(payload[8:], image.convert("RGBA").tobytes())
                    self.assertEqual(path.stat().st_mode & 0o077, 0)
                    if folder == left:
                        raise RuntimeError("Simulated unsupported surface")
                else:
                    with Image.open(path) as png:
                        self.assertEqual(png.tobytes(), image.tobytes())

            with (
                patch("native.deliver", side_effect=acknowledge),
                patch("shell_art.render", return_value=image) as render,
            ):
                for phase in (0.0, 0.5):
                    from concurrent.futures import Future

                    prepared = Future()
                    prepared.set_result(
                        prepare_pixels((0, 0, *size), view, (0.5,), phase, None, "activity")
                    )
                    for folder in (left, right):
                        self.assertIsInstance(present(folder, prepared, 0), float)
                self.assertEqual(render.call_count, 2)
            self.assertEqual(deliveries[left], ["layer.rgba", "layer.png", "layer.png"])
            self.assertEqual(deliveries[right], ["layer.rgba", "layer.rgba"])
            self.assertFalse((right / "fallback").exists())
            self.assertFalse((right / "layer.png").exists())


if __name__ == "__main__":
    unittest.main()
