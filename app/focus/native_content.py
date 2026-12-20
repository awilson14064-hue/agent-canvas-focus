"""Read-only terminal views. All coordinates are relative to the supplied body.

The observer owns lifecycle state. Animations convey that state without deriving
progress, remaining work or completion from a clock.
"""

from collections import Counter
from math import cos, sin, tau
import re
import textwrap
from time import localtime, strftime
from unicodedata import category, east_asian_width


if __package__:
    from . import call_lesson
    from .call_context import detail as call_detail
else:
    import call_lesson
    from call_context import detail as call_detail


_ACTIONS = {
    "start": ("◆", "Work started"),
    "resume": ("▶", "Work resumed"),
    "read": ("≡", "Read project files"),
    "search": ("⌕", "Searched for information"),
    "command": ("›", "Ran a command"),
    "tool": ("◇", "Used a tool"),
    "edit": ("✎", "Edited files"),
    "check": ("✓", "Checked the work"),
    "delegate": ("↗", "Asked a helper"),
    "message": ("→", "Sent a message"),
    "reply": ("←", "Received a reply"),
    "helper_done": ("✓", "Helper finished"),
    "update": ("●", "Progress update"),
    "wait": ("Ⅱ", "Waiting for a reply"),
    "attention": ("!", "Needs attention"),
    "warning": ("!", "A step reported a problem"),
    "complete": ("✓", "Turn finished"),
    "unknown": ("?", "Status unavailable"),
    "collapse": ("✓", "Turn finished"),
}
_STATES = {
    "working": ("Working", "accent"),
    "waiting": ("Waiting", "accent"),
    "idle": ("Idle", "dim"),
    "attention": ("Needs attention", "warn"),
    "complete": ("Turn finished", "success"),
    "unknown": ("Status unavailable", "dim"),
}
_OPERATIONS = {"read", "search", "edit", "check", "command", "tool"}
_DIRECTION = {"delegate": "Task", "message": "Message", "reply": "Reply"}


def _fit(text, width):
    return text if len(text) <= width else text[: max(0, width - 1)] + "…"


def _clock(frame, demo):
    stamp = frame.get("time")
    if not isinstance(stamp, (int, float)) or not 0 <= stamp < 1e11:
        return "  --:-- "
    if demo:
        return "+%02d:%02d" % divmod(int(stamp), 60) if stamp < 6000 else ">99min"
    return strftime("%H:%M:%S", localtime(stamp))


def _comment(frame, snap):
    """Accept only opt-in commentary or a fixed demo line. Strip terminal controls."""
    text = frame.get("public")
    if not isinstance(text, str) or not (
        snap.get("demo") or (snap.get("prose") and frame.get("kind") == "update")
    ):
        return ""
    # Use one-column cells throughout, including on narrow or scaled terminals.
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text[:280])
    clean = "".join(
        c
        if c.isprintable() and category(c)[0] != "M" and east_asian_width(c) not in ("W", "F")
        else " "
        for c in text
    )
    return " ".join(re.sub(r"\*\*([^*]+)\*\*", r"\1", clean).split())


def _peer(frame):
    name = frame.get("peer")
    if isinstance(name, str) and re.fullmatch(r"Agent [1-9][0-9]{0,2}|Helper|Reviewer", name):
        return name
    return ""


def _label(frame):
    kind = frame.get("kind")
    peer = _peer(frame)
    symbol, label = _ACTIONS.get(kind, _ACTIONS["unknown"])
    if kind == "command":
        symbol, label = {
            "Search": ("⌕", "Searched for matches"),
            "Read": ("≡", "Read files"),
            "List files": ("≡", "Listed files"),
            "Test": ("◇", "Ran tests"),
            "Git": ("◇", "Used Git"),
            "Python": ("›", "Ran Python"),
        }.get(_explicit_tool(frame), (symbol, label))
    if peer and kind in _DIRECTION:
        start, end = (peer, "Main") if kind == "reply" else ("Main", peer)
        symbol, label = "◇", f"{start} → {end}  ·  {_DIRECTION[kind]}"
    elif peer and kind == "helper_done":
        label = peer + " finished"
    elif peer and kind == "wait":
        label = "Waiting for " + peer
    if kind in ("attention", "warning"):
        role = "warn"
    elif kind in ("complete", "helper_done", "collapse"):
        role = "success"
    elif kind in _DIRECTION or kind == "wait":
        role = "peer"
    else:
        role = "accent"
    return symbol, label, role


def _explicit_tool(frame):
    # ImageView, for example, shares a coarse "check" kind with other checks.
    # Only an exact, known name can refine what we display.
    name = frame.get("toolName")
    if frame.get("kind") in _OPERATIONS and isinstance(name, str) and name in _TOOLS:
        return name
    return None


def _groups(frames):
    groups = []
    for frame in reversed(frames):
        kind = frame.get("kind")
        if (
            groups
            and kind in _OPERATIONS
            and kind == groups[-1][0].get("kind")
            and _explicit_tool(frame) == _explicit_tool(groups[-1][0])
            and call_detail(frame) == call_detail(groups[-1][0])
            and frame.get("peer") == groups[-1][0].get("peer")
        ):
            groups[-1][1] += 1
        else:
            groups.append([frame, 1])
    return groups


def _wrapped(text, width, rows):
    if not text or rows < 1 or width < 2:
        return []
    return textwrap.wrap(text, width, max_lines=rows, placeholder="…", break_on_hyphens=False)


def target_lines(text, width, rows):
    """Keep the distinguishing end of a filename or page in narrow panes."""
    if not text or width < 1 or rows < 1:
        return []
    if len(text) <= width:
        return [text]
    if rows >= 2:
        lines = _wrapped(text, width, 2)
        if lines and text.endswith(lines[-1]):
            return lines
        if len(text) <= 2 * width:
            return [text[:width], text[width:]]
        return [text[:width], "…" + text[-(width - 1):]] if width > 1 else ["…"]
    if width < 5:
        return [_fit(text, width)]
    left = (width - 1) // 2
    return [text[:left] + "…" + text[-(width - left - 1):]]


def _main(put, snap, frames, w, h, hits=None):
    demo = snap.get("demo")
    groups = _groups(frames)
    history = [f for f in (snap.get("peers") or frames) if _peer(f)][-4:]
    helpers = {f["peer"]: f for f in history}
    show = min(len(helpers), max(0, (h - 9) // 3))
    bottom = h - show - 2 if show else h
    clock_w = (6 if demo else 8) if w >= 32 else (5 if w >= 24 else 0)
    marker = clock_w + 1 if clock_w else 0
    left = marker + 2

    def clock(f, row):
        if clock_w:
            stamp = _clock(f, demo)
            put(0, row, stamp[-clock_w:] if demo else stamp[:clock_w], "dim")

    def short_label(label, limit):
        if len(label) > limit and " → " in label:
            label = label.split("  ·  ")[0]
        return _fit(label, limit)

    y = 0
    if h >= 8:
        put(
            0,
            0,
            "Newest actions first" if snap.get("health") != "unavailable" else "Last known events",
            "dim",
        )
        count = "Click a step to learn" if w > 44 else "Click a step"
        if w > 36:
            put(w - len(count), 0, count, "dim")
        y = 2
    for n, (f, repeat) in enumerate(groups):
        if y >= bottom:
            break
        first_row = y
        symbol, label, role = _label(f)
        if snap.get("review") and f.get("seq") == snap["review"].get("seq"):
            symbol, role = "▶", "peer"
        badge = f" ×{repeat}" if repeat > 1 else ""
        tool = _explicit_tool(f)
        limit = w - left - len(badge)
        if tool and (snap.get("learn", True) or snap.get("details")):
            label = tool
        elif len(label) > limit and f.get("kind") in _OPERATIONS:
            label = _BY_KIND.get(f["kind"], "Check")
        target = call_detail(f).split(" · ")[-1]
        if target and target != label and len(label) + 6 < limit:
            label += "  ·  " + target
        label = short_label(label, limit) + badge
        clock(f, y)
        put(marker, y, symbol, role)
        put(left, y, label, role if n == 0 or role != "accent" else "ink")
        y += 1
        # Preserve room for more than one event when the newest update is long.
        budget = min(4 if n == 0 else 2, bottom - y - (1 if n + 1 < len(groups) else 0))
        if w < 32 or h < 9:
            budget = min(budget, 2 if n == 0 else 0)
        lines = _wrapped(_comment(f, snap), w - left, budget)
        for line in lines:
            put(marker, y, "│", "dim")
            put(left, y, line, "ink" if n == 0 else "dim")
            y += 1
        if hits is not None and "seq" in f:
            for row in range(first_row, y):
                hits[row] = f["seq"]
        if h >= 14 and n + 1 < len(groups) and y + 1 < bottom and (lines or h > 22):
            put(marker, y, "│", "dim")
            y += 1
    if show:
        put(0, bottom + 1, "Latest helper events", "dim")
        for i, f in enumerate(list(helpers.values())[::-1][:show]):
            symbol, label, role = _label(f)
            if hits is not None and "seq" in f:
                hits[bottom + 2 + i] = f["seq"]
            clock(f, bottom + 2 + i)
            put(marker, bottom + 2 + i, symbol, role)
            put(left, bottom + 2 + i, short_label(label, w - left), "peer")


def timeline_hits(snapshot, w, h):
    if w < 12 or h <= 0:
        return {}
    hits = {}
    _main(lambda *_: None, snapshot, snapshot["frames"][-32:], w, h, hits)
    return hits


def _progress_kind(frame):
    # Match Details even when the provider wraps a recognized tool in a shell call.
    return {
        "Read": "read",
        "Search": "search",
        "List files": "read",
        "View image": "read",
        "Web search": "search",
        "Web fetch": "read",
        "Edit": "edit",
        "Test": "test",
    }.get(_explicit_tool(frame), frame.get("kind"))


def _progress(put, snap, frames, w, h):
    latest = frames[-1]
    update = snap.get("lastUpdate") or next((f for f in reversed(frames) if _comment(f, snap)), {})
    prose = _comment(update, snap)
    stale = snap.get("health") == "unavailable"
    title = "Last known update" if stale else "Latest update" if prose else "Latest action"
    put(0, 0, title, "dim")
    stamp = _clock(update if prose else latest, snap.get("demo"))
    if w > len(title) + len(stamp):
        put(w - len(stamp), 0, stamp, "dim")
    y = 1 if h < 10 else 2
    label = _label(latest)[1]
    # Leave room for three chart rows on the standard laptop layout.
    lines = min(6, max(2, h // 3))
    if prose and latest != update:
        lines = min(lines, max(2, h - y - 6))
    for line in _wrapped(prose or label, w, lines):
        put(0, y, line, "ink")
        y += 1
    show_latest = prose and latest != update and y < h - 2
    if show_latest:
        put(0, y, "└ " + label, _label(latest)[2])
        y += 1
    # A helper finishing a task does not imply it sent a message.
    links = snap.get("peers") or frames
    link = next((f for f in reversed(links) if _peer(f) and f.get("kind") in _DIRECTION), None)
    if link and y + 2 < h and (link != latest or (prose and not show_latest)):
        y += 1
        put(0, y, _label(link)[1], "peer")
        y += 1
    counts = Counter(_progress_kind(f) for f in frames)
    if h - y >= 3:
        y += 1
        put(0, y, "Recent activity", "dim")
        y += 1
    classes = [
        ("Lookups", ("read", "search")),
        ("Edits", ("edit",)),
        ("Tests", ("test",)),
        ("Actions", ("command", "check", "tool")),
        ("Helpers", ("delegate", "message", "reply", "helper_done")),
        ("Updates", ("update",)),
    ]
    totals = [(name, sum(counts[k] for k in kinds)) for name, kinds in classes]
    totals = sorted(((name, n) for name, n in totals if n), key=lambda pair: -pair[1])
    for name, count in totals[: max(0, h - y)]:
        put(0, y, name, "dim")
        put(9, y, str(count).rjust(2), "ink")
        length = max(1, round(count * min(w - 13, 32) / totals[0][1]))
        put(13, y, "━" * length, "peer" if name == "Helpers" else "accent")
        y += 1
    if not totals and y < h:
        put(0, y, "No tool activity observed", "dim")


# Braille stores two by four samples in one terminal cell.
_BITS = ((1, 2, 4, 64), (8, 16, 32, 128))


# Only these fixed names can choose a lesson. Never render tool arguments,
# executable paths, user-supplied command strings, or unrecognized tool names.
_TOOLS = {
    "Shell": ("shell", "A shell runs a program or a command."),
    "Read": ("page", "Opens a file to see what it contains."),
    "Search": ("lens", "Looks for matching words or patterns."),
    "Edit": ("pencil", "Adds, changes or removes text in a file."),
    "List files": ("folder", "Shows the files and folders in a location."),
    "View image": ("picture", "Opens an image so the agent can see it."),
    "Tool call": ("plug", "Asks a connected tool to perform a task."),
    "Message": ("out", "Sends information to another agent."),
    "Delegate": ("branch", "Gives a helper part of the work."),
    "Helper finished": ("done", "One helper finished its own task."),
    "Git": ("git", "Tracks file changes and project history."),
    "Test": ("flask", "Checks whether a feature works as expected."),
    "Python": ("script", "Runs instructions written in Python."),
    "Web search": ("web", "Finds web pages that match a question."),
    "Web fetch": ("fetch", "Retrieves the contents of a web page."),
}
_BY_KIND = {
    "read": "Read",
    "search": "Search",
    "edit": "Edit",
    "command": "Shell",
    "tool": "Tool call",
    "message": "Message",
    "delegate": "Delegate",
    "helper_done": "Helper finished",
}
_EVENTS = {
    "start": ("Start", "play", "The agent begins a new turn."),
    "resume": ("Resume", "play", "The agent continues after a pause."),
    "check": ("Check", "list", "The agent checks the result of its work."),
    "update": ("Update", "bubble", "The agent shares a progress report."),
    "reply": ("Reply", "in", "A helper sent a response back."),
    "wait": ("Wait", "sand", "The agent is waiting for a response."),
    "attention": ("Needs attention", "warning", "Check the chat for a question or problem."),
    "warning": ("Step warning", "warning", "Check the chat for the reported problem."),
    "complete": ("Turn finished", "tick", "This turn ended but helpers may still be working."),
    "unknown": ("Status unavailable", "lost", "No reliable activity signal is available."),
    "idle": ("Idle", "pause", "The terminal is ready for input."),
}


# These illustrations teach the type of tool without guessing its arguments.
_EXAMPLES = {
    "Shell": "Run a program from the terminal.",
    "Read": "Open the project instructions.",
    "Search": "Find where a shortcut is defined.",
    "Edit": "Fix a typo in a settings file.",
    "List files": "See which tests a folder contains.",
    "View image": "Inspect how a window looks.",
    "Tool call": "Ask a connected app for data.",
    "Message": "Share a test result with a helper.",
    "Delegate": "Ask a helper to review a change.",
    "Helper finished": "A reviewer completed their checks.",
    "Git": "Compare a file with its saved version.",
    "Test": "Check that a button opens a window.",
    "Python": "Count the rows in a table.",
    "Web search": "Find a tool’s documentation.",
    "Web fetch": "Read a page from the documentation.",
    "Update": "Report what changed so far.",
    "Start": "Begin work on a new request.",
    "Wait": "Wait for a reviewer to reply.",
    "Reply": "Receive feedback from a reviewer.",
    "Check": "Verify the result of a change.",
    "Step warning": "A check may need another look.",
    "Turn finished": "The main agent has answered.",
    "Needs attention": "The agent needs a decision.",
    "Resume": "Continue after a question is answered.",
}


# Inspector icons and one-line capabilities. The right-hand values below
# come only from the selected event, never from guesses about its command.
_INSPECT = {
    "Shell": ("›", "Runs a terminal command."),
    "Read": ("≡", "Opens a file to see its text."),
    "Search": ("⌕", "Finds words or patterns in text."),
    "Edit": ("✎", "Changes text inside a file."),
    "List files": ("▤", "Lists files and folders."),
    "View image": ("▣", "Opens an image for inspection."),
    "Tool call": ("◇", "Asks a tool to do a task."),
    "Message": ("→", "Sends a note to another agent."),
    "Delegate": ("↗", "Assigns a task to a helper."),
    "Helper finished": ("◆", "One helper finished its task."),
    "Git": ("±", "Tracks versions of a project."),
    "Test": ("◈", "Checks expected behavior."),
    "Python": ("λ", "Runs code written in Python."),
    "Web search": ("◎", "Finds pages matching a question."),
    "Web fetch": ("↓", "Retrieves a page by its address."),
    "Check": ("◇", "Checks a result."),
}


def _lesson(frame, health):
    if health in ("unlinked", "unavailable"):
        why = "No chat linked" if health == "unlinked" else "Source unavailable"
        return "Status unavailable", "lost", why
    kind, state = frame.get("kind"), frame.get("state")
    # Keep lifecycle evidence visible during a non-tool progress update.
    if kind == "update" and state in ("waiting", "attention", "complete", "unknown", "idle"):
        kind = "wait" if state == "waiting" else state
    if kind == "collapse":
        kind = "complete"
    name = _explicit_tool(frame)
    if not name and kind in _EVENTS:
        return _EVENTS[kind]
    if not name:
        name = _BY_KIND.get(kind)
    if name:
        return (name, *_TOOLS[name])
    return _EVENTS["unknown"]


def _icon(dot, line, radius, phase, glyph, tone):
    """Original 24-unit pictograms, sampled at the current cell resolution."""
    scale = radius / 12
    weight = 2 if radius >= 12 else 1

    def path(*points, role=tone, bold=False):
        for (x, y), (u, v) in zip(points, points[1:]):
            for offset in range(weight if bold else 1):
                dx, dy = (offset, 0) if abs(v - y) > abs(u - x) else (0, offset)
                line(
                    (x - 12) * scale + dx,
                    (y - 12) * scale + dy,
                    (u - 12) * scale + dx,
                    (v - 12) * scale + dy,
                    role,
                )

    def oval(x, y, a, b=None, role=tone, bold=False):
        b = a if b is None else b
        steps = max(16, round(8 * max(a, b) * scale))
        for offset in range(weight if bold else 1):
            for i in range(steps):
                angle = tau * i / steps
                dot(
                    (x - 12) * scale + (a * scale - offset) * cos(angle),
                    (y - 12) * scale + (b * scale - offset) * sin(angle),
                    role,
                )

    # Status silhouettes represent the main turn, independently of the last
    # tool. The animation loops freely and never measures task completion.
    if glyph == "working":
        angle = phase * 0.56
        rim = []
        for tooth in range(8):
            for offset, distance in ((-0.31, 8.5), (-0.2, 11.7), (0.2, 11.7), (0.31, 8.5)):
                a = angle + (tooth + offset) * tau / 8
                rim.append((12 + distance * cos(a), 12 + distance * sin(a)))
        path(*rim, rim[0], bold=True)
        oval(12, 12, 4.1, role="ink", bold=True)
        for i in range(4):
            a = angle + i * tau / 4
            oval(12 + 6.6 * cos(a), 12 + 6.6 * sin(a), 0.72, role="peer")
    elif glyph == "waiting":
        oval(12, 12, 10.7, bold=True)
        for i in range(12):
            a = i * tau / 12
            length = 7.4 if i % 3 == 0 else 8.3
            path(
                (12 + length * cos(a), 12 + length * sin(a)),
                (12 + 9 * cos(a), 12 + 9 * sin(a)),
                role="dim",
            )
        hand = phase * 2.1 - 1.08
        path((7.5, 9), (12, 12), role="ink", bold=True)
        path((12, 12), (12 + 7 * cos(hand), 12 + 7 * sin(hand)), bold=True)
        oval(12, 12, 0.8, role="ink")
    elif glyph == "attention":
        # Bell body, moving clapper, and two outward ringing strokes.
        path(
            (3, 18),
            (6, 14),
            (6, 9),
            (7, 6),
            (10, 4),
            (14, 4),
            (17, 6),
            (18, 9),
            (18, 14),
            (21, 18),
            (3, 18),
            bold=True,
        )
        oval(12, 2.6, 1.4, role="ink")
        path((9, 9), (10, 7), (12, 6), role="ink")
        oval(12 + 2 * sin(phase * 12), 20, 2, role="ink", bold=True)
        distance = 1 + 0.8 * cos(phase * 12)
        for side in (-1, 1):
            x = 12 + side * (8.5 + distance)
            path((x - 1.5 * side, 4), (x, 7), (x, 10), role="warn", bold=True)
    elif glyph == "complete":
        path(
            (12, 1),
            (21, 4),
            (21, 12),
            (19, 17),
            (16, 20),
            (12, 23),
            (8, 20),
            (5, 17),
            (3, 12),
            (3, 4),
            (12, 1),
            bold=True,
        )
        path((6, 11), (10.5, 15.5), (18, 8), role="ink", bold=True)
    elif glyph == "unknown":
        # Interrupted signal with a diagonal strike.
        for r in (6, 11, 16):
            arc = [(12 + r * sin(i / 20), 20 - r * cos(i / 20)) for i in range(-15, 16)]
            path(*(point for point in arc if sum(point) < 22), bold=True)
            path(*(point for point in arc if sum(point) > 26), bold=True)
        oval(12, 20, 1.5)
        path((3, 21), (21, 3), role="ink", bold=True)
    elif glyph == "idle":
        arc = [(12 + 9 * sin(i / 20), 13 - 9 * cos(i / 20)) for i in range(12, 115)]
        path(*arc, bold=True)
        path((12, 1), (12, 12), role="ink", bold=True)
    elif glyph == "paused":
        oval(12, 12, 10.8, bold=True)
        for x in (8, 14):
            path((x, 7), (x + 2, 7), (x + 2, 17), (x, 17), (x, 7), role="ink", bold=True)
    elif glyph in ("lens", "web"):
        oval(9, 9, 7, bold=True)
        if glyph == "web":
            oval(9, 9, 3, 6.5, role="peer")
            path((2, 9), (16, 9), role="peer")
        else:
            path((5, 9), (6, 6), (9, 5), role="ink")
        path((14, 14), (22, 22), (20, 22), (13, 15), role="peer", bold=True)
    elif glyph == "fetch":
        oval(12, 10, 9, bold=True)
        oval(12, 10, 4, 9, role="peer")
        path((3, 10), (21, 10), role="peer")
        path((12, 12), (12, 23), role="ink", bold=True)
        path((8, 19), (12, 23), (16, 19), role="ink", bold=True)
    elif glyph in ("page", "script", "list"):
        path((4, 1), (15, 1), (20, 6), (20, 22), (4, 22), (4, 1), bold=True)
        path((15, 1), (15, 6), (20, 6), role="peer")
        if glyph == "script":
            path((10, 9), (7, 13), (10, 17), role="ink")
            path((14, 9), (17, 13), (14, 17), role="ink")
            path((11, 18), (13, 8), role="peer")
        else:
            for i, y in enumerate((9, 13, 17)):
                if glyph == "list":
                    path((6, y), (7, y + 1), (9, y - 1), role="success")
                path(
                    (11 if glyph == "list" else 7, y),
                    (14 if i == 2 else 17, y),
                    role="peer" if i == int(phase * 1.4) % 3 else "ink",
                )
    elif glyph == "folder":
        path((1, 19), (1, 4), (9, 4), (12, 7), (22, 7), (22, 19), (1, 19), bold=True)
        path((1, 10), (22, 10), role="peer")
        for y in (13, 16):
            path((5, y), (15, y), role="ink")
    elif glyph == "picture":
        path((1, 4), (22, 4), (22, 20), (1, 20), (1, 4), bold=True)
        oval(16, 9, 2, role="warn")
        path((2, 17), (8, 10), (15, 19), role="ink", bold=True)
        path((13, 17), (17, 13), (22, 18), role="peer")
    elif glyph == "pencil":
        path((2, 22), (4, 15), (17, 2), (22, 7), (9, 20), (2, 22), bold=True)
        path((4, 15), (9, 20), role="ink")
        path((14, 5), (19, 10), role="peer", bold=True)
        path((11, 22), (22, 22), role="dim")
        path((9, 15), (15, 9), role="ink")
    elif glyph == "shell":
        path((1, 3), (22, 3), (22, 21), (1, 21), (1, 3), bold=True)
        path((1, 7), (22, 7), role="peer")
        path((5, 10), (10, 14), (5, 18), role="ink", bold=True)
        path((12, 18), (18, 18), role="peer" if cos(phase * 3) > 0 else "ink", bold=True)
    elif glyph == "plug":
        for x in (8, 16):
            path((x, 2), (x, 8), role="ink", bold=True)
        path((4, 8), (20, 8), (18, 15), (15, 18), (9, 18), (6, 15), (4, 8), bold=True)
        path((12, 18), (12, 21), (15, 23), (19, 23), role="peer", bold=True)
        path((12, 10), (10, 13), (14, 13), (12, 16), role="ink")
    elif glyph == "git":
        path((6, 5), (6, 18), bold=True)
        path((6, 16), (14, 16), (18, 12), (18, 8), role="peer", bold=True)
        for x, y in ((6, 3), (6, 20), (18, 6)):
            oval(x, y, 2.5, role="ink", bold=True)
    elif glyph == "flask":
        path((7, 2), (17, 2), role="ink", bold=True)
        path((9, 2), (9, 9), (2, 20), (3, 22), (21, 22), (22, 20), (15, 9), (15, 2), bold=True)
        path((6, 15), (11, 14), (15, 16), (19, 15), role="peer", bold=True)
        for x, y in ((9, 18), (14, 19), (12, 11)):
            oval(x, y, 0.9, role="ink")
    elif glyph == "branch":
        oval(12, 4, 3, bold=True)
        path((12, 7), (12, 12), (4, 12), (4, 16), bold=True)
        path((12, 12), (20, 12), (20, 16), bold=True)
        for x in (4, 20):
            oval(x, 19, 3, role="peer", bold=True)
    elif glyph in ("out", "in"):
        path((2, 3), (22, 3), (22, 16), (2, 16), (2, 3), bold=True)
        path((2, 4), (12, 11), (22, 4), role="ink")
        a, b = (5, 19) if glyph == "out" else (19, 5)
        path((a, 20), (b, 20), role="peer", bold=True)
        path((b + (a - b) * 0.22, 17), (b, 20), (b + (a - b) * 0.22, 23), role="peer", bold=True)
    elif glyph == "bubble":
        path((2, 3), (22, 3), (22, 17), (12, 17), (6, 22), (6, 17), (2, 17), (2, 3), bold=True)
        for i in range(3):
            oval(7 + 5 * i, 10, 1, role="ink" if i == int(phase * 2) % 3 else "peer")
    elif glyph == "sand":
        path((4, 2), (20, 2), (20, 6), (10, 16), (8, 18), (8, 21), bold=True)
        path((4, 2), (4, 6), (16, 18), (16, 21), bold=True)
        path((4, 21), (20, 21), bold=True)
        path((7, 6), (17, 6), (12, 11), (7, 6), role="peer")
        path((8, 20), (12, 17), (16, 20), role="peer", bold=True)
        dot(0, scale * (1 + (phase * 5) % 4), "ink")
    elif glyph == "done":
        oval(12, 12, 10, role="peer")
        path((7, 12), (11, 16), (17, 8), role="success", bold=True)
    elif glyph == "tick":
        path((3, 12), (9, 18), (21, 5), role="success", bold=True)
    elif glyph == "warning":
        path((1, 21), (12, 2), (23, 21), (1, 21), role="warn", bold=True)
        path((12, 9), (12, 14), role="ink", bold=True)
        oval(12, 17, 0.6, role="ink")
    elif glyph == "lost":
        path((6, 7), (6, 5), (9, 2), (15, 2), (18, 5), (18, 9), (12, 14), (12, 16), bold=True)
        oval(12, 21, 1)
    elif glyph == "pause":
        for x in (8, 16):
            path((x, 5), (x, 19), bold=True)
    else:
        path((6, 2), (21, 12), (6, 22), (6, 2), bold=True)


def _art(put, style, w, h, y0, phase, state, tone, glyph=None, *, compact=False):
    """Draw theme-specific motifs around a stable state mark or tool."""

    cols, rows = min(w, 92), min(h, 24)
    x0, y0 = (w - cols) // 2, y0 + (h - rows) // 2
    rx, ry = cols - 1, 2 * rows - 1
    radius = min(ry * 0.96, rx * 0.45)
    cells = {}

    def dot(x, y, color):
        x, y = round(x + rx), round(y + ry)
        if 0 <= x < cols * 2 and 0 <= y < rows * 4:
            cell = x // 2, y // 4
            value, previous = cells.get(cell, (0, "dim"))
            cells[cell] = (value | _BITS[x % 2][y % 4], previous if color == "dim" else color)

    def line(x, y, u, v, color):
        steps = max(1, round(max(abs(x - u), abs(y - v)) * 1.4))
        for i in range(steps + 1):
            dot(x + (u - x) * i / steps, y + (v - y) * i / steps, color)

    if compact:
        # A short pane fits a larger, legible icon alongside its explanation.
        radius = min(ry, rx) * 0.96
    elif style == "orbit":
        for index in range(3):
            for step in range(4 * cols):
                angle = tau * step / (4 * cols)
                x = rx * 0.91 * cos(angle)
                y = ry * 0.93 * sin(angle) * cos(phase * 0.42 + index * 1.04)
                if x * x + y * y > (radius + 2) ** 2:
                    lead = (angle - phase * 1.2 + index * 2) % tau
                    dot(x, y, tone if lead < 0.28 else "peer" if index == 1 else "dim")
    elif style == "phi":
        # Five hinged kites bloom on each side of the stable tool illustration.
        span = min(ry * 0.88, (rx - radius - 3) * 0.46)
        center = (rx + radius + 2) * 0.5
        if span > 1:
            for side in (-1, 1):
                for petal in range(5):
                    angle = tau * petal / 5 + 0.17 * phase
                    reach = span * (0.78 + 0.22 * cos(phase * 1.2 - petal * tau / 5))
                    dx, dy = reach * cos(angle), reach * sin(angle)
                    for hand in (-1, 1):
                        x = center + 0.618 * dx - hand * 0.29 * dy
                        y = 0.618 * dy + hand * 0.29 * dx
                        line(side * center, 0, side * x, y, "dim")
                        line(side * x, y, side * (center + dx), dy, "peer" if hand < 0 else tone)
    elif style == "thread":
        for x in range(-rx, rx + 1):
            for strand in range(3):
                y = ry * 0.83 * sin(x * 0.115 - phase * 1.2 + strand * tau / 3) * cos(1.35 * x / rx)
                if x * x + y * y > (radius + 2) ** 2:
                    dot(x, y, (tone, "peer", "dim")[strand])
    else:
        for x in range(-rx, rx + 1):
            if abs(x) < radius + 2:
                continue
            for lane in (-1, 0, 1):
                bend = min(1, max(0, (abs(x) - rx * 0.45) / (0.24 * rx)))
                y = lane * (ry * (0.27 + 0.42 * bend))
                pulse = (x - phase * 15 + 10 * lane) % max(22, cols)
                dot(x, y, tone if pulse < 7 else "dim")
                if pulse < 3:
                    dot(x, y + 1, "peer")

    # Keep the animated flanks clear of the central illustration.
    cells = {xy: value for xy, value in cells.items() if abs(xy[0] * 2 + 0.5 - rx) > radius + 2}
    _icon(dot, line, radius, phase, glyph or state, tone)
    for (x, y), (bits, role) in cells.items():
        put(x + x0, y + y0, chr(0x2800 + bits), role)


def _evidence(event):
    """Format independent observations. An exit code alone is not an outcome."""
    duration = event.get("durationMs")
    elapsed = ""
    if type(duration) in (int, float) and 0 <= duration < 1e12:
        if 0 < duration < 1:
            elapsed = "<1 ms"
        elif duration < 1000:
            elapsed = f"{duration:.0f} ms"
        elif duration < 60000:
            elapsed = f"{duration / 1000:.2f} s"
        else:
            minutes, seconds = divmod(int(duration / 1000), 60)
            elapsed = f"{minutes}m {seconds:02d}s"
    code = event.get("exitCode")
    code = str(code) if type(code) is int and -(2**31) <= code < 2**32 else ""
    outcome = event.get("outcome")
    result = "✓ Success" if outcome == "success" else "! Failed" if outcome == "failed" else ""
    return elapsed, code, result


def _inspected(event):
    # A failed tool can be classified as a warning. Preserve its verified
    # name, and distinguish the reported failure from an agent lifecycle.
    name = event.get("toolName")
    if event.get("kind") == "warning" and isinstance(name, str) and name in _TOOLS:
        return name, *_TOOLS[name]
    if event.get("kind") == "update":
        return _EVENTS["update"]
    return _lesson(event, "connected")


def _inspection(snap, w, h):
    """Shared geometry for the illustration, sequence and clickable body rows."""
    empty = ({}, 0, 0, h, {})
    review = snap.get("review")
    frames = snap.get("frames", [])[-32:]
    if not review and (not frames or snap.get("health") in ("unlinked", "unavailable")):
        return empty
    index = len(frames) - 1
    if review:
        seq = review.get("seq")
        index = next(
            (
                i
                for i, f in enumerate(frames)
                if f is review or (seq is not None and f.get("seq") == seq)
            ),
            None,
        )
        if index is None:
            # A detached review can outlive the bounded timeline.
            frames, index = [review], 0
    selected = frames[index]
    # Reserve five rows for the receipt at laptop size, up to eight on a taller pane.
    top = min(h, max(3, min(8, h // 2, h // 3 + 2)))
    limit = h - top - 1
    if limit <= 0 or w < 20:
        return selected, index, len(frames), h, {}

    groups = []
    previous = None
    for i, event in enumerate(frames):
        kind = event.get("kind")
        # Different results must stay independently visible even in a burst.
        key = (kind, _explicit_tool(event), call_detail(event), _peer(event), _evidence(event)[1:])
        if kind in _OPERATIONS and key == previous:
            groups[-1][1] += 1
            if not groups[-1][2]:
                groups[-1][0] = event
        else:
            groups.append([event, 1, False])
        if i == index:
            groups[-1][2] = True
            middle = len(groups) - 1
        previous = key
    start = max(0, min(middle - limit // 2, len(groups) - limit))
    rows = dict(enumerate(groups[start : start + limit], top + 1))
    return selected, index, len(frames), top, rows


def details_hits(snap, w, h):
    """Map visible, zero-based inspector body rows to their recorded event."""
    rows = _inspection(snap, w, h)[-1]
    return {
        y: frame["seq"]
        for y, (frame, _, _) in rows.items()
        if type(frame.get("seq")) is int and frame["seq"] >= 0
    }


def _route(event):
    if _peer(event) and event.get("kind") in _DIRECTION:
        return _label(event)[1].split("  ·  ")[0]
    return ""


def _facts(event, snap, width):
    elapsed, code, result = _evidence(event)
    facts = []
    if elapsed:
        facts.append(("Duration", elapsed, "ink"))
    if code:
        facts.append(("Exit code", code, "warn" if result == "! Failed" else "ink"))
    if _route(event):
        facts.append(("Route", _route(event), "peer"))
    elif _peer(event):
        facts.append(("Helper", _peer(event), "peer"))
    state = event.get("state")
    if state in _STATES:
        label, color = _STATES[state]
        label = {"complete": "Finished", "attention": "Attention", "unknown": "Unknown"}.get(
            state, label
        )
        facts.append(("At step" if snap.get("review") else "Turn", label, color))
    if event.get("time") is not None:
        facts.append(("Time", _clock(event, snap.get("demo")).strip(), "ink"))
    source = "Demo" if snap.get("demo") else snap.get("source")
    if source in ("Codex", "Claude Code", "Demo"):
        facts.append(("Source", source, "peer"))
    columns = []
    used = 0
    for header, value, color in facts:
        length = max(len(header), len(value))
        if used + length <= width:
            columns.append((header, value, color, length))
            used += length + 2
        if len(columns) >= (4 if width >= 46 else 3):
            break
    return columns


def _step_row(put, event, count, selected, y, w, snap):
    stamp = _clock(event, snap.get("demo")).strip()
    name = _inspected(event)[0]
    symbol, _, tone = _label(event)
    if name in _INSPECT:
        symbol = _INSPECT[name][0]
    elif name == "Wait":
        symbol = "‖"
    elapsed, code, result = _evidence(event)
    if result:
        tone = "success" if result == "✓ Success" else "warn"
    marker = "▶" if selected else "│"
    put(0, y, marker, "peer" if selected else "dim")
    put(2, y, stamp, "ink" if selected else "dim")
    x = len(stamp) + 3
    put(x, y, symbol, tone)
    badge = f" ×{count}" if count > 1 else ""
    label = _fit(name, w - x - 2 - len(badge)) + badge
    put(x + 2, y, label, "peer" if selected else "ink")
    # A grouped row describes a run, never a sum of its durations.
    note = _route(event) or result or (f"Exit {code}" if code else "")
    if count == 1 and elapsed:
        note = "  ".join(v for v in (elapsed, note) if v)
    space = w - x - 4 - len(label)
    if len(note) > space:
        note = result or _peer(event) or elapsed
    if not note and space >= 6:
        note = _fit(call_detail(event).split(" · ")[-1], space)
    if note and len(note) <= space:
        put(w - len(note), y, note, tone if result else "dim")


def _details(put, snap, w, h, phase, state, role):
    event, position, total, top, rows = _inspection(snap, w, h)
    if not event:
        title, glyph, message = _lesson({}, snap.get("health"))
        if snap.get("health") not in ("unlinked", "unavailable"):
            title, glyph, message = "Waiting", "sand", "Waiting for the first event."
        if h >= 6:
            _art(put, snap.get("style"), w, h - 3, 0, 0, state, role, glyph)
        put(0, max(0, h - 2), title.upper(), role)
        if h > 1:
            put(0, h - 1, message, "ink")
        return

    name, glyph, meaning = _inspected(event)
    meaning = call_detail(event) or _INSPECT.get(name, ("", meaning))[1]
    _, _, result = _evidence(event)
    if result:
        role = "success" if result == "✓ Success" else "warn"
    icon = min(2 * top, 18, w - 26) if top >= 4 and w >= 34 else 0
    if icon:
        _art(put, snap.get("style"), icon, top, 0, phase, state, role, glyph, compact=True)
    left = icon + 2 if icon else 0
    width = w - left
    put(left, 0, name.upper(), role)
    tag = result or ("Selected" if snap.get("review") else "Latest")
    if len(name) + len(tag) + 2 <= width:
        put(w - len(tag), 0, tag, role if result else "dim")
    if top >= 4:
        for i, line in enumerate(_wrapped(meaning, width, top - 3), 1):
            put(left, i, line, "ink")
    if top >= 3:
        facts = _facts(event, snap, width)
        padding = width - sum(size for _, _, _, size in facts)
        x = left
        for i, (header, value, color, size) in enumerate(facts):
            put(x, top - 2, header, "dim")
            put(x, top - 1, value, color)
            x += size + padding // max(1, len(facts) - 1)
    if rows:
        heading = "Nearby steps" if snap.get("review") else "Recent steps"
        counter = f"{position + 1} of {total}" if total > 1 else "1 event"
        put(0, top, heading, "peer")
        gap = w - len(counter) - len(heading) - 2
        if gap >= 0:
            put(len(heading) + 1, top, "─" * gap, "dim")
            put(w - len(counter), top, counter, "dim")
        for y, (step, count, selected) in rows.items():
            _step_row(put, step, count, selected, y, w, snap)


_STATE_MEANING = {
    "working": "The main agent is handling this request.",
    "waiting": "The agent is waiting for a response.",
    "attention": "Check the chat for a question or problem.",
    "complete": "This turn ended. Helpers may still be active.",
    "unknown": "The current turn has no confirmed status.",
    "idle": "The terminal is ready for input.",
}


def _status(put, snap, frames, w, h, phase, state, title, role):
    latest = frames[-1] if frames else {}
    meaning = _STATE_MEANING[state]
    health = snap.get("health")
    if health in ("unlinked", "unavailable"):
        meaning = "No chat linked" if health == "unlinked" else "Source unavailable"
        latest = {}
    elif snap.get("paused"):
        state, title, role = "paused", "View paused", "peer"
        meaning = "Updates are paused. Work can continue."
        phase = 0
    elif not latest:
        title, meaning = "No updates yet", "Waiting for the first event."
    elif state == "waiting" and latest.get("kind") == "reply":
        meaning = "A reply arrived. No resume reported yet."
    elif state == "waiting" and latest.get("kind") == "wait" and _peer(latest):
        meaning = f"The agent is waiting for {_peer(latest)}."
    elif state == "working" and latest.get("kind") == "helper_done":
        meaning = "A helper finished. The main turn is active."

    # A lifecycle marker would repeat the headline. Prefer the last concrete
    # action in this turn and bind the timestamp to that same event.
    caption = "LAST EVENT" if state == "paused" else "LATEST"
    if latest.get("kind") in ("wait", "attention", "complete", "collapse", "unknown"):
        caption = "REPORTED"
        if latest["kind"] != "unknown":
            for event in reversed(frames[:-1]):
                if event.get("kind") in ("start", "unknown"):
                    break
                if event.get("kind") in _OPERATIONS or event.get("kind") in _DIRECTION:
                    latest, caption = event, "LAST ACTION"
                    break

    # Only allowlisted tool labels or event names can reach the last-action row.
    # Show its own timestamp, never the time of a different nearby event.
    action = stamp = ""
    action_role = "ink"
    if latest:
        kind = latest.get("kind")
        _, action, signal = _label(latest)
        tool = _explicit_tool(latest)
        if tool:
            command = kind == "command" and tool in ("Shell", "Git", "Test", "Python")
            action = tool + (" command" if command else "")
        elif _peer(latest) and kind in _DIRECTION:
            action = action.split("  ·  ")[0]
        if signal in ("peer", "warn", "success"):
            action_role = signal
        stamp = _clock(latest, snap.get("demo")).strip()
        if caption == "REPORTED":
            action = ""
    # At laptop size the illustration occupies almost the full pane height.
    # Keep both the state and the most recent event readable without color.
    if w >= 38 and h >= 8:
        side = min(2 * (h - 1), w - 24, 38)
        left = side + 2
        width = min(w - left, 49)
        _art(put, snap.get("style"), side, h, 0, phase, state, role, compact=True)
        lines = _wrapped(meaning, width, 3)
        labels = _wrapped(action, width, 2)
        rows = 1 + len(lines) + (3 + len(labels) if stamp else 0)
        y = max(0, (h - rows) // 2)
        put(left, y, title.upper(), role)
        for row, line in enumerate(lines, y + 1):
            put(left, row, line, "ink")
        if stamp:
            y += len(lines) + 2
            put(left, y, "─" * width, "dim")
            put(left, y + 1, caption, "dim")
            put(left + width - len(stamp), y + 1, stamp, "dim")
            for row, line in enumerate(labels, y + 2):
                put(left, row, line, action_role)
        return

    def center(y, text, color):
        put(max(0, (w - len(text)) // 2), y, text, color)

    lines = _wrapped(meaning, w, 2)
    footer = "  ·  ".join(part for part in (action, stamp) if part)
    if len(footer) > w:
        footer = action
    picture = h - 1 - len(lines) - bool(footer)
    if picture >= 3:
        _art(put, snap.get("style"), w, picture, 0, phase, state, role)
    else:
        picture = 0
    center(picture, title.upper(), role)
    for row, line in enumerate(lines, picture + 1):
        center(row, line, "ink")
    if footer and h > 1 + len(lines):
        center(h - 1, footer, action_role)


def _activity(put, snap, frames, w, h, phase, still):
    review = snap.get("review")
    latest = review or snap.get("lesson") or (frames[-1] if frames else {})
    state = latest.get("state", "unknown")
    if state not in _STATES or snap.get("health") in ("unavailable", "unlinked"):
        state = "unknown"
    title, role = _STATES[state]
    speed = 0 if still else {"working": 1.0, "waiting": 0.3, "attention": 0.15}.get(state, 0)
    if snap.get("details"):
        _details(put, snap, w, h, phase * speed, state, role)
        return
    if review or snap.get("learn", True):
        name, glyph, meaning = _lesson(latest, "connected" if review else snap.get("health"))
        lesson = call_lesson.explain(name, latest)
        if lesson:
            meaning = lesson.meaning
        if h < 5:
            for i, label in enumerate([name.upper(), *_wrapped(meaning, w, h - 1)]):
                put(max(0, (w - len(label)) // 2), i, label, "ink" if i else role)
            return
        if h < 8 and w >= 24:
            icon_w = min(2 * h, w - max(14, len(name)) - 1)
            if icon_w >= 9:
                lines = [name.upper(), *_wrapped(meaning, w - icon_w - 1, h - 1)]
                _art(
                    put,
                    snap.get("style"),
                    icon_w,
                    h,
                    0,
                    phase * speed,
                    state,
                    role,
                    glyph,
                    compact=True,
                )
                for i, label in enumerate(lines):
                    put(icon_w + 1, i + (h - len(lines)) // 2, label, "ink" if i else role)
                return
        explanation = _wrapped(meaning, min(w, 62), 3 if w < 25 and h > 6 else 2)
        detail = call_lesson.display(name, latest) if review or snap.get("health") == "connected" else ""
        example = []
        if detail and h >= 8:
            prefix = "Example · " if snap.get("demo") else ""
            example = target_lines(prefix + detail, min(w, 62), 2)
        elif review and h >= 9 and name in _EXAMPLES:
            example = _wrapped("Example  ·  " + _EXAMPLES[name], min(w, 62), 2)
        footer = h >= 10 and not example
        gap = int(h >= 8)
        height = max(1, h - len(explanation) - 1 - gap - 2 * footer - len(example))
        _art(put, snap.get("style"), w, height, 0, phase * speed, state, role, glyph)
        y = height + gap
        for i, label in enumerate([name.upper(), *explanation]):
            put(max(0, (w - len(label)) // 2), y + i, label, "ink" if i else role)
        for i, line in enumerate(example):
            put(max(0, (w - len(line)) // 2), y + len(explanation) + 1 + i, line, "peer")
        if footer:
            status = title.upper()
            if frames and snap.get("health") not in ("unavailable", "unlinked"):
                status += "  ·  " + _clock(latest, snap.get("demo"))
            put(max(0, (w - len(status)) // 2), h - 1, status, "dim")
        return
    _status(put, snap, frames, w, h, phase * speed, state, title, role)


def content(view, snapshot, width, height, phase, still=False):
    """Return (x, y, text, role) runs. The host paints the window chrome."""
    runs = []
    if width <= 0 or height <= 0:
        return runs

    def put(x, y, text, role):
        if 0 <= x < width and 0 <= y < height and text:
            runs.append((x, y, _fit(text, width - x), role))

    frames = snapshot.get("frames", [])[-32:]
    if view == "activity" and width >= 12:
        _activity(put, snapshot, frames, width, height, phase, still)
    elif not frames:
        message = {"unavailable": "Source unavailable", "unlinked": "No chat linked"}.get(
            snapshot.get("health"), "Waiting for the first event"
        )
        put(max(0, (width - len(message)) // 2), height // 2, message, "dim")
    elif view == "main" and width >= 12:
        _main(put, snapshot, frames, width, height)
    elif width < 26 or height < 5:
        put(0, 0, _label(frames[-1])[1], "ink")
    elif view == "progress":
        _progress(put, snapshot, frames, width, height)
    return runs
