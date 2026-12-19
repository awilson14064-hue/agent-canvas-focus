"""Pure synthetic snapshots, no terminal or source access."""

import unittest

if __package__:
    from .lesson_stream import LessonStream, trail
else:
    from lesson_stream import LessonStream, trail


def event(seq, kind="read", state="working", **extras):
    return dict(seq=seq, kind=kind, state=state, time=seq + 100, **extras)


def live(*frames, **extras):
    return dict(frames=list(frames), health="connected", source="Codex", **extras)


class LessonTests(unittest.TestCase):
    def test_burst_holds_one_icon_then_skips_to_newest(self):
        stream = LessonStream()
        first = live(event(1, "search"))
        self.assertIs(stream.present(first, 0), first)
        batch = live(*first["frames"], event(2), event(3, "edit"))
        held = stream.present(batch, 0.5)
        self.assertEqual(held["lesson"], event(1, "search"))
        self.assertIs(held["frames"], batch["frames"])
        self.assertNotIn("lesson", batch)
        last = live(*batch["frames"], event(4, "check", toolName="Test"))
        held = stream.present(last, 1.59)
        self.assertEqual(held["lesson"]["seq"], 1)
        self.assertEqual(held["frames"][-1]["seq"], 4)
        self.assertEqual(stream.present(held, 1.60), last)
        later = live(*last["frames"], event(5))
        self.assertEqual(stream.present(later, 3.1)["lesson"]["seq"], 4)
        self.assertIs(stream.present(later, 3.21), later)

    def test_commentary_does_not_build_a_queue_or_leak_into_lesson(self):
        stream = LessonStream()
        first = event(1, "command", toolName="SECRET", command="SECRET", public="SECRET")
        stream.present(live(first), 0)
        new = live(first, event(2), event(3, "edit"), event(4, "update", public="SECRET"))
        held = stream.present(new, 0.2)
        self.assertNotIn("SECRET", str(held["lesson"]))
        self.assertEqual(stream.present(new, 1.7)["lesson"], event(3, "edit"))
        self.assertIs(stream.present(new, 3.4), new)

    def test_live_priority_interrupts_and_clears_the_hold(self):
        for change in (
            {"insight": "Status"},
            {"learn": False},
            {"details": True},
            {"insight": "Details"},
            {"demo": True},
            {"review": event(1)},
            {"paused": True},
            {"health": "unlinked"},
            {"health": "unavailable"},
            {"revision": 2},
            {"source": "Claude Code"},
            {"frames": []},
        ):
            with self.subTest(change=change):
                stream = LessonStream()
                stream.present(live(event(1)), 0)
                current = dict(live(event(1), event(2, "edit")), **change)
                self.assertIs(stream.present(current, 0.1), current)
                resumed = live(event(3))
                self.assertIs(stream.present(resumed, 0.2), resumed)
        for kind, state in (
            ("complete", "complete"),
            ("wait", "waiting"),
            ("attention", "attention"),
            ("warning", "working"),
            ("unknown", "unknown"),
            ("check", "waiting"),
            ("helper_done", "working"),
            ("start", "working"),
        ):
            stream = LessonStream()
            stream.present(live(event(1)), 0)
            incoming = live(event(1), event(2, kind, state))
            self.assertIs(stream.present(incoming, 0.3), incoming)

    def test_turn_boundary_in_middle_of_poll_and_quiet_repaint(self):
        stream = LessonStream()
        first = live(event(1))
        stream.present(first, 0)
        new = live(event(1), event(2, "start"), event(3, "edit"))
        self.assertIs(stream.present(new, 0.5), new)
        self.assertIs(stream.present(new, 40), new)
        last = live(*new["frames"], event(4))
        self.assertIs(stream.present(last, 40.1), last)


class TrailTests(unittest.TestCase):
    def test_coordinates_counts_keys_and_selection(self):
        frames = [event(i, "search" if i <= 3 else "read") for i in range(1, 9)]
        data = live(*frames, event(9, "check", toolName="Test"), lesson=frames[4])
        results = trail(data, 45)
        display = "Search ×3 → Read ×5 → Test"
        x = (45 - len(display)) // 2
        self.assertEqual(
            results,
            [
                (x, "Search ×3", "review/3", False),
                (x + 12, "Read ×5", "review/8", True),
                (x + 22, "Test", "review/9", False),
            ],
        )
        self.assertTrue(trail(dict(data, review=frames[0]), 45)[0][-1])
        self.assertTrue(trail(dict(data, lesson=None), 45)[-1][-1])

    def test_last_three_groups_are_adjacent_and_never_copy_input(self):
        data = live(
            event(0, "edit"),
            event(1),
            event(2, "update"),
            event(3),
            event(4, "command", toolName="SECRET", public="SECRET", args="SECRET"),
        )
        self.assertEqual([r[1] for r in trail(data, 45)], ["Read", "Read", "Shell"])
        self.assertNotIn("SECRET", str(trail(data, 45)))
        self.assertEqual(trail(dict(data, health="unavailable"), 45), [])
        self.assertEqual(
            trail(live(event(1), event(2, "start"), dict(event(3), seq="SECRET")), 45), []
        )

    def test_narrow_trail_keeps_recent_click_targets_inside_pane(self):
        frames = [
            event(i, "tool", toolName=name)
            for i, name in enumerate(("List files", "Web search", "View image") * 2)
        ]
        data = live(*frames)
        for width in range(60):
            items = trail(data, width)
            previous = -3
            self.assertLessEqual(len(items), 3)
            for x, label, key, selected in items:
                self.assertGreaterEqual(x, previous + 3)
                previous = x + len(label)
                self.assertLessEqual(previous, width)
                self.assertRegex(key, r"^review/[0-9]+$")
            if items:
                self.assertEqual(items[-1][2:], ("review/5", True))
