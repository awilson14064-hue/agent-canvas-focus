"""Claude activity fixtures. No live conversations or control sockets."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import claude_source as source
else:
    import claude_source as source


STAMP = "2026-12-01T00:00:00.200Z"
TEXT = {"type": "text", "text": "SENSITIVE"}


def row(number, role, *blocks, stop=None, **extra):
    return (
        dict(
            type=role,
            timestamp=STAMP,
            uuid=f"private-{number}",
            sessionId="selected",
            isSidechain=False,
            message=dict(role=role, content=blocks, stop_reason=stop),
        )
        | extra
    )


def call(number, name, ident):
    block = dict(type="tool_use", id=ident, name=name, input={"command": "SENSITIVE"})
    return row(number, "assistant", block, stop="tool_use")


def result(number, ident, error=False, **extra):
    block = dict(type="tool_result", tool_use_id=ident, content="SENSITIVE", is_error=error)
    return row(number, "user", block, **extra)


class ClaudeSourceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "SENSITIVE.jsonl"
        self.reader = source.ClaudeSource(self.path)

    def add(self, *rows):
        with self.path.open("a") as stream:
            for record in rows:
                stream.write(json.dumps(record) + "\n")

    def kinds(self):
        return [e["kind"] for e in self.reader.poll()]

    def test_only_explicit_visible_end_of_main_turn_completes(self):
        start = row(1, "user", TEXT, turnOrigin="human")
        hidden = {"type": "thinking", "thinking": "SENSITIVE"}
        self.add(
            start,
            row(2, "assistant", hidden, stop="end_turn"),
            row(3, "assistant", TEXT, stop="end_turn", isSidechain=True),
            row(4, "assistant", TEXT, stop="end_turn", sessionId="other"),
            row(5, "assistant", TEXT, stop="stop_sequence"),
            row(6, "assistant", TEXT, stop="end_turn", timestamp="bad"),
            row(7, "user", TEXT, isMeta=True, turnOrigin="human"),
        )
        self.assertEqual(self.kinds(), ["start", "update"])
        self.assertEqual(self.reader.poll(), [])
        final = json.dumps(row(8, "assistant", TEXT, stop="end_turn"))
        with self.path.open("a") as stream:
            stream.write(final)
        self.assertEqual(self.reader.poll(), [])
        with self.path.open("a") as stream:
            stream.write("\n" + final + "\n")
        self.assertEqual(self.kinds(), ["complete"])

    def test_fetch_and_file_stay_with_their_own_result(self):
        fetch = call(1, "WebFetch", "a")
        fetch["message"]["content"][0]["input"] = dict(
            url="https://docs.example.org/intro?key=SENSITIVE", prompt="SENSITIVE"
        )
        read = call(2, "Read", "b")
        read["message"]["content"][0]["input"] = dict(file_path="C:/SENSITIVE/README.md")
        self.add(fetch, read)
        self.assertEqual(self.reader.poll(), [])
        self.assertNotIn("SENSITIVE", repr(self.reader._tools))
        self.add(result(3, "b"), result(4, "a"))
        events = self.reader.poll()
        self.assertEqual([e["callDetail"] for e in events],
                         ["Read · README.md", "WebFetch · docs.example.org/intro"])
        self.assertEqual(events[1]["toolName"], "Web fetch")
        self.assertNotIn("SENSITIVE", json.dumps(events))

    def test_read_range_requires_an_explicit_bounded_request(self):
        for i, (start, limit) in enumerate(((18, 25), (True, 8), (0, -1), (1, 10**12))):
            read = call(i * 2 + 1, "Read", str(i))
            read["message"]["content"][0]["input"] = {
                "file_path": "/SENSITIVE/panel.py", "offset": start, "limit": limit,
            }
            self.add(read, result(i * 2 + 2, str(i)))
        self.assertEqual([e["callDetail"] for e in self.reader.poll()],
                         ["Read · panel.py L18-42"] + ["Read · panel.py"] * 3)

    def test_tool_results_pair_by_id_and_omit_content(self):
        self.add(
            row(1, "user", TEXT, promptId="SENSITIVE"),
            call(2, "Read", "a"),
            call(3, "Edit", "b"),
            result(4, "b", error=True),
            result(5, "a"),
            result(6, "a"),
            call(7, "Bash", "c"),
            result(8, "c"),
            call(9, "WebSearch", "d"),
            result(10, "d"),
            call(11, "Write", "e"),
            result(12, "e"),
            call(13, "SENSITIVE", "f"),
            result(14, "f"),
        )
        events = self.reader.poll()
        self.assertEqual(
            [e["kind"] for e in events],
            ["start", "warning", "read", "command", "search", "edit", "tool"],
        )
        labels = [None, "Edit", "Read", "Bash", "WebSearch", "Write", None]
        self.assertEqual([e.get("callDetail") for e in events], labels)
        for event, label in zip(events, labels):
            expected = {"id", "time", "kind"}
            if label:
                expected.update(("toolName", "callDetail"))
            self.assertEqual(set(event), expected)
            self.assertRegex(event["id"], r"^[0-9a-f]{32}$")
            self.assertEqual(event["time"], 1796083200.2)
        self.assertNotIn("SENSITIVE", json.dumps(events))
        self.assertEqual(len({e["id"] for e in events}), len(events))

    def test_agent_status_is_independent_of_main_turn(self):
        launched = dict(agentId="SENSITIVE", status="async_launched")
        done = dict(agentId="SENSITIVE", status="completed")
        self.add(
            call(1, "Agent", "a"),
            result(2, "a", toolUseResult=launched),
            result(3, "other", toolUseResult=done),
            call(4, "Task", "b"),
            result(5, "b", toolUseResult=done),
        )
        events = self.reader.poll()
        self.assertEqual([e["kind"] for e in events], ["delegate", "delegate", "helper_done"])
        self.assertTrue(all(e["peer"] == "Helper" for e in events))
        self.assertNotIn("SENSITIVE", json.dumps(events))

    def test_question_requires_matching_result_to_resume(self):
        self.add(call(1, "AskUserQuestion", "q"), result(2, "other"))
        self.assertEqual(self.kinds(), ["wait"])
        self.add(result(3, "q"))
        self.assertEqual(self.kinds(), ["resume"])
        self.add(call(4, "AskUserQuestion", "r"), result(5, "r", error=True))
        self.assertEqual(self.kinds(), ["wait", "attention"])

    def test_mixed_results_cannot_transfer_one_helpers_status_to_another(self):
        self.add(
            call(1, "Agent", "a"),
            call(2, "Agent", "b"),
            row(
                3,
                "user",
                {"type": "tool_result", "tool_use_id": "a"},
                {"type": "tool_result", "tool_use_id": "b"},
                toolUseResult=dict(agentId="SENSITIVE", status="completed"),
            ),
        )
        self.assertEqual(self.kinds(), ["delegate", "delegate"])

    def test_invalid_records_and_errors_cannot_confirm_completion(self):
        self.add(
            row(1, "assistant", TEXT, stop="end_turn", isApiErrorMessage=True),
            row(2, "assistant", TEXT, stop="refusal"),
            row(3, "system", subtype="api_error"),
            row(4, "system", subtype="stop_hook_summary"),
            row(5, "assistant", TEXT, stop="end_turn", uuid=None),
        )
        self.assertEqual(self.kinds(), ["attention", "attention", "attention"])
        with self.path.open("ab") as stream:
            stream.write(b"{broken}\n")
        self.assertEqual(self.kinds(), ["unknown"])

    def test_replacement_truncation_and_same_size_rewrite(self):
        self.add(call(1, "Write", "a"))
        self.assertEqual(self.kinds(), [])
        self.path.unlink()
        self.add(result(2, "a"))
        self.assertEqual(self.kinds(), ["unknown"])
        self.path.write_text("")
        self.assertEqual(self.kinds(), ["unknown"])
        self.add(row(3, "assistant", TEXT, stop="end_turn"))
        self.assertEqual(self.kinds(), ["complete"])
        self.path.write_text(json.dumps(row(4, "assistant", TEXT, stop="refusal!")) + "\n")
        self.assertEqual(self.kinds(), ["unknown", "update"])

    def test_missing_file_never_discloses_path(self):
        with self.assertRaises(OSError) as problem:
            self.reader.poll()
        self.assertNotIn("SENSITIVE", str(problem.exception))

    def test_reject_symlink(self):
        try:
            self.path.symlink_to(Path(__file__))
        except OSError as exc:
            if getattr(exc, "winerror", None) == 1314:
                self.skipTest("Windows symlink creation privilege unavailable")
            raise
        with self.assertRaises(OSError):
            self.reader.poll()

    def test_startup_recovers_recent_lifecycle_with_limited_history(self):
        self.add(
            row(1, "user", TEXT, turnOrigin="human"),
            row(2, "assistant", TEXT, stop="end_turn"),
            row(3, "user", TEXT, turnOrigin="sdk"),
        )
        self.add(*(row(i, "assistant", TEXT) for i in range(4, 15)))
        with patch.object(source, "MAX_EVENTS", 4), patch.object(source, "MAX_SEEN", 8):
            self.assertEqual(self.kinds(), ["start", "update", "update", "update"])
            self.assertLessEqual(len(self.reader._seen), 8)

    def test_oversized_partial_line_cannot_inject_a_nested_completion(self):
        with patch.object(source, "MAX_READ", 1024):
            self.path.write_text("x" * 3072)
            self.assertEqual(self.kinds(), ["unknown"])
            self.add(row(1, "assistant", TEXT, stop="end_turn"))
            self.assertEqual(self.kinds(), [])
            self.add(row(2, "user", TEXT, turnOrigin="human"))
            self.assertEqual(self.kinds(), ["start"])


if __name__ == "__main__":
    unittest.main()
