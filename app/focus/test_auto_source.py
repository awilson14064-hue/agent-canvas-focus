"""Synthetic Linux process, writer and index fixtures. No live CLI or display."""

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

if __package__:
    from . import auto_source as auto
else:
    import auto_source as auto


MAIN = "11111111-1111-1111-1111-111111111111"
OTHER = "22222222-2222-2222-2222-222222222222"
HELPER = "33333333-3333-3333-3333-333333333333"
STAMP = "2026-01-01T00:00:00Z"


@unittest.skipIf(os.name == "nt", "Linux /proc, UID and symlink fixtures")
class AutoTests(unittest.TestCase):
    def test_local_codex_owns_its_writer_when_supported(self):
        run = self.enterContext(patch.object(auto.subprocess, "run"))
        run.return_value.stdout = b"Options:\n    --no-daemon\n   Run without the shared server"
        opts = ["/bin/codex", "resume", MAIN]
        saved = {"PYTHONPATH": "/bundle", "AGENT_CANVAS_SAVED_PYTHONPATH": "1/host"}
        with patch.dict(os.environ, saved):
            local = auto.local_program(opts)
            self.assertEqual(os.environ["PYTHONPATH"], "/bundle")
        self.assertEqual(run.call_args.kwargs["env"]["PYTHONPATH"], "/host")
        self.assertNotIn("AGENT_CANVAS_SAVED_PYTHONPATH", run.call_args.kwargs["env"])
        self.assertEqual(local, [opts[0], "--no-daemon", "resume", MAIN])
        self.assertEqual(auto._explicit(local), MAIN)
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], ["/bin/codex", "--help"])
        for leave in (local, ["claude"], ["codex", "--remote=unix://"], ["codex", "--cloud"]):
            self.assertEqual(auto.local_program(leave), leave)
        run.assert_called_once()
        run.return_value.stdout = b"Other flag"
        self.assertEqual(auto.local_program(opts), opts)
        run.side_effect = OSError()
        self.assertEqual(auto.local_program(opts), opts)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.enterContext(patch.object(auto,"_MAC",False))
        self.proc = self.root / "proc"
        self.home = self.root / "provider"
        self.home.mkdir()
        self.enterContext(patch.object(auto, "_PROC", self.proc))
        self.enterContext(patch.object(auto, "process_started", return_value=time.time() - 30))
        self.enterContext(
            patch.dict(
                os.environ,
                CODEX_THREAD_ID=OTHER,
                CODEX_HOME=str(self.home),
                CLAUDE_CONFIG_DIR=str(self.home),
            )
        )
        self.main = Mock(pid=500)
        self.main.poll.return_value = None
        self.fake_process(500, os.getpid(), "kitty")
        self.db = self.home / "state_test.sqlite"
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("create table threads(id text, rollout_path text, agent_path text)")
            db.execute("create table thread_spawn_edges(child_thread_id text)")
            db.commit()

    def fake_process(self, pid, parent, exe, server=False):
        path = self.proc / str(pid)
        (path / "task" / str(pid)).mkdir(parents=True)
        (path / "fd").mkdir()
        (path / "fdinfo").mkdir()
        (path / "exe").symlink_to(self.root / "bin" / exe)
        (path / "cwd").symlink_to("/project")
        (path / "stat").write_text(f"{pid} ({exe}) S {parent} " + "0 " * 17 + "123")
        (path / "cmdline").write_bytes(exe.encode() + (b"\0app-server\0" if server else b"\0"))
        (path / "task" / str(pid) / "children").write_text("")
        if parent == os.getpid():
            return
        parent_path = self.proc / str(parent)
        if parent_path.is_dir():
            with (parent_path / "task" / str(parent) / "children").open("a") as children:
                children.write(str(pid) + " ")

    def writer(self, pid, path, number=4, flags="0100002"):
        folder = self.proc / str(pid)
        (folder / "fd" / str(number)).symlink_to(path)
        (folder / "fdinfo" / str(number)).write_text("flags:\t" + flags + "\n")

    def rollout(self, ident, helper=False):
        path = self.home / "sessions" / ("rollout-date-" + ident + ".jsonl")
        path.parent.mkdir(exist_ok=True)
        path.write_text(
            json.dumps(
                dict(
                    type="event_msg",
                    timestamp=STAMP,
                    payload=dict(type="task_started", turn_id="task"),
                )
            )
            + "\n"
        )
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("insert into threads values (?,?,?)", (ident, str(path), None))
            if helper:
                db.execute("insert into thread_spawn_edges values (?)", (ident,))
            db.commit()
        return path

    def claude(self, ident):
        path = self.home / "projects" / "-project" / (ident + ".jsonl")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                dict(
                    type="assistant",
                    timestamp=STAMP,
                    uuid="item",
                    sessionId=ident,
                    message=dict(role="assistant", stop_reason="end_turn", content=[]),
                )
            )
            + "\n"
        )
        return path

    def linked(self, program):
        source = auto.AutoSource(program)
        source.attach(self.main)
        return source

    def test_owned_server_links_only_unique_root_without_exposing_identifiers(self):
        self.fake_process(501, 500, "codex")
        self.fake_process(502, 501, "codex", True)
        self.fake_process(503, 502, "codex", True)
        self.writer(503, self.rollout(MAIN))
        self.writer(503, self.rollout(HELPER, helper=True), number=5)
        self.writer(503, self.rollout(OTHER), number=6, flags="0100000")
        source = auto.AutoSource(["codex"])
        self.assertEqual(source.snapshot()["health"], "unlinked")
        source.attach(self.main)
        result = source.snapshot()
        self.assertEqual(result["health"], "connected")
        self.assertEqual([f["kind"] for f in result["frames"]], ["start"])
        self.assertEqual(source._bound[1], MAIN)
        self.assertEqual(source.snapshot(), result)
        for value in (MAIN, HELPER, OTHER, str(self.root)):
            self.assertNotIn(value, json.dumps(result))

    def test_no_inherited_id_recency_or_unrelated_child_fallback(self):
        self.fake_process(501, 500, "codex")
        self.fake_process(502, 501, "codex")  # another invocation, not app-server
        self.writer(502, self.rollout(OTHER))
        self.rollout(MAIN)
        self.assertEqual(self.linked(["codex"]).snapshot()["health"], "unlinked")
        self.assertEqual(
            self.linked(["codex", "question", "resume", OTHER]).snapshot()["health"], "unlinked"
        )

    def test_multiple_roots_drop_binding_and_old_frames(self):
        self.fake_process(501, 500, "codex")
        self.writer(501, self.rollout(MAIN))
        source = self.linked(["codex"])
        first = source.snapshot()
        self.writer(501, self.rollout(OTHER), number=5)
        second = source.snapshot()
        self.assertEqual(second["health"], "unlinked")
        self.assertFalse(second["frames"])
        self.assertGreater(second["revision"], first["revision"])

    def test_explicit_codex_resume_requires_a_live_direct_child(self):
        self.rollout(MAIN)
        source = self.linked(["/local/bin/codex", "resume", MAIN])
        self.assertEqual(source.snapshot()["health"], "unlinked")
        self.fake_process(501, 500, "codex")
        self.assertEqual(source.snapshot()["health"], "connected")
        self.main.poll.return_value = 0
        self.assertEqual(source.snapshot()["health"], "unlinked")

    def test_parent_pid_reuse_and_multiple_cli_processes(self):
        self.fake_process(501, 500, "codex")
        self.writer(501, self.rollout(MAIN))
        source = self.linked(["codex"])
        self.assertEqual(source.snapshot()["health"], "connected")
        path = self.proc / "500" / "stat"
        original = path.read_text()
        path.write_text(original[:-3] + "999")
        self.assertEqual(source.snapshot()["health"], "unlinked")
        path.write_text(original)
        self.fake_process(502, 500, "codex")
        self.assertEqual(source.snapshot()["health"], "unlinked")

    def test_replacement_cli_cannot_inherit_primary_session(self):
        self.fake_process(501, 500, "codex")
        self.writer(501, self.rollout(MAIN))
        source = self.linked(["codex"])
        self.assertEqual(source.snapshot()["health"], "connected")
        self.fake_process(502, 500, "codex")
        self.writer(502, self.rollout(OTHER))
        (self.proc / "500" / "task" / "500" / "children").write_text("502")
        self.assertEqual(source.snapshot()["health"], "unlinked")
        self.assertEqual(source.snapshot()["frames"], [])

    def test_claude_writer_and_explicit_session(self):
        self.fake_process(501, 500, "claude.exe")
        transcript = self.claude(MAIN)
        self.assertEqual(
            self.linked(["claude", "--session-id", MAIN]).snapshot()["health"], "connected"
        )
        source = self.linked(["claude"])
        self.assertEqual(source.snapshot()["health"], "unlinked")
        self.writer(501, transcript)
        self.assertEqual(source.snapshot()["health"], "connected")
        self.assertEqual(source._bound[1], transcript)

    def test_claude_pid_marker_must_be_current_and_match_pid(self):
        self.fake_process(501, 500, "claude")
        self.claude(MAIN)
        self.claude(OTHER)
        marker = self.home / "sessions" / "501.json"
        marker.parent.mkdir()
        marker.write_text(json.dumps(dict(pid=999, sessionId=OTHER)))
        source = self.linked(["claude"])
        self.assertEqual(source.snapshot()["health"], "unlinked")
        marker.write_text(json.dumps(dict(pid=501, sessionId=MAIN)))
        self.assertEqual(source.snapshot()["health"], "connected")
        os.utime(marker, (1, 1))
        self.assertEqual(source.snapshot()["health"], "unlinked")

    def test_reject_other_programs_and_nonparent_kitty(self):
        for other in (None, [], ["bash", "-lc", "codex"], ["other-codex"]):
            self.assertFalse(auto.supports(other))
        self.fake_process(501, 500, "codex")
        self.writer(501, self.rollout(MAIN))
        with patch.object(auto.os, "getpid", return_value=999):
            source = self.linked(["codex"])
        self.assertEqual(source.snapshot()["health"], "unlinked")


if __name__ == "__main__":
    unittest.main()
