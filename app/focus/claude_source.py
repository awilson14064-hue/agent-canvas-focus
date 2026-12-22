"""Read structural activity from one explicitly selected Claude Code transcript.

Only structural events and bounded tool labels leave this adapter.
It never searches other transcripts or submits commands. A completed
turn is scoped to the main assistant, independent of outstanding helper tasks.
"""

if __package__:
    from . import call_context
else:
    import call_context

from collections import OrderedDict, deque
from datetime import datetime
from hashlib import blake2s
from io import BytesIO
import json
import os
from pathlib import Path
import stat
from uuid import UUID

if __package__:
    from .transcript import open_readonly
else:
    from transcript import open_readonly


MAX_READ = 2 * 1024 * 1024
MAX_EVENTS = 256
MAX_SEEN = 512
MAX_TOOLS = 128
_LIFECYCLE = ("start", "resume", "wait", "attention", "complete", "unknown")
_TOOLS = {
    "Read": "read",
    "WebFetch": "read",
    "Grep": "search",
    "Glob": "search",
    "WebSearch": "search",
    "ToolSearch": "search",
    "Bash": "command",
    "Edit": "edit",
    "Write": "edit",
    "MultiEdit": "edit",
    "NotebookEdit": "edit",
    "AskUserQuestion": "wait",
    "Agent": "delegate",
    "Task": "delegate",
}


def _key(value):
    if isinstance(value, str) and 0 < len(value) <= 256:
        return blake2s(value.encode("utf-8", "replace"), digest_size=16).hexdigest()
    return None


def _anchor(source, position):
    source.seek(max(position - 128, 0))
    return blake2s(source.read(min(position, 128))).digest()


def _remember(cache, key, value, limit):
    cache[key] = value
    if len(cache) > limit:
        cache.popitem(last=False)


class ClaudeSource:
    def __init__(self, path):
        self._path = Path(path).expanduser()
        self._file = self._anchor = None
        self._size = self._offset = self._generation = 0
        self._discard = False
        self._seen = OrderedDict()
        self._tools = OrderedDict()
        # Standard session filenames pin the identity even across rotation.
        try:
            self._session = _key(str(UUID(self._path.stem)))
        except ValueError:
            self._session = None

    def poll(self):
        """Return new observations in file order. Inaccessible input is a
        monitoring failure and carries no claim about the running task.
        """
        try:
            fd = open_readonly(self._path)
            try:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode):
                    raise OSError
                with os.fdopen(fd, "rb", closefd=False) as source:
                    return self._poll(source, info)
            finally:
                os.close(fd)
        except (OSError, ValueError):
            raise OSError("Claude transcript unavailable") from None

    def _poll(self, source, info):
        size, identity = info.st_size, (info.st_dev, info.st_ino)
        reset = self._file is not None and (
            self._file != identity
            or size < self._size
            or _anchor(source, self._size) != self._anchor
        )
        if not reset and self._file and size == self._size:
            return []
        events = deque(maxlen=MAX_EVENTS)
        lifecycle = None
        startup = self._file is None or reset
        if reset or size - self._offset > MAX_READ:
            self._generation += 1
            self._seen.clear()
            self._tools.clear()
            self._offset = max(0, size - MAX_READ)
            # Do not splice a partial JSON line onto the previous observation.
            source.seek(max(0, self._offset - 1))
            self._discard = self._offset > 0 and source.read(1) != b"\n"
            lifecycle = self._event("unknown", info.st_mtime, "gap")
            events.append(lifecycle)
        source.seek(self._offset)
        data = source.read(size - self._offset)
        if len(data) != size - self._offset:
            raise OSError
        # Leave a partial final record on disk until its newline arrives.
        for line in BytesIO(data):
            if self._discard:
                self._offset += len(line)
                self._discard = not line.endswith(b"\n")
                continue
            if not line.endswith(b"\n"):
                break
            self._offset += len(line)
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except (ValueError, RecursionError):
                lifecycle = self._event("unknown", info.st_mtime, str(self._offset))
                events.append(lifecycle)
                continue
            if isinstance(row, dict):
                for event in self._observations(row):
                    if startup and event["kind"] == "start":
                        events.clear()  # Seed the latest turn only.
                    if event["kind"] in _LIFECYCLE:
                        lifecycle = event
                    events.append(event)
        self._file, self._size, self._anchor = identity, size, _anchor(source, size)
        if lifecycle and lifecycle not in events:
            events[0] = lifecycle  # Preserve state when tool traffic fills the batch.
        return list(events)

    def _event(self, kind, stamp, key):
        result = dict(id=_key(f"{self._generation}:{key}"), kind=kind, time=stamp)
        if kind in ("delegate", "helper_done"):
            result["peer"] = "Helper"
        return result

    def _observations(self, row):
        kind = row.get("type")
        if (
            kind not in ("user", "assistant", "system")
            or row.get("isSidechain")
            or row.get("isMeta")
        ):
            return
        session, ident = _key(row.get("sessionId")), _key(row.get("uuid"))
        if not session or not ident or ident in self._seen:
            return
        try:
            instant = datetime.fromisoformat(row["timestamp"])
            if not instant.tzinfo or instant.timestamp() <= 0:
                return
            stamp = instant.timestamp()
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            return
        if self._session is None:
            self._session = session
        if self._session != session:
            return
        _remember(self._seen, ident, None, MAX_SEEN)
        if kind == "system":
            if row.get("subtype") in ("api_error", "model_refusal_no_fallback"):
                yield self._event("attention", stamp, ident)
            return
        message = row.get("message")
        if not isinstance(message, dict) or message.get("role") != kind:
            return
        content = message.get("content")
        blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
        if kind == "user":
            results = [b for b in blocks if b.get("type") == "tool_result"]
            if results:
                # Agent metadata is at row level. It cannot establish which of
                # several tool results carried a particular helper's answer.
                metadata = row.get("toolUseResult") if len(results) == 1 else None
                for index, result in enumerate(results):
                    matched = self._tools.pop(_key(result.get("tool_use_id")), None)
                    if not matched:
                        continue
                    action, label, detail = matched
                    signal = self._result(result, metadata, action)
                    if signal:
                        event = self._event(signal, stamp, f"{ident}:{index}")
                        if label:
                            event["toolName"] = label
                        if detail:
                            event["callDetail"] = detail
                        yield event
            elif row.get("turnOrigin") in ("human", "sdk") or (
                row.get("turnOrigin") is None
                and row.get("promptSource") != "system"
                and row.get("promptId")
                and "toolUseResult" not in row
            ):
                self._tools.clear()
                yield self._event("start", stamp, ident)
            elif row.get("turnOrigin") == "peer":
                yield self._event("update", stamp, ident)
            return
        stop = message.get("stop_reason")
        if row.get("isApiErrorMessage") or stop in ("refusal", "max_tokens"):
            yield self._event("attention", stamp, ident)
            return
        tools = [b for b in blocks if b.get("type") == "tool_use"]
        if any(b.get("type") == "text" for b in blocks):
            signal = "complete" if stop == "end_turn" and not tools else "update"
            yield self._event(signal, stamp, ident)
        for index, tool in enumerate(tools):
            call, name = _key(tool.get("id")), tool.get("name")
            if not call or not isinstance(name, str) or call in self._tools:
                continue
            action = _TOOLS.get(name, "tool")
            label = {"WebFetch": "Web fetch", "WebSearch": "Web search",
                     "Read": "Read", "Edit": "Edit", "Write": "Edit", "MultiEdit": "Edit",
                     "NotebookEdit": "Edit", "Grep": "Search", "Glob": "Search",
                     "Bash": "Shell"}.get(name)
            detail = ""
            if label:
                args = call_context.arguments(tool.get("input"))
                value = call_context.target(label, args)
                if name == "Read" and value:
                    start, count = args.get("offset"), args.get("limit")
                    if (type(start) is int and type(count) is int and start > 0
                            and count > 0 and start + count <= 10_000_000):
                        value += f" L{start}-{start + count - 1}"
                detail = name + (" · " + value if value else "")
            _remember(self._tools, call, (action, label, detail), MAX_TOOLS)
            if action in ("wait", "delegate"):
                yield self._event(action, stamp, f"{ident}:{index}")

    def _result(self, block, metadata, action):
        """Only a matched result can confirm an edit, response or helper finish."""
        if block.get("is_error"):
            return "attention" if action == "wait" else "warning"
        if action == "wait":
            return "resume"
        if action == "delegate":
            if isinstance(metadata, dict) and _key(metadata.get("agentId")):
                if metadata.get("status") == "completed":
                    return "helper_done"
            return None
        return action
