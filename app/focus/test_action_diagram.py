"""Synthetic diagram checks. No windows, live events, or external data."""

import unittest
from unicodedata import east_asian_width

if __package__:
    from .action_diagram import diagram
else:
    from action_diagram import diagram


TOOLS = (
    "Read",
    "Search",
    "Edit",
    "List files",
    "View image",
    "Shell",
    "Tool call",
    "Git",
    "Python",
    "Test",
    "Web search",
    "Web fetch",
    "Message",
    "Delegate",
    "Helper finished",
)


def tool(name, **fields):
    return dict(kind="tool", toolName=name, **fields)


class DiagramTests(unittest.TestCase):
    def render(self, event, w=45, h=6, phase=0.0):
        runs = []
        cells = set()

        def put(x, y, text, role):
            self.assertIn(role, ("ink", "dim", "accent", "peer", "warn", "success"))
            self.assertTrue(text and text.isprintable())
            self.assertTrue(0 <= x < w and 0 <= y < h and x + len(text) <= w)
            for i, char in enumerate(text):
                self.assertNotIn(east_asian_width(char), ("W", "F"))
                self.assertNotIn((x + i, y), cells)
                cells.add((x + i, y))
            runs.append((x, y, text, role))

        diagram(put, event, w, h, phase)
        if w > 0 and h > 0:
            self.assertTrue(runs)
        return runs

    def captions(self, event):
        return [label for _, y, label, _ in self.render(event) if y == 5]

    def test_three_pictures_and_two_arrows_fit_all_pane_sizes(self):
        for w, h in ((28, 4), (45, 6), (70, 10)):
            pictures = set()
            for name in TOOLS:
                with self.subTest(name=name, size=(w, h)):
                    runs = self.render(tool(name), w, h)
                    icons = [(x, y, s) for x, y, s, _ in runs if 0x2800 <= ord(s[0]) < 0x2900]
                    self.assertEqual({x * 3 // w for x, _, _ in icons}, {0, 1, 2})
                    self.assertEqual(sum(s.endswith("→") for _, _, s, _ in runs), 2)
                    self.assertEqual(sum(y == h - 1 for _, y, _, _ in runs), 3)
                    self.assertNotIn("…", "".join(s for _, _, s, _ in runs))
                    pictures.add(tuple(icons))
            self.assertEqual(len(pictures), len(TOOLS))

    def test_concepts_remain_distinct_and_results_require_evidence(self):
        self.assertEqual(self.captions({"kind": "read"}), ["File", "Open", "Text"])
        self.assertEqual(self.captions({"kind": "search"}), ["Pattern", "Search", "Matches"])
        image = dict(kind="check", toolName="View image")
        self.assertEqual(self.captions(image), ["Image", "View", "Details"])
        for code in (0, 1, -1):
            sample = tool("Test", state="complete", exitCode=code)
            self.assertEqual(self.captions(sample), ["Test", "Checks", "Result"])
            self.assertNotIn("success", [role for *_, role in self.render(sample)])
        self.assertEqual(self.captions(tool("Test", outcome="success"))[-1], "Success")
        error = dict(kind="warning", toolName="Test", outcome="failed")
        self.assertEqual(self.captions(error), ["Test", "Checks", "Failed"])

    def test_diagram_uses_the_observed_target_and_operation(self):
        cases = [
            ("Read", "Read · panel.py", ["panel.py", "Open", "Python"]),
            ("Read", "panel.py L18-42", ["panel.py", "Open", "L18-42"]),
            ("Read", "README.md", ["README.md", "Open", "Markdown"]),
            ("Read", "prefs.json", ["prefs.json", "Open", "JSON"]),
            ("Edit", "panel.py +2", ["panel.py", "Edit", "3 files"]),
            ("Git", "git status", ["Workspace", "Status", "File states"]),
            ("Tool call", "PR · project #5", ["project", "PR", "#5"]),
            ("Web fetch", "WebFetch · docs.org/…/focus", ["docs.org", "Fetch", "focus"]),
            ("Web fetch", "find_in_page · docs.org/help", ["docs.org", "Find", "help"]),
        ]
        for name, detail, labels in cases:
            event = tool(name, callDetail=detail)
            self.assertEqual(self.captions(event), labels)
            self.assertEqual(self.captions(dict(event, outcome="failed"))[-1], "Failed")
            for width in (9, 18, 26, 37, 45, 64):
                self.render(event, width, 5)
        self.assertEqual(self.captions(tool("Read", callDetail="secret.json")),
                         ["File", "Open", "Text"])

    def test_direction_uses_only_verified_aliases(self):
        peer = "Agent 4"
        self.assertEqual(self.captions(dict(kind="delegate", peer=peer)), ["Main", "Task", peer])
        self.assertEqual(self.captions(dict(kind="reply", peer=peer)), [peer, "Reply", "Main"])
        self.assertEqual(
            self.captions(dict(kind="helper_done", peer=peer)), [peer, "Task", "Ended"]
        )
        self.assertEqual(
            self.captions(dict(kind="message", peer="SECRET")), ["Sender", "Message", "Receiver"]
        )

    def test_untrusted_labels_arguments_and_text_never_reach_the_drawing(self):
        sample = dict(
            kind="command",
            toolName="Test SECRET",
            peer="SECRET",
            public="SECRET",
            command="SECRET",
            exitCode="SECRET",
            outcome="SECRET",
            result="SECRET",
        )
        self.assertEqual(self.render(sample), self.render({"kind": "command"}))
        self.assertEqual(self.captions({"kind": "SECRET"}), ["No signal"])

    def test_pulse_is_repeatable_and_does_not_advance_the_result(self):
        sample = tool("Test")
        before = self.render(sample, phase=0)
        after = self.render(sample, phase=1)
        self.assertEqual(before, self.render(sample, phase=0))
        self.assertNotEqual(before, after)
        self.assertEqual([r[:3] for r in before], [r[:3] for r in after])

    def test_states_and_small_resize_bounds(self):
        for kind in (
            "start",
            "update",
            "wait",
            "attention",
            "unknown",
            "complete",
            "idle",
            "resume",
            "reply",
            "warning",
            "check",
            "message",
        ):
            for w, h in ((0, 1), (1, 0), (1, 1), (11, 2), (17, 4), (18, 3), (29, 4), (45, 6)):
                self.render({"kind": kind}, w, h)
