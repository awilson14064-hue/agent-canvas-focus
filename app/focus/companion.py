"""Agent Canvas companion. Read-only, one local source, no terminal control."""

import collections
import json
import os
from pathlib import Path
import re
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
import call_context
from model import ViewModel
from public_feed import UUID, public_text

# Scripted input is kept separate from actual observations.
EXAMPLE = [
    ("start", "I’ll check why the search shortcut stops working after you close a panel."),
    ("search", "I found two places that handle the same shortcut."),
    ("read", "The panel keeps keyboard focus after it closes."),
    ("update", "I’ll return focus to the editor when the panel closes."),
    ("edit", "I changed the close handler to give focus back to the editor."),
    ("delegate", "I asked a reviewer to check the keyboard behavior."),
    ("wait", "The change is ready. I’m waiting for the keyboard review."),
    ("reply", "The reviewer spotted a second case involving the Escape key."),
    ("resume", "I’ll check both ways of closing the panel."),
    ("check", "The shortcut works after closing with Escape or the mouse."),
    ("read", "I checked the browser documentation for keyboard focus."),
    ("attention", "One choice remains. Should the search box remember its last query?"),
    ("resume", "I’ll keep the current search behavior."),
    ("complete", "The shortcut now works after the panel closes. Both checks passed."),
    ("collapse", "The two unpinned views have folded back into this chat."),
]


def demo_frames():
    model = ViewModel()
    result = []
    for n, (kind, message) in enumerate(EXAMPLE):
        item = dict(id=n, time=n * 4, kind=kind)
        result.append(
            dict(
                **model.apply(item),
                seq=n,
                time=n * 4,
                kind=kind,
                public=message,
                peer="Reviewer" if kind in ("delegate", "wait", "reply") else "",
            )
        )
    result[1]["callDetail"] = "shortcuts.py"
    result[2]["callDetail"] = "panel.py L18-42"
    result[4]["callDetail"] = "panel.py"
    result[9].update(toolName="Test", callDetail="test_shortcuts.py")
    result[10].update(toolName="Web fetch", callDetail="WebFetch · developer.mozilla.org/…/focus")
    return result


def director_session():
    """Never pick a session from file age or from another visible terminal."""
    state = Path.home() / ".local/state/agent-canvas"
    try:
        owner, art = [
            json.loads((state / name).read_text())
            for name in ("status.json", "ambient-status.json")
        ]
        if owner.get("stopped") or owner["pid"] != art["controllerPid"]:
            return None
        if any(not 0 <= time.time() - s["updatedAt"] < 7 for s in (art, owner)):
            return None
        directors = [w for w in owner["windows"] if w["role"] == "director"]
        if len(directors) != 1:
            return None
        main = directors[0]
        for w in art["windows"]:
            if all(w[k] == main[k] for k in ("id", "pid", "window_id", "role")):
                obs = w.get("activity") or {}
                session = obs.get("session")
                if (
                    isinstance(session, str)
                    and UUID.fullmatch(session)
                    and Path("/proc", str(int(obs["pid"]))).is_dir()
                ):
                    return session
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def clean_commentary(value):
    """Second pass over allowlisted, opt-in public assistant updates only."""
    s = public_text(value, 240)
    s = re.sub(
        r"(?i)\b(?:bearer\s+\S+|[0-9a-f]{8}-[0-9a-f-]{27,}|[A-Za-z0-9_=-]{36,})", "[omitted]", s
    )
    s = re.sub(r"(?<!\w)(?:/|[a-zA-Z]:[\\/])[^\s]+", "[file]", s)
    return s


class Timeline:
    def __init__(self, source, name, allow_text=False):
        self.source, self.name, self.allow_text = source, name, allow_text
        self.frames = collections.deque(maxlen=32)
        self.recent = collections.deque(maxlen=512)
        self.model = ViewModel()
        self.seq = 0
        self.broken = False
        self.aliases = {}
        self.peers = collections.OrderedDict()
        self.last_update = None

    def snapshot(self):
        try:
            if self.source is None:
                return dict(source=self.name, health="unlinked", frames=[], prose=False)
            batch = self.source.poll()
            for event in batch:
                key = event["id"]
                if key in self.recent:
                    continue
                kind = event["kind"]
                stamp = float(event["time"])
                if not 0 < stamp < 1e11:
                    continue
                # File order is authoritative. Out-of-order provider clocks
                # must not roll the state back or change the displayed time.
                self.seq += 1
                view = self.model.apply(dict(id=self.seq, kind=kind, time=self.seq))
                self.recent.append(key)
                peer = event.get("peer") or ""
                if kind in ("start", "unknown"):
                    self.frames.clear()
                    self.peers.clear()
                    self.last_update = None
                if re.fullmatch(r"Agent [A-F0-9]{6}", peer):
                    if peer not in self.aliases and len(self.aliases) < 128:
                        self.aliases[peer] = "Agent " + str(len(self.aliases) + 1)
                    peer = self.aliases.get(peer, "Helper")
                elif peer != "Helper":
                    peer = ""
                comment = (
                    clean_commentary(event.get("public"))
                    if self.allow_text and kind == "update"
                    else ""
                )
                frame = dict(**view, kind=kind, time=stamp, seq=self.seq, peer=peer, public=comment)
                duration = event.get("durationMs")
                if type(duration) in (float, int) and 0 <= duration < 31536000000:
                    frame["durationMs"] = duration
                code = event.get("exitCode")
                if type(code) is int and -255 <= code <= 255:
                    frame["exitCode"] = code
                if event.get("outcome") in ("failed", "success"):
                    frame["outcome"] = event["outcome"]
                if event.get("toolName") in (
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
                ):
                    frame["toolName"] = event["toolName"]
                    if detail := call_context.detail(event):
                        frame["callDetail"] = detail
                self.frames.append(frame)
                if comment:
                    self.last_update = frame
                if peer:
                    self.peers[peer] = frame
                    self.peers.move_to_end(peer)
                    if len(self.peers) > 8:
                        self.peers.popitem(last=False)
            self.broken = False
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, OverflowError):
            self.broken = True
        return dict(
            source=self.name,
            health="unavailable" if self.broken else "connected",
            frames=list(self.frames),
            prose=self.allow_text,
            peers=list(self.peers.values()),
            lastUpdate=self.last_update,
        )


class Director:
    """Re-check local ownership on each poll. Discard history on rebind."""

    def __init__(self):
        self.identity = None
        self.current = Timeline(None, "Director")
        self.revision = 0

    def snapshot(self):
        from source import CodexSource

        ident = director_session()
        if ident != self.identity:
            self.identity = ident
            self.current = (
                Timeline(CodexSource(ident), "Director · Codex")
                if ident
                else Timeline(None, "Director")
            )
            self.revision += 1
        return dict(self.current.snapshot(), revision=self.revision)


def open_source(args):
    if args.claude:
        from claude_source import ClaudeSource

        return Timeline(ClaudeSource(Path(args.claude).expanduser()), "Claude Code")
    if args.demo:
        return Timeline(None, "No live source")
    ident = args.codex or os.environ.get("CODEX_THREAD_ID")
    if args.director:
        return Director()
    if not ident:
        return Director()
    if not UUID.fullmatch(ident):
        raise ValueError("Choose a valid Codex session.")
    from source import CodexSource

    return Timeline(CodexSource(ident), "Codex", args.public_updates)
