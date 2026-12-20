"""Read one explicitly selected Codex rollout. No shell, IPC or stored state.

Use public_feed's read-only resolver and public event policy. Its read_feed()
cursor deliberately omits collaboration metadata, and its initial 2 MiB tail
can start after task_started. Keep a private cursor here to handle both.
"""

from collections import OrderedDict, deque
from datetime import datetime
from hashlib import sha256
import json
import os
import re
import shlex
import sqlite3
import stat
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import public_feed as feed

if __package__:
    from .model import from_public_feed
else:
    from model import from_public_feed

if __package__:
    from . import call_context
else:
    import call_context


_READ = feed.MAX_READ
_STARTUP = 8 * _READ
_BATCH = 100
# Do not attempt to redact arbitrary technical prose word by word. If a
# public update looks sensitive, keep the activity signal and omit all text.
_SENSITIVE = re.compile(
    r"[/\\@<>\[\]{}$=`]|\w\.\w|\d{4}|[\w-]{24,}|"
    r"(?i:\b(?:password|passphrase|credential|secret|key|bearer|token|"
    r"authorization|cookie|api[_ -]?key|private|session[_ -]?id)\b)"
)
_ITEM = re.compile(
    rb'"type"\s*:\s*"(?:AgentMessage|CommandExecution|FileChange|'
    rb'ImageView|SubAgentActivity|McpToolCall|WebSearch)"'
)
_CALLS = {"send_message": "message", "followup_task": "delegate"}


# Every displayed operation is a constant. Never copy a path, provider name,
# helper path, tool input, or user-controlled command fragment into a label.
_PARSED = {"read": "Read", "list_files": "List files", "search": "Search"}
_EXECUTABLES = {
    "git": "Git",
    "pytest": "Test",
    "py.test": "Test",
    "ctest": "Test",
    "python": "Python",
    "python3": "Python",
    "python3.11": "Python",
    "python3.12": "Python",
    "python3.13": "Python",
    "python3.14": "Python",
    "ls": "List files",
    "cat": "Read",
    "head": "Read",
    "tail": "Read",
    "rg": "Search",
    "grep": "Search",
    "find": "Search",
}
_OPERATIONS = {
    **_PARSED,
    "read_file": "Read",
    "read_text_file": "Read",
    "read_multiple_files": "Read",
    "search_files": "Search",
    "grep_files": "Search",
    "list_directory": "List files",
    "list_dir": "List files",
    "edit_file": "Edit",
    "write_file": "Edit",
    "apply_patch": "Edit",
    "view_image": "View image",
    "shell": "Shell",
    "shell_command": "Shell",
    "exec_command": "Shell",
    "web_search": "Web search",
    "web_fetch": "Web fetch",
}
_HELPERS = {"message": "Message", "delegate": "Delegate", "helper_done": "Helper finished"}
TOOL_NAMES = frozenset(
    (*_OPERATIONS.values(), *_EXECUTABLES.values(), *_HELPERS.values(), "Tool call")
)


def _shell_label(argv, parsed):
    """Recognize a narrow set of simple CLI calls. Return fixed labels only.

    Some Codex releases put a whole read/search/test batch in a single
    'unknown' record. Require matching execution metadata, reject shell
    control flow, and pick one representative operation for the whole call.
    Nothing is executed, expanded, stored or returned from the input text.
    """
    if (
        len(argv) != 3
        or argv[0] not in ("/bin/bash", "/usr/bin/bash", "/bin/sh", "/usr/bin/sh", "bash", "sh")
        or argv[1] not in ("-lc", "-c")
        or not isinstance(argv[2], str)
        or len(argv[2]) > 4096
        or not isinstance(parsed, list)
        or len(parsed) != 1
        or not isinstance(parsed[0], dict)
        or parsed[0].get("type") != "unknown"
        or parsed[0].get("cmd") != argv[2]
    ):
        return "Shell"
    labels = set()
    for line in argv[2].split("\n"):
        if not line.strip():
            continue
        if any(c in line for c in ("$", "`", "\r", "\x00")) or line.endswith("\\"):
            return "Shell"
        try:
            tokens = shlex.shlex(line, posix=True, punctuation_chars=True)
            tokens.whitespace_split = True
            words = []
            for token in [*tokens, ";"]:
                if token == ";":
                    if not words:
                        continue
                    label = _simple_label(words)
                    if not label:
                        return "Shell"
                    labels.add(label)
                    words = []
                elif re.fullmatch(r"[();<>|&]+", token):
                    return "Shell"
                else:
                    words.append(token)
        except ValueError:
            return "Shell"
    return next(
        (name for name in ("Test", "Search", "Read", "List files", "Git") if name in labels),
        "Shell",
    )


def _simple_label(words):
    exe = words[0]
    if "/" in exe and os.path.dirname(exe) not in ("/bin", "/usr/bin", "/usr/local/bin"):
        return None
    name = os.path.basename(exe)
    if name == "wc":
        return "Read"
    if (
        name == "sed"
        and len(words) >= 4
        and words[1] == "-n"
        and re.fullmatch(r"(?:\d+(?:,\d+)?p;\s*)*\d+(?:,\d+)?p", words[2])
    ):
        return "Read"
    if _EXECUTABLES.get(name) == "Python":
        args = words[2:] if words[1:2] == ["-B"] else words[1:]
        return "Test" if args[:2] in (["-m", "unittest"], ["-m", "pytest"]) else None
    return _EXECUTABLES.get(name)


def _command_name(item):
    parsed = item.get("parsed_cmd")
    if isinstance(parsed, list) and parsed:
        types = {part.get("type") for part in parsed if isinstance(part, dict)}
        if types and types <= _PARSED.keys():
            # A compound read/search reports only an operation actually present.
            return next(_PARSED[key] for key in ("read", "search", "list_files") if key in types)
    argv = item.get("argv", item.get("command"))
    if isinstance(argv, list) and argv and isinstance(argv[0], str):
        direct = _EXECUTABLES.get(os.path.basename(argv[0]))
        return direct or _shell_label(argv, parsed)
    return "Shell"


def _read_request(item):
    """A single, corroborated CLI read. Never forward the shell text."""
    argv = item.get("argv", item.get("command"))
    parsed = item.get("parsed_cmd")
    if not (isinstance(argv, list) and len(argv) == 3 and
            isinstance(parsed, list) and len(parsed) == 1 and
            isinstance(parsed[0], dict) and parsed[0].get("type") == "unknown"
            and _shell_label(argv, parsed) == "Read"):
        return ""
    match = re.fullmatch(
        r"(?:cat|sed -n '([1-9][0-9]{0,6}),([1-9][0-9]{0,6})p') ([a-zA-Z0-9_./-]+)",
        argv[2],
    )
    if not match:
        return ""
    start, end, path = match.groups()
    leaf = call_context.filename(path)
    if leaf and start and int(start) <= int(end):
        return f"{leaf} L{start}-{end}"
    return leaf


def _operation(item):
    name = item.get("tool")
    if isinstance(name, dict):
        name = name.get("name")
    if not isinstance(name, str) or len(name) > 160:
        return ""
    if name.startswith("functions."):
        return name.removeprefix("functions.")
    if name.startswith("mcp__"):
        parts = name.split("__")
        if len(parts) in (3, 4) and all(
            re.fullmatch(r"[A-Za-z0-9_-]+", p) for p in parts[1:-1]
        ):
            return parts[-1]
    return name


def _tool_name(item, event_kind):
    kind = item.get("type")
    if kind == "CommandExecution":
        return _command_name(item)
    if kind == "FileChange":
        return "Edit"
    if kind == "ImageView":
        return "View image"
    if kind == "SubAgentActivity":
        return _HELPERS.get(event_kind)
    if kind == "McpToolCall":
        return _OPERATIONS.get(_operation(item), "Tool call")
    return None


def _opaque(*parts):
    return sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()[:24]


def _receipt(item):
    """Keep only bounded numeric telemetry. Success requires explicit evidence."""
    facts = {}
    if item.get("type") not in ("CommandExecution", "McpToolCall", "FileChange"):
        return facts
    duration = item.get("duration")
    if isinstance(duration, dict):
        secs, nanos = duration.get("secs"), duration.get("nanos")
        if (
            type(secs) is int
            and type(nanos) is int
            and 0 <= secs < 86400 * 365
            and 0 <= nanos < 1_000_000_000
        ):
            facts["durationMs"] = secs * 1000 + nanos / 1_000_000
    code = item.get("exit_code") if item.get("type") == "CommandExecution" else None
    if type(code) is int and -255 <= code <= 255:
        facts["exitCode"] = code
    if item.get("status") == "failed" or facts.get("exitCode", 0) != 0:
        facts["outcome"] = "failed"
    elif facts.get("exitCode") == 0 and item.get("status") == "completed":
        facts["outcome"] = "success"
    return facts


def _remember(cache, key, value, limit):
    cache[key] = value
    if len(cache) > limit:
        cache.popitem(last=False)


_LIFECYCLE = ("task_started", "task_complete", "turn_aborted", "task_cancelled", "error", "stream_error")
_LIFECYCLE_TAGS = tuple(f'"{name}"'.encode() for name in _LIFECYCLE)


def _voice_marker(head):
    return b'"realtime_item"' in head and (
        b'"realtime_session_started"' in head or b'"realtime_session_closed"' in head
    )


def _eligible(line):
    # Gate on the structured envelope before decoding. In particular, never
    # inspect tool outputs or user messages to infer what someone is doing.
    head = line[:1024]
    if _voice_marker(head):
        return True
    if b'"event_msg"' in head:
        if b'"item_completed"' in head:
            return bool(_ITEM.search(head))
        return any(tag in head for tag in _LIFECYCLE_TAGS)
    if b'"response_item"' in head:
        if b'"web_search_call"' in head:
            return True
        return (b'"message"' in head and re.search(rb'"role"\s*:\s*"assistant"', head)) or (
            b'"function_call"' in head and re.search(rb'"namespace"\s*:\s*"collaboration"', head)
        )
    return False


class CodexSource:
    """poll() returns the newest turn once, then only new public events.

    A quiet log returns an empty list. Read failures signal unavailable
    observation to the companion without changing the last known task state.
    """

    def __init__(self, session_id, home=None):
        if not isinstance(session_id, str) or not feed.UUID.fullmatch(session_id):
            raise ValueError("Select a valid Codex session")
        self.session = session_id
        self.home = home if home is not None else (os.environ.get("CODEX_HOME") or None)
        self._identity = self._anchor = None
        self._offset = self._generation = 0
        self._seen = OrderedDict()

    def _reset(self, stream, size):
        self._calls = OrderedDict()
        self._turn = None
        self._voice = False
        self._possible_flush = None
        self._inherited = False
        stream.seek(0)
        first = stream.readline(256 * 1024)
        if b'"session_meta"' in first[:128] and first.endswith(b"\n"):
            meta = json.loads(first).get("payload", {})
            if meta.get("id") != self.session:
                raise ValueError("Mismatched rollout")
            # A fork copies its parent's conversation, including unscoped
            # task_started, turn_aborted, and assistant response_item records.
            self._inherited = meta.get("session_id") not in (None, self.session)
        self._offset = max(0, size - _STARTUP)
        stream.seek(max(0, self._offset - 1))
        self._discard = self._offset > 0 and stream.read(1) != b"\n"

    def _events(self, row):
        """Coalesce Codex voice bookkeeping before it can reset the timeline.

        Real voice requests have turn attribution, even when a transcript
        handoff arrives in the same turn. Never read the transcript itself.
        """
        p = row["payload"]
        if p.get("thread_id") not in (None, self.session):
            return
        typ, turn = p.get("type"), p.get("turn_id")
        if row["type"] == "realtime_item":
            if not self._inherited and typ in ("realtime_session_started", "realtime_session_closed"):
                self._voice = typ == "realtime_session_started"
            return
        if self._possible_flush:
            pending, ident = self._possible_flush
            self._possible_flush = None
            if (row["type"] == "event_msg" and typ == "task_complete" and turn == ident
                    and type(p.get("duration_ms")) is int and p["duration_ms"] == 0
                    and not p.get("error") and not p.get("last_agent_message")):
                return
            yield pending, ident
        event = self._decode(row)
        if event:
            if (self._voice and event["kind"] == "start" and isinstance(turn, str)
                    and turn and not p.get("turn_attribution")):
                self._possible_flush = event, turn
            else:
                yield event, turn

    def _decode(self, row):
        p = row["payload"]
        if p.get("thread_id") not in (None, self.session):
            return None
        stamp = datetime.fromisoformat(row["timestamp"])
        if stamp.tzinfo is None or stamp.timestamp() <= 0:
            return None
        typ = p.get("type")
        turn = p.get("turn_id")
        if self._inherited:
            # A child has its own turn ID and retains its parent's root ID.
            if p.get("thread_id") != self.session and not (
                typ == "task_started"
                and turn
                and p.get("root_turn_id")
                and turn != p["root_turn_id"]
            ):
                return None
            self._inherited = False
        if row["type"] == "response_item":
            if typ == "web_search_call":
                if p.get("status") != "completed" or (turn and self._turn and turn != self._turn):
                    return None
                return self._web(p, stamp)
            if typ == "function_call":
                call = p.get("call_id")
                if (
                    p.get("namespace") == "collaboration"
                    and p.get("status") == "completed"
                    and p.get("name") in _CALLS
                    and isinstance(call, str)
                    and 0 < len(call) <= 160
                ):
                    _remember(self._calls, call, _CALLS[p["name"]], 64)
                return None
            if typ != "message" or p.get("role") != "assistant" or p.get("phase") != "commentary":
                return None
        elif row["type"] != "event_msg":
            return None
        if typ != "task_started" and turn and self._turn and turn != self._turn:
            return None

        item = p.get("item", {}) if typ == "item_completed" else {}
        kind = item.get("type")
        if kind == "AgentMessage" and (
            item.get("phase") != "commentary" or item.get("status") not in (None, "completed")
        ):
            return None
        ident = item.get("id")
        peer = None
        if kind == "SubAgentActivity":
            target = item.get("agent_thread_id")
            if isinstance(target, str) and feed.UUID.fullmatch(target) and target != self.session:
                peer = "Agent " + _opaque(target)[:6].upper()
        if kind == "SubAgentActivity" and item.get("kind") == "interacted":
            # 'interacted' alone does not identify a send. Join the confirmed
            # interaction to its operation by ID, never by time or text.
            action = self._calls.pop(ident, None)
            if not action or not peer:
                return None
            summary = dict(id="item:" + ident, category=action)
        elif kind == "WebSearch":
            if item.get("status") not in (None, "completed"):
                return None
            return self._web(item, stamp)
        elif kind == "McpToolCall":
            if item.get("status") != "completed" or not isinstance(ident, str) or not ident:
                return None
            summary = dict(id="item:" + ident, category="tool")
        else:
            if kind in ("CommandExecution", "FileChange"):
                # public_feed also supports file names. Keep the companion
                # projection structural, even before summary generation.
                meta = dict(type=kind, id=ident, status=item.get("status"))
                parsed = item.get("parsed_cmd")
                if kind == "CommandExecution" and isinstance(parsed, list):
                    meta["parsed_cmd"] = [
                        dict(type=part.get("type")) for part in parsed if isinstance(part, dict)
                    ]
                row = dict(
                    type="event_msg",
                    timestamp=row["timestamp"],
                    payload=dict(type="item_completed", item=meta),
                )
            summary, _ = feed.summarize(row, self.session)
            if not summary:
                return None
        key = _opaque(self.session, self._generation, summary["id"])
        event = from_public_feed(summary, event_id=key, time=stamp.timestamp())
        if summary["category"] in ("delegate", "message"):
            event["kind"] = summary["category"]
        label = _tool_name(item, event["kind"])
        if label:
            event["toolName"] = label
            detail = call_context.codex(item, label, _operation(item))
            if not detail and kind == "CommandExecution" and label == "Read":
                detail = _read_request(item)
            if detail:
                event["callDetail"] = detail
        event.update(_receipt(item))
        if peer:
            event["peer"] = peer
        if summary.get("phase") == "commentary":
            text = summary["text"]
            if not _SENSITIVE.search(text):
                event["public"] = feed.public_text(text, 220)
        return event

    def _web(self, item, stamp):
        action = item.get("action")
        if not isinstance(action, dict):
            return None
        operation = action.get("type")
        if operation not in ("search", "open_page", "find_in_page"):
            return None
        fetch = operation != "search"
        ident = item.get("id") or (stamp.isoformat(), operation)
        key = _opaque(self.session, self._generation, "web", ident)
        page = call_context.page(action.get("url")) if fetch else ""
        return dict(id=key, time=stamp.timestamp(), kind="read" if fetch else "search",
                    toolName="Web fetch" if fetch else "Web search",
                    callDetail=operation + (" · " + page if page else ""))

    def _lifecycle_before_tail(self, stream):
        """Recover explicit turn evidence when one turn exceeds the startup tail.

        Limit the extra startup read to a bounded prefix of the selected file.
        Ignore artwork, tool results and message bodies. A missing marker stays
        unknown. Never use the presence of tool traffic to infer a lifecycle.
        """
        start = status = None
        pos = max(0, self._offset - 128 * 1024 * 1024)
        stream.seek(max(0, pos - 1))
        discard = bool(pos and stream.read(1) != b"\n")
        while stream.tell() < self._offset:
            line = stream.readline(_READ)
            if not line:
                break
            drop = discard
            discard = not line.endswith(b"\n")
            if drop or discard:
                continue
            header = line[:512]
            if not _voice_marker(header) and (
                b'"event_msg"' not in header or not any(t in header for t in _LIFECYCLE_TAGS)
            ):
                continue
            try:
                row = json.loads(line)
                if row.get("type") != "realtime_item" and (
                    row.get("type") != "event_msg" or row["payload"].get("type") not in _LIFECYCLE
                ):
                    continue
                for event, turn in self._events(row):
                    if event["kind"] == "start":
                        start, status = event, None
                        self._turn = turn
                    elif event["kind"] in ("complete", "attention"):
                        status = event
            except (AttributeError, KeyError, ValueError, TypeError, OverflowError, RecursionError):
                continue
        return start, status

    def _read(self, stream):
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Invalid rollout")
        identity = info.st_dev, info.st_ino
        startup = (
            identity != self._identity
            or self._offset > info.st_size
            or feed._anchor(stream, self._offset) != self._anchor
        )
        if startup:
            self._reset(stream, info.st_size)
            if self._identity is not None:
                self._generation += 1
                self._seen.clear()
        start, status = (
            self._lifecycle_before_tail(stream) if startup and self._offset else (None, None)
        )
        stream.seek(self._offset)
        end = min(info.st_size, self._offset + (_STARTUP if startup else _READ))
        events = deque(maxlen=_BATCH)
        # An older provider may omit attribution even for genuine work.
        # Allow one additional poll for a split start/completion pair.
        deferred = self._possible_flush
        while stream.tell() < end and (startup or len(events) + bool(self._possible_flush) < _BATCH):
            line = stream.readline(min(_READ, end - stream.tell()))
            if not line:
                raise OSError("Rollout changed during observation")
            if self._discard:
                self._discard = not line.endswith(b"\n")
                continue
            if not line.endswith(b"\n"):
                if len(line) == _READ:
                    self._discard = True
                    continue
                stream.seek(-len(line), os.SEEK_CUR)
                break
            if not _eligible(line):
                continue
            try:
                for event, turn in self._events(json.loads(line)):
                    if event["id"] in self._seen:
                        continue
                    _remember(self._seen, event["id"], True, 512)
                    if event["kind"] == "start":
                        self._turn = turn
                        self._calls.clear()
                        if startup:
                            events.clear()
                            start, status = event, None
                    elif event["kind"] in ("attention", "complete"):
                        status = event
                    events.append(event)
            except (AttributeError, KeyError, ValueError, TypeError, OverflowError, RecursionError):
                continue
        if deferred and deferred is self._possible_flush and stream.tell() == info.st_size:
            event, self._turn = deferred
            self._possible_flush = None
            self._calls.clear()
            _remember(self._seen, event["id"], True, 512)
            events.append(event)
        self._offset = stream.tell()
        self._anchor = feed._anchor(stream, self._offset)
        self._identity = identity
        # A burst of tools must not push lifecycle evidence out of the seed.
        seed = [e for e in (start, status) if e and e not in events]
        if startup and not start and (self._generation or info.st_size > _STARTUP):
            seed.insert(
                0,
                dict(
                    id=_opaque(self.session, self._generation, "gap"),
                    kind="unknown",
                    time=info.st_mtime,
                ),
            )
        return seed + list(events)

    def poll(self):
        try:
            path = feed.resolve_rollout(self.session, self.home)
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
            with os.fdopen(fd, "rb") as stream:
                return self._read(stream)
        except (OSError, ValueError, AttributeError, TypeError, RecursionError, sqlite3.Error):
            raise RuntimeError("The selected Codex source is unavailable") from None
