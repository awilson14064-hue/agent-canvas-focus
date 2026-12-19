"""Synthetic examples only, with no CLI, session or display dependencies."""

import json
import unittest

if __package__:
    from .model import ViewModel, from_public_feed
else:
    from model import ViewModel, from_public_feed


class ViewModelTests(unittest.TestCase):
    def setUp(self):
        self.model = ViewModel()
        self.sequence = 0

    def step(self, kind, state, activity, progress):
        self.sequence += 1
        result = self.model.apply(
            dict(id=self.sequence, kind=kind, time=self.sequence / 2, text="PRIVATE")
        )
        self.assertEqual(set(result), {"state", "activity", "progress", "summary"})
        self.assertEqual(result["state"], state)
        self.assertIs(result["activity"], activity)
        self.assertIs(result["progress"], progress)
        self.assertIsInstance(result["summary"], str)
        self.assertTrue(result["summary"])
        self.assertNotIn("PRIVATE", json.dumps(result))
        return result

    def test_activity_then_progress_and_explicit_collapse(self):
        self.step("start", "working", False, False)
        for kind in ("read", "search", "edit", "check"):
            self.step(kind, "working", True, False)
        self.step("delegate", "working", True, True)
        self.step("reply", "working", True, True)
        self.step("update", "working", True, True)
        self.step("check", "working", True, True)
        self.step("complete", "complete", True, True)
        self.step("collapse", "complete", False, False)
        self.step("start", "working", False, False)

    def test_complete_never_invents_a_view(self):
        self.step("start", "working", False, False)
        self.step("complete", "complete", False, False)
        self.step("start", "working", False, False)
        self.step("read", "working", True, False)
        self.step("complete", "complete", True, False)
        self.step("start", "working", False, False)

    def test_commands_and_tools_open_only_activity(self):
        for kind, summary in (("command", "Ran a command"), ("tool", "Used a tool")):
            self.step("start", "working", False, False)
            self.assertEqual(self.step(kind, "working", True, False)["summary"], summary)

    def test_helper_completion_is_separate_from_chat_completion_and_reply(self):
        self.step("start", "working", False, False)
        done = self.step("helper_done", "working", True, True)
        self.assertEqual(done["summary"], "A helper finished a task")
        self.step("wait", "waiting", True, True)
        self.step("helper_done", "waiting", True, True)
        self.step("collapse", "waiting", True, True)

    def test_unresolved_states_remain_visible(self):
        self.step("start", "working", False, False)
        self.step("update", "working", True, True)
        for kind, state in (
            ("wait", "waiting"),
            ("attention", "attention"),
            ("unknown", "unknown"),
        ):
            before = self.step(kind, state, True, True)
            self.assertEqual(self.step("collapse", state, True, True), before)
            self.step("reply", state, True, True)
            self.step("resume", "working", True, True)

    def test_each_progress_event_can_open_both_views(self):
        for kind, state in (
            ("delegate", "working"),
            ("message", "working"),
            ("reply", "working"),
            ("wait", "waiting"),
            ("attention", "attention"),
            ("update", "working"),
        ):
            self.step("start", "working", False, False)
            self.step(kind, state, True, True)

    def test_replayed_ids_and_returned_dicts_cannot_rewind_the_view(self):
        first = dict(id="first", kind="start", time=0)
        self.model.apply(first)
        current = self.model.apply(dict(id="next", kind="attention", time=2))
        replay = self.model.apply(first)
        self.assertEqual(replay, current)
        replay["activity"] = False
        self.assertEqual(self.model.apply(dict(first, kind="complete")), current)

    def test_only_last_512_distinct_ids_are_remembered(self):
        for i in range(513):
            self.model.apply(dict(id=i, kind="command", time=i))
        retained = self.model.apply(dict(id=1, kind="attention", time=513))
        self.assertEqual(retained["summary"], "Ran a command")
        evicted = self.model.apply(dict(id=0, kind="attention", time=513))
        self.assertEqual(evicted["state"], "attention")

    def test_time_validation_is_atomic_and_accepts_equal_times(self):
        self.model.apply(dict(id="one", kind="start", time=1))
        for invalid in (-1, 0, float("nan"), float("inf"), True, "1", None):
            with self.assertRaises(ValueError):
                self.model.apply(dict(id="two", kind="complete", time=invalid))
        with self.assertRaises(ValueError):
            self.model.apply(dict(id="two", kind="private", time=2))
        result = self.model.apply(dict(id="two", kind="read", time=1))
        self.assertTrue(result["activity"])
        self.assertEqual(result["state"], "working")


class FeedAdapterTests(unittest.TestCase):
    def test_category_mapping_excludes_all_free_text(self):
        for category, kind in (
            ("reading", "read"),
            ("searching", "search"),
            ("editing", "edit"),
            ("viewing", "check"),
            ("attention", "warning"),
            ("working", "command"),
            ("tool", "tool"),
            ("update", "update"),
            ("unsupported", "unknown"),
        ):
            record = dict(
                category=category,
                id="item:source",
                text="PRIVATE",
                files=["PRIVATE"],
                output="PRIVATE",
            )
            self.assertEqual(
                from_public_feed(record, event_id="safe", time=1),
                dict(id="safe", kind=kind, time=1),
            )

    def test_feed_text_and_unverified_actions_cannot_claim_a_directed_send(self):
        for category, source in (
            ("update", "item:agent"),
            ("message", "item:unspecified"),
            ("delegating", "item:helper:interacted"),
        ):
            record = dict(id=source, category=category, text="Sent a message")
            self.assertNotEqual(from_public_feed(record, time=0)["kind"], "message")

    def test_only_explicit_main_lifecycle_establishes_completion(self):
        model = ViewModel()
        records = [
            ("working", "lifecycle:task_started:1", "start"),
            ("delegating", "item:helper:started", "delegate"),
            ("delegating", "item:helper:completed", "helper_done"),
            ("delegating", "item:other:finished", "helper_done"),
            ("update", "item:message", "update"),
            ("complete", "item:command:completed", "unknown"),
            ("complete", "lifecycle:task_complete:1", "complete"),
        ]
        for time, (category, source, expected) in enumerate(records):
            record = dict(category=category, id=source, phase="final_answer")
            event = from_public_feed(record, time=time)
            self.assertEqual(event["kind"], expected)
            self.assertEqual(model.apply(event)["state"] == "complete", expected == "complete")

    def test_step_warning_does_not_change_turn_state(self):
        for status in ("failed", "cancelled"):
            record = dict(id="item:change", category="editing", status=status)
            event = from_public_feed(record, time=0)
            self.assertEqual(event["kind"], "warning")
            model = ViewModel()
            model.apply(dict(id="a", kind="start", time=0))
            self.assertEqual(model.apply(event)["state"], "working")


if __name__ == "__main__":
    unittest.main()
