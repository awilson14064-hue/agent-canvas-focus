"""Offline terminal body checks. The fixtures contain only synthetic events."""

import unittest
from unicodedata import category, east_asian_width

if __package__:
    from .native_content import content, details_hits
    from .preferences import STYLES
else:
    from native_content import content, details_hits
    from preferences import STYLES


VIEWS = ("main", "activity", "progress")
ROLES = {"ink", "dim", "accent", "peer", "warn", "success"}


TOOLS = (
    "Shell",
    "Read",
    "Search",
    "Edit",
    "List files",
    "View image",
    "Tool call",
    "Message",
    "Delegate",
    "Helper finished",
    "Git",
    "Test",
    "Python",
    "Web search",
    "Web fetch",
)


def frame(kind, seq, state="working", peer="", public=""):
    return dict(kind=kind, seq=seq, time=seq * 4, state=state, peer=peer, public=public)


def snapshot():
    frames = [
        frame("start", 0),
        frame("read", 1),
        frame("read", 2),
        frame("delegate", 3, peer="Agent 1"),
        frame("wait", 4, "waiting", "Agent 1"),
        frame("reply", 5, "waiting", "Agent 1"),
        frame("resume", 6),
        frame("update", 7, public="Changing how focus returns to the editor."),
        frame("edit", 8),
        frame("check", 9),
    ]
    return dict(
        frames=frames,
        peers=[frames[5]],
        lastUpdate=frames[7],
        health="connected",
        demo=True,
        prose=False,
        style="relay",
    )


def text(view, snap, width=56, height=28):
    return "\n".join(run[2] for run in content(view, snap, width, height, 1.7))


class NativeContentTests(unittest.TestCase):
    def check_runs(self, runs, width, height):
        painted = set()
        for x, y, string, role in runs:
            self.assertIn(role, ROLES)
            self.assertTrue(0 <= y < height)
            self.assertTrue(0 <= x and x + len(string) <= width)
            self.assertTrue(string.isprintable())
            for i, char in enumerate(string):
                self.assertNotIn(east_asian_width(char), {"W", "F"})
                self.assertNotEqual(category(char)[0], "M")
                self.assertNotIn((x + i, y), painted)
                painted.add((x + i, y))
        self.assertTrue(painted)

    def test_stays_inside_body_even_at_compact_sizes(self):
        snap = snapshot()
        for w, h in ((1, 1), (28, 6), (33, 9), (39, 12), (80, 33), (170, 60)):
            for view in VIEWS:
                for style in STYLES:
                    with self.subTest(w=w, h=h, view=view, style=style):
                        runs = content(view, dict(snap, style=style), w, h, 9)
                        self.check_runs(runs, w, h)
        self.assertFalse(content("main", snap, 0, 0, 0))

    def test_distinct_motion_static_and_nonworking_states(self):
        variants = set()
        snap = snapshot()
        for style in STYLES:
            snap["style"] = style

            def picture(t, still=False):
                return tuple(content("activity", snap, 56, 15, t, still))

            variants.add(picture(0))
            self.assertNotEqual(picture(0), picture(1))
            self.assertEqual(picture(0, True), picture(1, True))
        self.assertEqual(len(variants), len(STYLES))
        glyphs = set()
        for state in ("working", "waiting", "attention", "unknown", "complete"):
            snap["frames"] = [frame("update", 5, state)]
            glyphs.add(tuple((x, y, t) for x, y, t, _ in picture(0) if ord(t[0]) >= 0x2800))
            if state in ("unknown", "complete"):
                self.assertEqual(picture(0), picture(1))
        self.assertEqual(len(glyphs), 5)

    def test_learning_icons_are_distinct_and_described_at_real_sizes(self):
        names = TOOLS
        for w, h in ((50, 14), (54, 16), (70, 22)):
            icons = set()
            for name in names:
                sample = dict(
                    frame("check" if name in ("Test", "View image") else "tool", 1), toolName=name
                )
                data = dict(frames=[sample], style="relay")
                runs = content("activity", data, w, h, 0, True)
                self.check_runs(runs, w, h)
                labels = [s for x, y, s, _ in runs if ord(s[0]) < 0x2800]
                with self.subTest(name=name, size=(w, h)):
                    self.assertIn(name.upper(), labels)
                    self.assertTrue(any(s.endswith(".") for s in labels))
                    self.assertNotIn("…", "".join(labels))
                    icons.add(
                        tuple(
                            (x, y, s)
                            for x, y, s, _ in runs
                            if ord(s[0]) >= 0x2800 and w // 3 <= x <= w * 2 // 3
                        )
                    )
            self.assertEqual(len(icons), len(names))

    def test_process_details_fit_laptop_with_four_or_five_steps(self):
        for height in (10, 11):
            icons = set()
            explanations = set()
            for name in TOOLS:
                snap = dict(snapshot(), details=True, learn=False)
                snap["frames"][-1].update(toolName=name, public="SECRET", output="SECRET")
                runs = content("activity", snap, 45, height, 1.5, True)
                with self.subTest(tool=name, height=height):
                    self.check_runs(runs, 45, height)
                    body = " ".join(s for _, _, s, _ in runs)
                    self.assertIn(name.upper(), body)
                    self.assertIn("Recent steps", body)
                    self.assertIn("Latest", body)
                    self.assertNotIn("SECRET", body)
                    self.assertNotIn("…", body)
                    hits = details_hits(snap, 45, height)
                    self.assertEqual(sorted(hits), list(range(6, height)))
                    self.assertEqual(hits[height - 1], 9)
                    for row, seq in hits.items():
                        self.assertIn(f"+00:{seq * 4:02d}", [s for _, y, s, _ in runs if y == row])
                    icon = tuple((x, y, s) for x, y, s, _ in runs if 0x2800 <= ord(s[0]) <= 0x28FF)
                    self.assertTrue(icon)
                    icons.add(icon)
                    meaning = " ".join(s for x, y, s, _ in runs if x >= 12 and y == 1)
                    self.assertTrue(meaning.endswith("."))
                    self.assertNotIn("Success", body)
                    self.assertNotIn("Example", body)
                    explanations.add(meaning)
            self.assertEqual(len(icons), len(TOOLS))
            self.assertEqual(len(explanations), len(TOOLS))

    def test_process_review_keeps_context_and_exact_selected_time(self):
        frames = [
            frame("read", 1),
            frame("read", 2),
            frame("search", 3),
            frame("edit", 4),
            dict(frame("check", 5), toolName="Test"),
        ]
        data = dict(frames=frames, details=True, review=dict(frames[0]), demo=True)
        body = text("activity", data, 45, 10)
        self.assertIn("READ", body)
        self.assertIn("Selected", body)
        self.assertIn("Read ×2", body)
        self.assertIn("1 of 5", body)
        self.assertEqual(details_hits(data, 45, 10), {6: 1, 7: 3, 8: 4, 9: 5})
        self.assertIn("+00:04", body)
        self.assertNotIn("+00:08", body)
        self.assertLess(body.index("Read ×2"), body.index("Search"))
        self.assertLess(body.index("Search"), body.index("Edit"))
        self.assertLess(body.index("Edit"), body.index("Test"))
        # A detached review should never suggest the current events are adjacent.
        data["review"] = frame("delegate", 0, peer="Agent 1")
        stale = text("activity", data, 45, 10)
        self.assertIn("Main → Agent 1", stale)
        self.assertIn("1 event", stale)
        self.assertNotIn("Test", stale)
        self.assertNotIn("Read ×2", stale)

    def test_inspector_binds_metrics_to_exact_event_and_keeps_failures_visible(self):
        events = [
            frame("start", 1),
            dict(
                frame("command", 2), toolName="Test", durationMs=15, exitCode=0, outcome="success"
            ),
            dict(
                frame("command", 3), toolName="Test", durationMs=4237, exitCode=1, outcome="failed"
            ),
            dict(
                frame("command", 4), toolName="Test", durationMs=1000, exitCode=1, outcome="failed"
            ),
            frame("complete", 5, "complete"),
        ]
        data = dict(frames=events, details=True, review=dict(events[2]), demo=True)
        runs = content("activity", data, 45, 10, 0)
        self.check_runs(runs, 45, 10)
        card = " ".join(t for x, y, t, _ in runs if x >= 12 and y < 5)
        self.assertIn("TEST", card)
        self.assertIn("! Failed", card)
        self.assertNotIn("Success", card)
        self.assertIn("Duration", card)
        self.assertIn("4.24 s", card)
        self.assertIn("Exit code", card)
        self.assertIn("1", [s for _, y, s, _ in runs if y == 4])
        body = " ".join(t for _, _, t, _ in runs)
        self.assertIn("3 of 5", body)
        self.assertIn("Test ×2", body)
        self.assertNotIn("Test ×3", body)
        self.assertIn("15 ms", body)
        self.assertIn("✓ Success", body)
        self.assertIn("Turn finished", body)
        self.assertEqual(details_hits(data, 45, 10), {6: 1, 7: 2, 8: 3, 9: 5})
        self.assertIn((0, 8, "▶", "peer"), runs)
        self.assertNotIn("+00:16", body)

    def test_inspector_only_displays_verified_values(self):
        for duration, code in ((True, True), (-1, 1.5), (float("inf"), "0"), (float("nan"), None)):
            event = dict(
                frame("command", 1),
                durationMs=duration,
                exitCode=code,
                outcome="SECRET",
                toolName="SECRET",
                actor="SECRET",
            )
            body = text("activity", dict(frames=[event], details=True), 45, 10)
            for key in ("Duration", "Exit code", "Success", "Failed", "SECRET"):
                self.assertNotIn(key, body)
        event = dict(frame("command", 1), exitCode=0, durationMs=0, toolName="Git")
        body = text("activity", dict(frames=[event], details=True), 45, 10)
        self.assertIn("Exit code", body)
        self.assertIn("0 ms", body)
        self.assertNotIn("Success", body)
        error = dict(frame("warning", 2), outcome="failed", toolName="Python")
        body = text("activity", dict(frames=[error], details=True), 45, 10)
        self.assertIn("PYTHON", body)
        self.assertIn("! Failed", body)

    def test_inspector_hit_targets_follow_resize_and_selection(self):
        snap = dict(snapshot(), details=True)
        for idx in range(len(snap["frames"])):
            event = snap["frames"][idx]
            snap["review"] = event
            for w, h in ((20, 5), (28, 6), (38, 8), (45, 10), (45, 11), (60, 14), (88, 22)):
                runs = content("activity", snap, w, h, 0)
                self.check_runs(runs, w, h)
                hits = details_hits(snap, w, h)
                self.assertTrue(hits)
                for row, seq in hits.items():
                    self.assertIn(f"+00:{seq * 4:02d}", [s for _, y, s, _ in runs if y == row])
                selected = [y for x, y, t, _ in runs if x == 0 and t == "▶"]
                self.assertEqual(len(selected), 1)
                self.assertEqual(hits[selected[0]], idx)
        self.assertFalse(details_hits(dict(snap, review=None, health="unlinked"), 45, 10))
        self.assertFalse(details_hits(dict(snap, frames=[], review=None), 45, 10))

    def test_details_stay_bounded_private_and_honest_on_loss_of_signal(self):
        unsafe = dict(frame("command", 7), toolName="Git SECRET", input="SECRET", output="SECRET")
        data = dict(details=True, frames=[unsafe], prose=True)
        for w, h in ((12, 1), (22, 11), (28, 6), (35, 10), (45, 10), (46, 14), (70, 20)):
            runs = content("activity", data, w, h, 0)
            self.check_runs(runs, w, h)
            self.assertNotIn("SECRET", "".join(s for _, _, s, _ in runs))
        stale = dict(data, health="unavailable", frames=[frame("complete", 7, "complete")])
        body = text("activity", stale, 45, 10)
        self.assertIn("Source unavailable", body)
        self.assertNotIn("Turn finished", body)
        self.assertNotIn("Recent steps", body)
        empty = dict(data, frames=[])
        self.assertIn("Waiting for the first event.", text("activity", empty, 45, 10))

    def test_view_image_overrides_check_without_relabeling_generic_checks(self):
        image = dict(frame("check", 1), toolName="View image")
        check = frame("check", 2)
        for w, h in ((24, 4), (28, 6), (36, 10), (50, 14)):
            with self.subTest(size=(w, h)):
                body = text("activity", {"frames": [image]}, w, h)
                self.assertIn("VIEW IMAGE", body)
                self.assertIn("Opens an image", body)
                self.assertNotIn("CHECK", body)
                plain = text("activity", {"frames": [check]}, w, h)
                self.assertIn("CHECK", plain)
                self.assertNotIn("VIEW IMAGE", plain)

        def icon(event):
            runs = content("activity", {"frames": [event]}, 50, 14, 0, True)
            return [(x, y, glyph) for x, y, glyph, _ in runs if ord(glyph[0]) >= 0x2800]

        self.assertNotEqual(icon(image), icon(check))

    def test_compact_history_keeps_tools_separate_and_preserves_direction(self):
        events = [
            frame("reply", 1, peer="Agent 2"),
            dict(frame("command", 2), toolName="Git"),
            dict(frame("command", 3), toolName="Python"),
            dict(frame("command", 4), toolName="Python"),
            dict(frame("check", 5), toolName="View image"),
        ]
        for w, h in ((20, 4), (24, 5), (28, 6), (30, 9), (36, 10)):
            runs = content("main", {"frames": events}, w, h, 0)
            self.check_runs(runs, w, h)
            body = " ".join(r[2] for r in runs)
            self.assertIn("Agent 2 → Main", body)
            self.assertIn("Git", body)
            self.assertIn("Python ×2", body)
            self.assertIn("View image", body)
            self.assertNotIn("×3", body)

    def test_learning_ignores_raw_commands_and_respects_classic_mode(self):
        sample = dict(frame("command", 1), toolName="Git SECRET", command="SECRET")
        data = dict(frames=[sample], style="orbit")
        learn = text("activity", data, 50, 14)
        self.assertNotIn("SECRET", learn)
        self.assertIn("A shell runs a program", learn)
        classic = text("activity", dict(data, learn=False), 50, 14)
        self.assertIn("Ran a command", classic)
        self.assertNotIn("A shell runs a program", classic)
        disconnected = text("activity", dict(data, health="unavailable"))
        self.assertNotIn("SHELL", disconnected)
        self.assertIn("Source unavailable", disconnected)

    def test_status_illustrates_turn_state_independently_of_tools(self):
        states = {
            "working": "WORKING",
            "waiting": "WAITING",
            "attention": "NEEDS ATTENTION",
            "complete": "TURN FINISHED",
            "unknown": "STATUS UNAVAILABLE",
            "idle": "IDLE",
        }
        icons = set()
        for state, heading in states.items():
            with self.subTest(state=state):
                event = dict(frame("command", 3, state), toolName="Git")
                data = dict(frames=[event], learn=False, demo=True, style="orbit")

                def render(phase, still=False):
                    runs = content("activity", data, 45, 10, phase, still)
                    self.check_runs(runs, 45, 10)
                    return runs

                def picture(runs):
                    return tuple((x, y, s) for x, y, s, _ in runs if 0x2800 <= ord(s[0]) <= 0x28FF)

                runs = render(0)
                words = " ".join(s for _, _, s, _ in runs)
                self.assertIn(heading, words)
                self.assertIn("Git command", words)
                self.assertIn("+00:12", words)
                self.assertNotIn("…", words)
                self.assertNotIn("%", words)
                self.assertTrue(picture(runs))
                icons.add(picture(runs))
                self.assertEqual(render(0, True), render(2, True))
                if state in ("working", "waiting", "attention"):
                    self.assertNotEqual(picture(runs), picture(render(1)))
                else:
                    self.assertEqual(runs, render(1))
                event.update(kind="read", toolName="Read")
                self.assertEqual(picture(runs), picture(render(0)))
                data["learn"] = True
                self.assertNotEqual(picture(runs), picture(render(0)))
        self.assertEqual(len(icons), len(states))

    def test_status_distinguishes_helpers_pauses_and_missing_signals(self):
        helper = frame("helper_done", 5, peer="Agent 3")
        data = dict(frames=[helper], learn=False, demo=True)
        active = text("activity", data, 45, 10)
        self.assertIn("WORKING", active)
        self.assertIn("Agent 3 finished", active)
        self.assertNotIn("TURN FINISHED", active)
        reply = frame("reply", 6, "waiting", peer="Agent 3")
        data["frames"].append(reply)
        waiting = text("activity", data, 45, 10)
        self.assertIn("WAITING", waiting)
        self.assertIn("Agent 3 → Main", waiting)
        self.assertIn("+00:24", waiting)
        self.assertNotIn("+00:20", waiting)
        paused = dict(data, paused=True)
        self.assertIn("VIEW PAUSED", text("activity", paused, 45, 10))
        self.assertEqual(
            content("activity", paused, 45, 10, 0), content("activity", paused, 45, 10, 1)
        )
        for health, label in (
            ("unlinked", "No chat linked"),
            ("unavailable", "Source unavailable"),
        ):
            stale = dict(data, health=health, frames=[frame("complete", 7, "complete")])
            body = text("activity", stale, 45, 10)
            self.assertIn(label, body)
            self.assertNotIn("Turn finished", body)
            self.assertNotIn("TURN FINISHED", body)
            self.assertNotIn("+00:28", body)

    def test_status_pairs_last_action_with_its_own_time_and_turn(self):
        events = [dict(frame("check", 3), toolName="View image"), frame("complete", 5, "complete")]
        data = dict(frames=events, learn=False, demo=True)
        body = text("activity", data, 45, 10)
        self.assertIn("TURN FINISHED", body)
        self.assertIn("LAST ACTION", body)
        self.assertIn("View image", body)
        self.assertIn("+00:12", body)
        self.assertNotIn("+00:20", body)
        events.insert(1, frame("start", 4))
        new_turn = text("activity", data, 45, 10)
        self.assertIn("REPORTED", new_turn)
        self.assertIn("+00:20", new_turn)
        self.assertNotIn("View image", new_turn)

    def test_status_layout_stays_private_and_within_bounds(self):
        event = dict(frame("command", 3), toolName="SECRET", public="SECRET", command="SECRET")
        data = dict(frames=[event], learn=False, demo=True, prose=True)
        for w, h in ((12, 1), (22, 3), (28, 6), (33, 9), (38, 8), (45, 10), (45, 11), (74, 22)):
            for style in STYLES:
                runs = content("activity", dict(data, style=style), w, h, 0)
                self.check_runs(runs, w, h)
                self.assertNotIn("SECRET", "".join(s for _, _, s, _ in runs))

    def test_progress_counts_recognized_shell_actions_like_details(self):
        frames = [
            frame("update", 1, public="Reading."),
            frame("read", 2),
            dict(frame("command", 3), toolName="Read"),
            frame("update", 4, public="Checking a long sequence of quick calls. " * 4),
            *(dict(frame("command", n), toolName="Test") for n in (5, 6, 7)),
            frame("complete", 8, "complete"),
        ]
        snap = dict(frames=frames, health="connected", demo=True, prose=True)
        body = text("progress", snap, 45, 10)
        for label, count in (("Tests", 3), ("Lookups", 2), ("Updates", 2)):
            self.assertRegex(body, rf"{label}\s+{count}")
        self.assertNotIn("Actions", body)

    def test_newest_first_grouping_and_direction(self):
        snap = snapshot()
        body = text("main", snap)
        self.assertLess(body.index("+00:36"), body.index("+00:32"))
        self.assertIn("Read project files ×2", body)
        self.assertIn("Main → Agent 1", body)
        self.assertIn("Agent 1 → Main", body)
        self.assertIn("Latest helper events", body)
        self.assertIn("Checked the work", text("main", snap, 28, 6))
        self.assertIn("Agent 1 → Main", text("progress", snap))
        self.assertIn("Recent activity", text("progress", snap))
        done = frame("helper_done", 10, peer="Agent 2")
        self.assertNotIn("→", text("progress", dict(frames=[done], peers=[done])))
        self.assertIn("Agent 2 finished", text("progress", dict(frames=[done])))

    def test_unavailable_source_can_never_look_complete(self):
        for view in VIEWS:
            self.assertIn("No chat linked", text(view, dict(frames=[], health="unlinked")))
            self.assertIn("Source unavailable", text(view, dict(frames=[], health="unavailable")))
        stale = dict(frames=[frame("complete", 4, "complete")], health="unavailable")
        self.assertIn("STATUS UNAVAILABLE", text("activity", stale))
        self.assertNotIn("TURN FINISHED", text("activity", stale))
        self.assertIn("Last known events", text("main", stale))

    def test_prose_and_unsafe_fields_are_gated(self):
        update = frame("update", 4, public="Optional\ntext\x1b[1m!\u202e界")
        update["summary"] = "SECRET"
        tool = frame("edit", 5, public="SECRET", peer="SECRET")
        snap = dict(frames=[update, tool], peers=[tool], lastUpdate=update)
        for view in VIEWS:
            self.assertNotIn("Optional", text(view, snap))
            active = dict(snap, prose=True)
            self.assertNotIn("SECRET", text(view, active))
            self.check_runs(content(view, active, 40, 12, 5), 40, 12)
        self.assertIn("Optional text!", text("progress", active))


if __name__ == "__main__":
    unittest.main()
