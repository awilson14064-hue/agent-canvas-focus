"""Exercise the linked views without attaching to a real session."""

from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from companion import Timeline
from test_native import make_session
from surface import buttons, click, draw
import panels
from panels import PanelView
from tool_gallery import COUNT, NAMES, grid_hits


class LinkedViews(unittest.TestCase):
    def setUp(self):
        self.s = make_session(hold=True)
        self.s.index = 2
        self.view = PanelView()
        self.update()

    def update(self):
        self.data = self.view.present(self.s.update(self.s.epoch))

    def key(self, key):
        command = self.view.route(key, self.data)
        if command:
            self.s.key("progress", command)
        self.update()

    def pointer(self, x, y):
        return click("progress", self.data, 51, 17, f"\033[<0;{x + 1};{y + 1}M".encode())

    def press(self, action):
        x, y, text, _ = next(b for b in buttons("progress", self.data, 51, 17) if b[-1] == action)
        self.key(self.pointer(x + len(text) // 2, y))

    def output(self):
        return "\n".join(draw("progress", self.data, 51, 17, 0))

    def test_guide_finds_selected_tool_and_never_changes_the_recorded_action(self):
        self.key("review/2")
        self.press("panel/Guide")
        self.assertEqual(NAMES[self.view.index], "Read")
        self.assertIn("EXAMPLE", self.output())
        self.press("\r")
        self.assertIn("Replay example", self.output())
        self.assertIn("panel.py", self.output())
        self.assertIn("Open", self.output())
        self.key("/")
        self.assertEqual(self.data["guide"], "grid")
        seen = set()
        for i in range(4):
            seen.update(grid_hits(45, 10, self.view.index).values())
            self.key("]")
        self.assertEqual(seen, set(range(COUNT)))
        self.key("[")
        self.assertEqual(self.view.index, 24)
        self.key("]")
        x, y = next(xy for xy, t in grid_hits(45, 10, 0).items() if t == 3)
        self.key(self.pointer(3 + x, 4 + y))
        self.assertEqual(self.view.index, 3)
        self.assertEqual(self.data["guide"], "card")
        self.assertEqual(self.data["review"]["seq"], 2)
        self.assertIn("EDIT", self.output())
        self.key(click("progress", self.data, 51, 17, b"\033[<64;18;7M"))
        self.assertEqual(self.view.index, 2)
        self.assertEqual(self.data["review"]["seq"], 2)

    def test_guide_uses_selected_call_then_latest_without_crossing_turns(self):
        s = make_session(demo=False, hold=True)
        feed = Mock()
        feed.poll.return_value = [
            dict(id=i, time=i, kind="read", toolName="Web fetch",
                 callDetail="WebFetch · example.org/" + leaf)
            for i, leaf in enumerate(("first", "second"), 1)
        ]
        s.source = Timeline(feed, "Claude Code")
        self.s = s
        self.update()
        self.press("panel/Guide")
        self.assertIn("example.org/second", self.output())
        self.key("review/1")
        self.assertEqual(self.view.panel, "Guide")
        self.assertIn("SELECTED", self.output())
        self.assertIn("example.org/first", self.output())
        self.assertNotIn("second", self.output())
        for pane in ("activity", "progress"):
            text = "".join(draw(pane, dict(self.data, lower="Inside"), 51, 17, 0))
            self.assertIn("example.org/first", text)
        self.assertNotIn("example.org", repr(panels.snapshot(self.data)))
        self.key("x")
        self.data["frames"].append(dict(kind="start", seq=3, state="working", time=3))
        self.assertNotIn("example.org", self.output())
        self.assertIn("EXAMPLE", self.output())

    def test_read_then_edit_links_only_an_earlier_matching_name(self):
        self.s.index = 4
        self.update()
        self.assertIn("Read at +00:08", self.output())
        self.key("review/2")
        self.assertIn("L18-42", self.output())
        self.assertNotIn("Edit at", self.output())
        self.press("panel/Guide")
        self.assertIn("18-42", self.output())
        self.press("\r")
        self.assertIn("L18-42", self.output())
        self.key("review/4")
        self.press("panel/Inside")
        self.data["frames"][3] = dict(kind="unknown", seq=3, time=12)
        self.assertNotIn("Read at", self.output())

    def test_page_endings_stay_distinct_in_card_and_flow(self):
        self.s.index = 10
        self.update()
        self.press("panel/Guide")
        for suffix in ("linux", "macos", "agents"):
            detail = "WebFetch · docs.example.org/…/getting-started-with-" + suffix
            self.data["frames"][-1]["callDetail"] = detail
            for mode in ("card", "flow"):
                for width, height in ((45, 16), (51, 17), (80, 24)):
                    with self.subTest(suffix=suffix, mode=mode, width=width):
                        data = dict(self.data, guide=mode)
                        rows = draw("progress", data, width, height, 0)
                        self.assertIn(suffix, "".join(rows))
                        self.assertIn("docs.example.org", "".join(rows))

    def test_missing_target_keeps_call_identity_in_card_and_flow(self):
        feed = Mock()
        feed.poll.return_value = [
            dict(id=1, time=1, kind="read", toolName="Read", callDetail="first.py"),
            dict(id=2, time=2, kind="read", toolName="Read"),
            dict(id=3, time=3, kind="read", toolName="Read", callDetail="last.py"),
        ]
        self.s = make_session(demo=False, hold=True)
        self.s.source = Timeline(feed, "Claude Code")
        self.update()
        self.press("panel/Guide")
        self.assertIn("last.py", self.output())
        self.key("review/2")
        for mode in ("card", "flow"):
            self.assertEqual(self.data["guide"], mode)
            text = self.output()
            self.assertIn("Target unavailable", text)
            self.assertIn("selected", text.lower())
            self.assertNotIn(".py", text)
            self.key("\r")
        self.key("x")
        self.assertIn("last.py", self.output())

    def test_withheld_page_keeps_operation_without_borrowing_a_page(self):
        for operation in ("WebFetch", "web_fetch", "open_page", "find_in_page"):
            with self.subTest(operation=operation):
                self.view = PanelView()
                feed = Mock()
                feed.poll.return_value = [
                    dict(id=i, time=i, kind="read", toolName="Web fetch", callDetail=detail)
                    for i, detail in enumerate((
                        operation + " · example.org/first", operation,
                        operation + " · example.org/second",
                    ), 1)
                ]
                self.s = make_session(demo=False, hold=True)
                self.s.source = Timeline(feed, "Claude Code")
                self.update()
                self.press("panel/Guide")
                self.key("review/2")
                for mode in ("card", "flow"):
                    self.assertEqual(self.data["guide"], mode)
                    text = self.output()
                    self.assertIn(operation + " · Target unavailable", text)
                    self.assertNotIn("example.org", text)
                    self.key("\r")
                self.key("x")
                self.assertIn("example.org/second", self.output())
                self.assertNotIn("Target unavailable", self.output())

    def test_tab_cycles_all_panels_without_changing_positions(self):
        positions = {}
        for name in panels.TABS:
            self.assertEqual(panels.active(self.data), name)
            self.assertTrue(self.output())
            for x, y, label, key in buttons("progress", self.data, 51, 17):
                if y == 2:
                    self.assertEqual(x, positions.setdefault(key, x))
            self.key("\t")
        self.assertEqual(len(positions), len(panels.TABS))
        self.assertEqual(panels.active(self.data), "Inside")

    def test_map_click_drives_both_panes_and_history_remains_available(self):
        self.press("panel/Map")
        x, y = next(
            xy
            for xy, i in panels.step_map.hits(panels.snapshot(self.data), 45, 10).items()
            if i == 1
        )
        self.key(self.pointer(3 + x, 4 + y))
        self.assertEqual(self.data["review"]["seq"], 1)
        self.assertIn("Search", self.output())
        self.assertIn("SEARCH", "".join(draw("activity", self.data, 51, 17, 0)))
        self.press("panel/History")
        self.assertTrue(self.data["history"])
        self.press("panel/Summary")
        self.assertIn("Recent activity", self.output())
        self.key("review/2")
        self.assertIn("Open", self.output())
        self.key("x")
        self.assertIsNone(self.data["review"])

    def test_one_lesson_and_its_evidence_follow_the_same_call_during_burst(self):
        s = make_session(demo=False, hold=True)
        feed = Mock()
        feed.poll.side_effect = [
            [dict(id=1, time=1, kind="start"), dict(id=2, time=2, kind="read", durationMs=84)],
            [dict(id=3, time=3, kind="edit")],
        ]
        s.source = Timeline(feed, "Codex")
        s.update(s.epoch)
        data = s.update(s.epoch + 1)
        self.assertEqual(data["lesson"]["kind"], "read")
        self.assertIn("84 ms", "".join(draw("progress", data, 51, 17, 0)))
        self.assertIn("READ", "".join(draw("activity", data, 51, 17, 0)))
        s.key("activity", "l")
        data = s.update(s.epoch + 1.1)
        self.assertNotIn("lesson", data)
        self.assertIn("Edit", "".join(draw("progress", data, 51, 17, 0)))

    def test_completed_view_keeps_last_call_and_drops_detached_live_evidence(self):
        self.s.index = len(self.s.example) - 2
        self.update()
        event, label = panels.focus(panels.snapshot(self.data))
        self.assertEqual(label, "Last action")
        self.assertNotEqual(event["kind"], "complete")
        self.data["health"] = "unavailable"
        self.assertIn("Source unavailable", self.output())
        self.data["review"] = event
        self.assertIn("Selected", self.output())

    def test_contributor_panel_input_omits_raw_provider_and_commentary_fields(self):
        private = dict(self.data["frames"][-1], public="SECRET", args="SECRET", raw="SECRET")
        sample = panels.snapshot(dict(self.data, frames=[private], review=private, lesson=private))
        self.assertNotIn("SECRET", repr(sample))
        for w, h in ((12, 4), (32, 10), (44, 16), (51, 17), (70, 30)):
            for panel in panels.TABS:
                for guide in ("grid", "flow", "card"):
                    data = dict(self.data, lower=panel, guide=guide, history=panel == "History")
                    self.assertEqual(len(draw("progress", data, w, h, 0)), h)


if __name__ == "__main__":
    unittest.main()
