"""Synthetic map checks, with no terminal or source access."""

import unittest
from unicodedata import category, east_asian_width

if __package__:
    from . import step_map
else:
    import step_map


def snapshot():
    names = ("Shell", "Read", "Search", "Edit", "List files", "View image", "Git", "Test")
    frames = [
        dict(seq=i, kind="command", time=i * 2, state="working", toolName=name)
        for i, name in enumerate(names, 1)
    ]
    return dict(frames=frames, health="connected", demo=True)


class StepMapTests(unittest.TestCase):
    def paint(self, snap, w=45, h=10, phase=1.0):
        cells = {}
        runs = []

        def put(x, y, text, role):
            self.assertTrue(text and 0 <= x < w and x + len(text) <= w and 0 <= y < h)
            self.assertIn(role, {"accent", "peer", "ink", "dim", "success", "warn"})
            for i, char in enumerate(text):
                self.assertNotIn(east_asian_width(char), {"W", "F"})
                self.assertNotIn(category(char)[0], {"M", "C"})
                self.assertNotIn((x + i, y), cells)
                cells[x + i, y] = char
            runs.append((x, y, text, role))

        step_map.render(put, snap, w, h, phase)
        hits = step_map.hits(snap, w, h)
        seqs = {event["seq"] for event in snap["frames"]}
        self.assertTrue(all(0 <= x < w and 0 <= y < h for x, y in hits))
        self.assertLessEqual(set(hits.values()), seqs)
        return runs, hits

    def test_two_rows_connect_in_order_and_have_independent_targets(self):
        runs, hits = self.paint(snapshot())
        self.assertEqual(set(hits.values()), set(range(1, 9)))
        for caption, seq in (("Shell", 1), ("Edit", 4), ("Files", 5), ("[Test]", 8)):
            x, y, _, _ = next(run for run in runs if run[2] == caption)
            for col in range(x, x + len(caption)):
                self.assertEqual(hits[col, y], seq)
        icons = {hits[x, y] for x, y, text, _ in runs if 0x2800 <= ord(text[0]) <= 0x28FF}
        self.assertEqual(icons, set(range(1, 9)))
        self.assertEqual(hits[3, 2], 1)
        self.assertEqual(hits[3, 7], 8)
        for x, y, text, _ in runs:
            if "→" in text or "←" in text or "↓" in text:
                self.assertNotIn((x, y), hits)

    def test_review_centers_the_selected_call_and_reports_only_recorded_facts(self):
        snap = snapshot()
        snap["frames"] = [dict(kind="read", seq=i, state="working") for i in range(42)]
        snap["frames"][14].update(kind="warning", toolName="Test", durationMs=37, outcome="failed")
        snap["review"] = dict(seq=14)
        runs, hits = self.paint(snap)
        self.assertEqual(set(hits.values()), set(range(10, 18)))
        self.assertIn("[Test]", [text for _, _, text, role in runs if role == "warn"])
        self.assertIn("37 ms  ·  ! Failed", [text for _, _, text, _ in runs])
        self.assertEqual((runs, hits), self.paint(snap, phase=31.5))
        snap["review"] = dict(seq=3)
        self.assertNotIn(3, self.paint(snap)[1].values())

    def test_only_real_calls_and_safe_labels_appear(self):
        snap = snapshot()
        snap["frames"] = [
            dict(kind="start", seq=0),
            dict(kind="command", seq=1, toolName="secret\x1b[31m"),
            dict(kind="update", seq=2, toolName="Python"),
            dict(kind="search", seq=3),
            dict(kind="search", seq=4),
            dict(kind="complete", seq=5),
        ]
        snap["lesson"] = dict(seq=1)
        runs, hits = self.paint(snap)
        self.assertEqual(set(hits.values()), {1, 3, 4})
        labels = [text for _, _, text, _ in runs]
        self.assertIn("[Shell]", labels)
        self.assertEqual(labels.count("Search"), 2)
        self.assertFalse(any("Python" in name or "secret" in name for name in labels))

    def test_no_stale_calls_when_disconnected(self):
        snap = snapshot()
        snap["review"] = dict(seq=5)
        for health, text in (("unlinked", "No chat linked"), ("unavailable", "Source unavailable")):
            snap["health"] = health
            runs, hits = self.paint(snap)
            self.assertEqual(hits, {})
            self.assertEqual(runs[0][2], text)
        snap.update(health="connected", frames=[dict(seq=17, kind="start")])
        runs, hits = self.paint(snap)
        self.assertFalse(hits)
        self.assertIn("No recorded calls", runs[0][2])

    def test_resizing_does_not_overlap_or_invent_hits(self):
        snap = snapshot()
        for i in range(8, 32):
            snap["frames"].append(dict(seq=i + 1, kind="delegate"))
        for w, h in (
            (0, 0),
            (1, 1),
            (8, 3),
            (15, 25),
            (19, 6),
            (24, 15),
            (36, 9),
            (44, 10),
            (45, 11),
            (64, 19),
            (115, 30),
            (256, 90),
        ):
            with self.subTest(size=(w, h)):
                runs, hits = self.paint(snap, w, h)
                if w and h:
                    self.assertTrue(runs)
                    self.assertIn(32, hits.values())
                else:
                    self.assertFalse(runs or hits)


if __name__ == "__main__":
    unittest.main()
