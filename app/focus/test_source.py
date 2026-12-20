"""Synthetic Codex event shapes, independent of the user's sessions and UI."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import public_feed

if __package__:
    from . import source
else:
    import source


SESSION = "11111111-1111-1111-1111-111111111111"
PEER = "22222222-2222-2222-2222-222222222222"
STAMP = "2026-01-01T00:00:00Z"


def row(kind, envelope="event_msg", **fields):
    return dict(type=envelope, timestamp=STAMP, payload=dict(type=kind, **fields))


def item(item_type, ident, **fields):
    return row("item_completed", thread_id=SESSION, item=dict(type=item_type, id=ident, **fields))


def commentary(ident, text):
    return item("AgentMessage", ident, phase="commentary", content=[dict(type="Text", text=text)])


def call(ident, name):
    return row(
        "function_call",
        "response_item",
        namespace="collaboration",
        call_id=ident,
        name=name,
        status="completed",
        arguments="DO-NOT-SHOW",
    )


def interaction(ident, action="interacted", target=PEER):
    return item(
        "SubAgentActivity",
        ident,
        kind=action,
        agent_thread_id=target,
        agent_path="/root/DO-NOT-SHOW",
    )


def encode(record):
    return (json.dumps(record) + "\n").encode()


class CodexSourceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.path = self.home / "events.jsonl"
        self.path.touch()
        with closing(sqlite3.connect(self.home / "state_test.sqlite")) as db:
            db.execute("create table threads(id text, rollout_path text)")
            db.execute("insert into threads values(?,?)", (SESSION, str(self.path)))
            db.commit()
        self.source = source.CodexSource(SESSION, self.home)

    def append(self, *records):
        with self.path.open("ab") as stream:
            for record in records:
                stream.write(encode(record))

    def kinds(self):
        return [e["kind"] for e in self.source.poll()]

    def test_structured_targets_are_local_and_bounded(self):
        self.append(
            item("CommandExecution", "a", parsed_cmd=[dict(type="read", name="/tmp/private/view.py")]),
            item("FileChange", "e", changes={"src/panel.py": {}, "secret.json": {}}),
            item("McpToolCall", "b", status="completed", tool="mcp__web__web_fetch",
                 arguments=json.dumps(dict(url="https://docs.example.org/manual/guide?token=hidden#private"))),
            item("McpToolCall", "c", status="completed", tool="fetch_pr",
                 arguments={"repository_full_name": "hidden/focus", "pr_number": 8}),
            item("McpToolCall", "d", status="completed", tool="unknown",
                 arguments={"path": "hidden.py"}, result="hidden"),
        )
        events = self.source.poll()
        self.assertEqual([e.get("callDetail") for e in events], [
            "view.py", "panel.py +1", "web_fetch · docs.example.org/…/guide", "PR · focus #8", None
        ])
        for word in ("hidden", "private", "secret", "token"):
            self.assertNotIn(word, json.dumps(events))

    def test_single_confirmed_read_ranges_never_copy_shell_text(self):
        cases = [
            ("sed -n '18,42p' src/panel.py", "panel.py L18-42"),
            ("cat docs/README.md", "README.md"),
            ("cat private/credentials.json", None),
            ("cat src/one.py; cat src/two.py", None),
            ("cat $HOME/hidden.py", None),
        ]
        for i, (cmd, _) in enumerate(cases):
            self.append(item("CommandExecution", str(i), argv=["bash", "-lc", cmd],
                             parsed_cmd=[dict(type="unknown", cmd=cmd)]))
        self.assertEqual([e.get("callDetail") for e in self.source.poll()],
                         [expected for _, expected in cases])

    def test_web_actions_do_not_read_queries_or_results(self):
        self.append(
            row("web_search_call", "response_item", status="completed", id="one",
                action=dict(type="open_page", url="https://example.org/docs#hidden")),
            item("WebSearch", "one", action=dict(type="open_page", url="https://example.org/docs")),
            item("WebSearch", "two", action=dict(type="search", query="hidden")),
            item("WebSearch", "three", action=dict(type="find_in_page", url="https://hidden@site.org")),
            row("web_search_call", "response_item", status="in_progress", id="four",
                action=dict(type="open_page", url="https://hidden.org")),
        )
        events = self.source.poll()
        self.assertEqual([e["callDetail"] for e in events],
                         ["open_page · example.org/docs", "search", "find_in_page"])
        self.assertNotIn("hidden", json.dumps(events))

    def test_voice_only_close_preserves_the_turn_even_across_polls(self):
        self.append(row("task_started", turn_id="old"), item("ImageView", "shot"),
                    row("task_complete", turn_id="old"))
        self.assertEqual(self.kinds(), ["start", "check", "complete"])
        self.append(row("realtime_session_started", "realtime_item"),
                    row("transcript_segment", "realtime_item", text="private"))
        self.assertEqual(self.kinds(), [])
        self.append(row("task_started", turn_id="flush"))
        self.assertEqual(self.kinds(), [])
        self.append(item("UserMessage", "hidden"),
                    row("task_complete", turn_id="flush", duration_ms=0, last_agent_message=None),
                    row("realtime_session_closed", "realtime_item"))
        self.assertEqual(self.kinds(), [])
        self.assertEqual(source.CodexSource(SESSION, self.home).poll()[-1]["kind"], "complete")
        self.source = source.CodexSource(SESSION, self.home)
        self.assertEqual(self.kinds(), ["start", "check", "complete"])
        self.append(row("task_started", turn_id="next"))
        self.assertEqual(self.kinds(), ["start"])

    def test_voice_toggle_during_live_work_preserves_ownership_and_attention(self):
        self.append(row("task_started", turn_id="active"),
                    row("realtime_session_started", "realtime_item"),
                    row("task_started", turn_id="flush"),
                    row("task_complete", turn_id="flush", duration_ms=0),
                    row("realtime_session_closed", "realtime_item"),
                    row("turn_aborted", turn_id="active"))
        self.assertEqual(self.kinds(), ["start", "attention"])

    def test_voice_real_requests_with_attribution_start_immediately(self):
        for trigger in ("user", "realtime"):
            self.append(row("realtime_session_started", "realtime_item"),
                        row("task_started", turn_id=trigger, turn_attribution={"turn_trigger": trigger}),
                        item("UserMessage", "handoff"))
            self.assertEqual(self.kinds(), ["start"])
            self.append(row("realtime_session_closed", "realtime_item"),
                        row("task_complete", turn_id=trigger, duration_ms=0))
            self.assertEqual(self.kinds(), ["complete"])

    def test_legacy_voice_turn_resolves_on_evidence_or_one_more_poll(self):
        self.append(row("realtime_session_started", "realtime_item"),
                    row("task_started", turn_id="active"))
        self.assertEqual(self.kinds(), [])
        self.assertEqual(self.kinds(), ["start"])
        self.append(row("task_started", turn_id="next"), item("ImageView", "shot"))
        self.assertEqual(self.kinds(), ["start", "check"])
        self.append(row("task_started", turn_id="error"),
                    row("task_complete", turn_id="error", duration_ms=0, error=True))
        self.assertEqual(self.kinds(), ["start", "attention"])

    def test_only_latest_turn_seeds_new_activity_and_silence_is_silent(self):
        self.append(
            row("task_started", turn_id="old"),
            row("task_complete", turn_id="old"),
            row("task_started", turn_id="new"),
            item("ImageView", "shot"),
            row("task_complete", turn_id="old"),
            row("task_complete", thread_id=PEER),
        )
        self.assertEqual(self.kinds(), ["start", "check"])
        self.assertEqual(self.source.poll(), [])
        self.append(row("task_complete", turn_id="new"), row("task_started", turn_id="next"))
        self.assertEqual(self.kinds(), ["complete", "start"])

    def test_startup_recovers_lifecycle_outside_feed_tail_and_activity_limit(self):
        self.append(
            row("task_started", turn_id="active"),
            row("function_call_output", "response_item", output="x" * public_feed.MAX_READ),
            *(item("ImageView", str(i)) for i in range(130)),
        )
        self.assertEqual(public_feed.read_feed(SESSION, home=self.home)["state"], "unknown")
        self.assertEqual(self.kinds(), ["start"] + ["check"] * 100)
        self.assertEqual(self.source.poll(), [])

    def test_lifecycle_marker_before_a_large_ongoing_turn(self):
        from unittest.mock import patch

        self.append(
            row("task_started", turn_id="active"),
            row("function_call_output", "response_item", output="x" * 8192),
            item("ImageView", "latest"),
        )
        with patch.object(source, "_STARTUP", 2048):
            self.assertEqual(self.kinds(), ["start", "check"])
            self.assertEqual(self.kinds(), [])
            self.append(row("task_complete", turn_id="active"))
            self.assertEqual(self.kinds(), ["complete"])

    def test_history_copied_into_helper_does_not_become_its_own_work(self):
        self.append(
            dict(type="session_meta", payload=dict(id=SESSION, session_id=PEER)),
            dict(type="session_meta", payload=dict(id=PEER, session_id=PEER)),
            row("task_started", turn_id="parent", root_turn_id="parent"),
            row(
                "message",
                "response_item",
                role="assistant",
                phase="commentary",
                content=[dict(type="output_text", text="Inherited")],
            ),
            row("turn_aborted", turn_id="parent"),
        )
        self.assertEqual(self.source.poll(), [])
        self.append(
            row("task_started", turn_id="child", root_turn_id="parent"),
            row("task_complete", turn_id="parent"),
            item("ImageView", "img"),
        )
        self.assertEqual(self.kinds(), ["start", "check"])

    def test_direction_requires_verified_operation_matching_item_id_and_other_peer(self):
        self.append(
            interaction("spawn", "started"),
            call("first", "send_message"),
            call("second", "followup_task"),
            interaction("unrelated"),
            call("third", "list_agents"),
            interaction("third"),
        )
        (first,) = self.source.poll()
        self.assertEqual(first["kind"], "delegate")
        self.append(
            interaction("second"),
            interaction("first"),
            interaction("first"),
            call("bad", "send_message"),
            interaction("bad", target=SESSION),
            interaction("done", "completed"),
            interaction("failure", "errored"),
        )
        batch = self.source.poll()
        self.assertEqual(
            [x["kind"] for x in batch], ["delegate", "message", "helper_done", "warning"]
        )
        self.assertEqual(
            [x.get("toolName") for x in [first, *batch]],
            ["Delegate", "Delegate", "Message", "Helper finished", None],
        )
        self.assertEqual({x["peer"] for x in batch}, {first["peer"]})
        self.assertRegex(first["peer"], r"^Agent [0-9A-F]{6}$")
        for text in (PEER, SESSION, "DO-NOT-SHOW", "first", "second"):
            self.assertNotIn(text, json.dumps(batch))

    def test_item_categories_follow_public_feed_without_tool_bodies(self):
        self.append(
            item("CommandExecution", "r", parsed_cmd=[dict(type="read", name="hidden")]),
            item("CommandExecution", "s", parsed_cmd=[dict(type="search", query="hidden")]),
            item("CommandExecution", "c", command="hidden", aggregated_output="hidden"),
            item("FileChange", "f", changes={"hidden": dict(unified_diff="hidden")}),
            item("McpToolCall", "m", result="hidden", status="completed"),
            item("McpToolCall", "no", status="in_progress"),
            item("CommandExecution", "bad", status="failed"),
            row("task_complete", error={"message": "hidden"}),
        )
        with patch.object(
            public_feed, "names", side_effect=lambda values: self.assertFalse(any(values))
        ):
            result = self.source.poll()
        self.assertEqual(
            [e["kind"] for e in result],
            ["read", "search", "command", "edit", "tool", "warning", "attention"],
        )
        self.assertEqual(
            [e.get("toolName") for e in result],
            ["Read", "Search", "Shell", "Edit", "Tool call", "Shell", None],
        )
        self.assertNotIn("hidden", json.dumps(result))
        for event in result:
            fields = {"kind", "id", "time"}
            if event["kind"] != "attention":
                fields.add("toolName")
            if event["kind"] == "warning":
                fields.add("outcome")
                self.assertEqual(event["outcome"], "failed")
            self.assertEqual(set(event), fields)
            self.assertRegex(event["id"], r"^[0-9a-f]{24}$")
            self.assertEqual(event["time"], 1767225600)

    def test_receipt_uses_real_duration_and_exit_evidence_only(self):
        self.append(
            item(
                "CommandExecution",
                "ok",
                status="completed",
                exit_code=0,
                duration=dict(secs=0, nanos=474848428),
                aggregated_output="hidden",
            ),
            item(
                "CommandExecution",
                "bad",
                status="completed",
                exit_code=1,
                duration=dict(secs=-5, nanos=4),
            ),
            item(
                "CommandExecution",
                "missing",
                status="completed",
                exit_code=False,
                duration=dict(secs=0, nanos="hidden"),
            ),
        )
        ok, bad, missing = self.source.poll()
        self.assertAlmostEqual(ok["durationMs"], 474.848428)
        self.assertEqual((ok["exitCode"], ok["outcome"]), (0, "success"))
        self.assertEqual(bad["outcome"], "failed")
        self.assertNotIn("durationMs", bad)
        self.assertFalse({"exitCode", "durationMs", "outcome"}.intersection(missing))
        self.assertNotIn("hidden", json.dumps([ok, bad, missing]))

    def test_tool_labels_use_structured_types_or_only_a_direct_executable(self):
        cases = [
            (dict(parsed_cmd=[dict(type="list_files")], command=["/bin/bash"]), "List files"),
            (dict(parsed_cmd=[dict(type="read")], argv=["/bin/git"]), "Read"),
            (
                dict(
                    parsed_cmd=[dict(type="unknown", cmd="pytest hidden")],
                    command=["/bin/bash", "-lc", "git status"],
                ),
                "Shell",
            ),
            (dict(command="git status"), "Shell"),
            (dict(command=["/usr/bin/env", "python3", "hidden"]), "Shell"),
            (dict(argv=["/project/hidden/bin/git", "hidden"]), "Git"),
            (dict(argv=["/usr/local/bin/pytest", "hidden"]), "Test"),
            (dict(command=["/usr/bin/python3", "-m", "pytest"]), "Python"),
            (dict(argv=["/hidden/other-git", "git"]), "Shell"),
            (dict(argv=["/hidden/OTHER"], output="python"), "Shell"),
        ]
        self.append(
            *(item("CommandExecution", str(i), **fields) for i, (fields, _) in enumerate(cases))
        )
        events = self.source.poll()
        self.assertEqual([e["toolName"] for e in events], [label for _, label in cases])
        self.assertNotIn("hidden", json.dumps(events))

    def test_wrapped_batch_only_exports_one_fixed_label_when_both_fields_agree(self):
        cases = [
            ("cat hidden\nrg -n 'abc|def' hidden", "Search"),
            ("grep -n hidden file\npython3 -B -m unittest discover -s hidden", "Test"),
            ("sed -n '4,18p' hidden", "Read"),
            ("cat hidden; rg -n hello hidden; wc -l hidden", "Search"),
            ("sed -n '1,20p;34,55p' hidden", "Read"),
            ("cat hidden; grep test hidden; python3 -B -m unittest discover", "Test"),
            ("sed -i 's/a/b/g' hidden", "Shell"),
            ("cat hidden && echo hello", "Shell"),
            ("echo 'pytest hidden'", "Shell"),
            ("cat $(something hidden)", "Shell"),
            ("unknown hidden\ngit status", "Shell"),
            ("rg 'unclosed hidden", "Shell"),
        ]
        self.append(
            *(
                item(
                    "CommandExecution",
                    str(i),
                    command=["/bin/bash", "-lc", cmd],
                    parsed_cmd=[dict(type="unknown", cmd=cmd)],
                )
                for i, (cmd, _) in enumerate(cases)
            )
        )
        events = self.source.poll()
        self.assertEqual([e["toolName"] for e in events], [label for _, label in cases])
        self.assertNotIn("hidden", json.dumps(events))

    def test_mcp_operation_labels_are_exact_and_never_copy_tool_data(self):
        cases = [
            ("mcp__filesystem__read_file", "Read"),
            ("mcp__codex_apps__hidden__search_files", "Search"),
            ("functions.apply_patch", "Edit"),
            ({"name": "view_image", "arguments": "hidden"}, "View image"),
            ("list_directory", "List files"),
            ("mcp____read_file", "Tool call"),
            ("functions.hidden.apply_patch", "Tool call"),
            ("hidden__search", "Tool call"),
            ("mcp__mail__send_message", "Tool call"),
            ("hidden", "Tool call"),
            ("read_file hidden", "Tool call"),
        ]
        self.append(
            *(
                item(
                    "McpToolCall",
                    str(i),
                    tool=tool,
                    status="completed",
                    arguments="hidden",
                    result="hidden",
                    server="hidden",
                )
                for i, (tool, _) in enumerate(cases)
            )
        )
        events = self.source.poll()
        self.assertEqual([e["toolName"] for e in events], [label for _, label in cases])
        self.assertTrue(all(e["toolName"] in source.TOOL_NAMES for e in events))
        self.assertNotIn("hidden", json.dumps(events))

    def test_commentary_only_deduplicated_and_filtered(self):
        text = "Checking the result."
        self.append(
            commentary("same", text),
            row(
                "message",
                "response_item",
                id="same",
                role="assistant",
                phase="commentary",
                content=[dict(type="output_text", text=text)],
            ),
            row(
                "message",
                "response_item",
                role="user",
                phase="commentary",
                content=[dict(type="output_text", text="unknown")],
            ),
            item("AgentMessage", "private", phase="analysis", content=[]),
            item(
                "AgentMessage",
                "final",
                phase="final_answer",
                content=[dict(type="Text", text="unknown")],
            ),
            item("Reasoning", "private", summary_text=["unknown"]),
            row("agent_reasoning", text="unknown"),
            row("user_message", message="unknown"),
            row("function_call_output", "response_item", output="unknown"),
        )
        (clean,) = self.source.poll()
        self.assertEqual(clean["public"], text)
        self.assertNotIn("toolName", clean)
        self.append(
            *(
                commentary(str(i), value)
                for i, value in enumerate(
                    [
                        "token=hidden",
                        "/private/work",
                        "read src/name",
                        "Passphrase is hidden",
                        "someone@example.test",
                        "https://example.test",
                        "Bearer hidden",
                        PEER,
                    ]
                )
            )
        )
        filtered = self.source.poll()
        self.assertEqual(len(filtered), 8)
        self.assertTrue(all("public" not in event for event in filtered))

    def test_partial_record_oversize_and_incremental_limit(self):
        self.assertEqual(self.source.poll(), [])
        partial = encode(row("task_started", turn_id="first"))
        self.path.write_bytes(partial[:-1])
        self.assertEqual(self.source.poll(), [])
        with self.path.open("ab") as stream:
            stream.write(b"\nnot json\n")
        self.assertEqual(self.kinds(), ["start"])
        with patch.object(source, "_READ", 512):
            self.append(
                row("function_call_output", "response_item", output="x" * 1300),
                item("ImageView", "after"),
            )
            self.assertEqual(sum((self.kinds() for _ in range(6)), []), ["check"])
        self.append(*(item("ImageView", str(i)) for i in range(120)))
        self.assertEqual(self.kinds(), ["check"] * 100)
        self.assertEqual(self.kinds(), ["check"] * 20)

    def test_replacement_and_same_inode_rewrite_clear_pending_calls(self):
        self.append(row("task_started", turn_id="old"), call("x", "send_message"))
        self.assertEqual(self.kinds(), ["start"])
        self.path.write_bytes(encode(row("task_started", turn_id="new")) + encode(interaction("x")))
        self.assertEqual(self.kinds(), ["start"])
        self.path.rename(self.home / "prior")
        self.path.touch()
        self.assertEqual(self.kinds(), ["unknown"])
        self.assertEqual(self.kinds(), [])

    def test_missing_evidence_is_not_completion_or_a_source_path(self):
        with self.assertRaises(ValueError):
            source.CodexSource("not-a-uuid")
        self.path.unlink()
        with self.assertRaisesRegex(RuntimeError, "^The selected Codex source is unavailable$"):
            self.source.poll()
        self.append(dict(type="session_meta", payload=dict(id=PEER)))
        with self.assertRaises(RuntimeError):
            self.source.poll()


if __name__ == "__main__":
    unittest.main()
