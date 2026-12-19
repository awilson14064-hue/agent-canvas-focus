"""Offline integration and loopback tests. No access to real sessions."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import companion as app


def event(n, kind="update", **extras):
    return dict(id=f"internal-event-id-{n}", time=100000 + n, kind=kind, **extras)


class TimelineTests(unittest.TestCase):
    def test_screen_never_gets_ids_or_fields_from_raw_input(self):
        fake = Mock()
        fake.poll.return_value = [
            event(1, "start", public="hidden"),
            event(2, public="hidden", peer="hidden", output="hidden"),
            event(3, "message", peer="Agent 29FFFF"),
        ]
        t = app.Timeline(fake, "Codex")
        first = t.snapshot()
        self.assertEqual(t.snapshot(), first)
        self.assertEqual(first["frames"][-1]["peer"], "Agent 1")
        for item in ("internal-event-id", "hidden", "29FFFF", "output"):
            self.assertNotIn(item, json.dumps(first))

    def test_opt_in_limits_commentary_and_keeps_lifecycle_separate(self):
        fake = Mock()
        fake.poll.return_value = [
            event(1, "start"),
            event(2, "update", public="Reviewing files"),
            event(3, "edit", public="hidden"),
            event(4, "helper_done"),
        ]
        out = app.Timeline(fake, "Codex", True).snapshot()
        self.assertEqual([e["public"] for e in out["frames"]], ["", "Reviewing files", "", ""])
        self.assertEqual(out["frames"][-1]["state"], "working")

    def test_missing_source_and_new_turn(self):
        fake = Mock()
        fake.poll.side_effect = [
            [event(1, "start")],
            OSError("hidden"),
            [event(2, "complete")],
            [event(3, "start")],
        ]
        t = app.Timeline(fake, "Codex")
        self.assertEqual(t.snapshot()["health"], "connected")
        self.assertEqual(t.snapshot()["health"], "unavailable")
        self.assertEqual(t.snapshot()["frames"][-1]["state"], "complete")
        self.assertEqual([f["kind"] for f in t.snapshot()["frames"]], ["start"])

    def test_director_rechecks_identity_and_drops_old_events(self):
        with (
            patch.object(app, "director_session", side_effect=[None, "a", "a", None, "b"]),
            patch("source.CodexSource") as reader,
        ):
            reader.side_effect = [
                Mock(poll=Mock(side_effect=[[event(1, "start")], []])),
                Mock(poll=Mock(return_value=[])),
            ]
            t = app.Director()
            self.assertEqual(t.snapshot()["health"], "unlinked")
            first = t.snapshot()
            self.assertEqual(first, t.snapshot())
            self.assertEqual(len(first["frames"]), 1)
            self.assertEqual(t.snapshot()["frames"], [])
            self.assertEqual(t.snapshot()["frames"], [])
            self.assertEqual(reader.call_count, 2)

    def test_history_bound(self):
        fake = Mock()
        fake.poll.return_value = [event(1, "start")] + [event(n, "read") for n in range(2, 650)]
        t = app.Timeline(fake, "Codex")
        self.assertEqual(len(t.snapshot()["frames"]), 32)
        self.assertEqual(len(t.recent), 512)

    def test_replay_has_independent_branches(self):
        frames = app.demo_frames()
        self.assertEqual(
            [
                int(e["activity"]) + int(e["progress"])
                for e in (frames[0], frames[1], frames[3], frames[-1])
            ],
            [0, 1, 2, 0],
        )
        self.assertEqual(frames[-1]["state"], "complete")

    def test_review_survives_burst_and_resets_on_next_turn(self):
        fake = Mock()
        fake.poll.side_effect = [
            [
                event(1, "start"),
                event(2, "update", public="A public update"),
                event(3, "delegate", peer="Agent 29FFFF"),
            ]
            + [event(n, "command") for n in range(4, 80)],
            [event(80, "start")],
        ]
        timeline = app.Timeline(fake, "Codex", True)
        first = timeline.snapshot()
        self.assertEqual(first["peers"][0]["peer"], "Agent 1")
        self.assertEqual(first["lastUpdate"]["public"], "A public update")
        second = timeline.snapshot()
        self.assertFalse(second["peers"])
        self.assertIsNone(second["lastUpdate"])
