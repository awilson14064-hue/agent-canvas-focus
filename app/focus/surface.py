"""Color and motion in a read-only Kitty window, independent of the chat PTY."""

import math
import re
import os
import unicodedata

from native_borders import border
from preferences import COMMON
from native_content import content, timeline_hits, _clock
from lesson_stream import trail
import panels

TONES = dict(
    working=(102, 226, 214),
    waiting=(250, 198, 98),
    attention=(255, 143, 123),
    ready=(116, 232, 158),
    complete=(116, 232, 158),
    unknown=(161, 174, 196),
    idle=(152, 185, 204),
)
STATUS = dict(
    working="● WORKING",
    waiting="Ⅱ WAITING",
    attention="! ATTENTION",
    ready="○ READY",
    complete="✓ TURN DONE",
    unknown="? UNKNOWN",
    idle="○ IDLE",
)
LABELS = dict(
    main="Agent Canvas   /   Live task timeline",
    activity="Latest action explained",
    progress="Task summary",
)
RESET = "\033[0m"


def color(rgb):
    return "\033[38;2;%d;%d;%dm" % rgb


def mix(a, b, amount):
    return tuple(round(x + (y - x) * amount) for x, y in zip(a, b))


def clock_state(data):
    if data["health"] != "connected":
        return "unknown"
    if not data["frames"]:
        # A freshly linked Codex conversation is ready before its first
        # request. Never manufacture a completion or fold the panes.
        return "ready" if data.get("source") == "Codex" else "unknown"
    return data["frames"][-1]["state"]


def controls(data):
    return [
        (f"1–{len(COMMON['style'])}", "   ".join(style.title() for style in COMMON["style"])),
        ("G", "Next theme   ·   " + data["style"].title()),
        ("U", "Border motion   ·   " + data.get("energy", "Balanced")),
        ("Z", "Working light   ·   " + data.get("light", "Circuit")),
        ("J", "Border glyphs   ·   " + data.get("edge", "Smooth")),
        ("L", "Activity view   ·   " + data.get("insight", "Learn")),
        ("Tab", "Next view in the bottom pane"),
        ("H", "Toggle event history"),
        ("W", "veRn background   ·   " + data.get("wordmark", "Beam")),
        ("Y", "Glyph style   ·   " + data.get("detail", "Smooth")),
        ("K", "veRn layout   ·   " + data.get("arrangement", "Single")),
        ("[ ]", "Review an earlier or later action"),
        ("X", "Return to latest action"),
        ("B", "Background   ·   " + data["background"]),
        ("+ / -", "Speed   ·   " + str(data["speed"]) + "×"),
        ("I", "Intensity   ·   " + str(data["strength"]) + "×"),
        ("E", "Outer edge   ·   " + ("on" if data["outer"] else "off")),
        ("N", "Open or hide companion views"),
        ("A / P", "Toggle Activity or Progress"),
        ("F", "Hold both panes" if not data["hold"] else "Release pinned panes"),
        ("M", "Motion   ·   " + ("off" if data["still"] else "on")),
        ("C", "Color   ·   " + ("off" if data["mono"] else "on")),
        ("T", "Fold after   ·   " + (str(data["delay"]) + "s" if data["delay"] else "never")),
        ("D", "Show live" if data["demo"] else "Replay demo"),
        ("Space", "Resume display" if data["paused"] else "Pause display"),
        (
            "V",
            "Public text   ·   " + ("on" if data["prose"] else "off")
            if data["can_text"]
            else "Activity labels only",
        ),
        ("O / S", "Settings / Studio"),
        ("?", "Back to views"),
    ]


def buttons(view, data, width, height):
    """The same cell map is used for painting and for pointer hit testing."""
    pad = 3 if width > 44 else 2
    if height < 8:
        return
    if data.get("settings") and view == "progress":
        labels = [("?", "Back"), ("[", "Prev"), ("]", "Next")]
    elif view == "progress":
        for left, text, key in panels.tabs(data, width - 2 * pad):
            yield pad + left, 2, text, key
        current = panels.active(data)
        if current == "Guide":
            mode = data.get("guide", "card")
            labels = [("[", "Prev"), ("]", "Next")]
            if mode != "grid":
                labels.append(("/", "All icons"))
            labels.append(("\r", "Flow" if mode == "card" else "Card"))
        elif current in ("Summary", "History"):
            labels = [("panel/Inside", "Inside"), ("o", "Settings"), ("q", "Hide")]
        else:
            labels = [("[", "Older"), ("]", "Newer"), ("x", "Live"), ("q", "Hide")]
    elif view == "activity" and data.get("review"):
        labels = [("x", "Back to live"), ("[", "Older"), ("]", "Newer"), ("q", "Hide")]
    elif view == "main":
        labels = [
            ("o", "Settings"),
            ("g", "Theme"),
            ("n", "Views"),
            (" ", "Resume" if data["paused"] else "Pause"),
        ]
        if data.get("demo"):
            labels.append(("r", "Replay"))
        labels.append(("q", "Close"))
    else:
        labels = [
            ("o", "Settings"),
            ("g", "Theme"),
            (
                "l",
                {"Learn": "Details", "Details": "Status", "Status": "Learn"}[
                    data.get("insight", "Learn")
                ],
            ),
            ("q", "Hide"),
        ]
    x = pad
    if view == "activity" and width >= 34 and not data.get("review"):
        position = pad
        for idx, label in enumerate(COMMON["insight"]):
            text = ("● " if label == data.get("insight", "Learn") else "  ") + label
            yield position, 2, text, f"set/insight/{idx}"
            position += len(text) + 2
    if view == "activity" and height >= 14:
        for left, label, key, _selected in trail(data, width - 2 * pad):
            yield pad + left, height - 3, label, key
    if view == "main" and width >= 55:
        word = "W " + data.get("wordmark", "Beam")
        glyph = "Y " + data.get("detail", "Smooth")
        energy = "U " + data.get("energy", "Balanced")
        position = 6 + len(data["style"])
        for text, key in ((word, "w"), (glyph, "y"), (energy, "u")):
            if position + len(text) > width - 17:
                break
            yield position, 0, text, key
            position += len(text) + 2
    for key, label in labels:
        prefix = "Space" if key == " " else key.upper()
        text = f"{prefix} {label}" if width >= 44 and (view != "main" or width >= 67) else label
        if key == "\r":
            text = "Enter " + label if width >= 44 else label
        if key.startswith("panel/"):
            text = label
        if x + len(text) > width - pad:
            break
        yield x, height - 2, text, key
        x += len(text) + (2 if width < 74 else 3)


def click(view, data, width, height, raw):
    width, height = min(width, 360), min(height, 140)
    lower = panels.active(data) if view == "progress" and not data["settings"] else None
    if (view == "activity" and data.get("details")) or lower:
        wheel = re.findall(rb"\x1b\[<(64|65);\d{1,4};\d{1,4}M", raw)
        frames = data.get("frames", [])
        if wheel and lower == "Guide":
            return "]" if wheel[-1] == b"65" else "["
        if wheel and frames:
            ids = [frame["seq"] for frame in frames]
            seq = (data.get("review") or data.get("lesson") or frames[-1]).get("seq")
            pos = ids.index(seq) if seq in ids else 0
            for direction in wheel:
                pos = max(0, min(len(ids) - 1, pos + (-1 if direction == b"64" else 1)))
            return "x" if pos == len(ids) - 1 else f"review/{ids[pos]}"
    match = re.search(rb"\x1b\[<0;(\d{1,4});(\d{1,4})M", raw)
    if not match:
        return ""
    x, y = [int(c) - 1 for c in match.groups()]
    for left, row, label, key in buttons(view, data, width, height):
        if y == row and left <= x < left + len(label):
            return key
    if lower and lower not in ("History", "Summary"):
        pad = 3 if width > 44 else 2
        return panels.hit(data, width - 2 * pad, height - 7, x - pad, y - 4)
    if view == "activity" and data.get("details"):
        from native_content import details_hits

        pad = 3 if width > 44 else 2
        if pad <= x < width - pad:
            seq = details_hits(data, width - 2 * pad, height - 7).get(y - 4)
            if seq is not None:
                return f"review/{seq}"
    if view == "main" or (view == "progress" and data["history"] and not data["settings"]):
        pad = 3 if width > 44 else 2
        seq = timeline_hits(data, width - 2 * pad, height - 7).get(y - 4)
        if seq is not None and pad <= x < width - pad:
            return f"review/{seq}"
    return ""


def draw(view, data, width, height, phase):
    """Assemble clipped, color-grouped rows. Reject control codes in all input."""
    width, height = min(width, 360), min(height, 140)
    if width < 12 or height < 4:
        return ["Resize"[:width]]
    state = clock_state(data)
    still = data["still"] or data["paused"]
    style = data["style"]
    tone = TONES[state]
    palette = dict(
        ink=(227, 237, 249),
        dim=(146, 167, 189),
        accent=tone,
        peer=(192, 161, 255),
        warn=(255, 179, 119),
        success=TONES["complete"],
    )
    base = palette["peer"] if view == "progress" and state == "working" else tone
    for i, amount in enumerate((0.36, 0.59, 0.83, 1.0)):
        palette[i] = mix((3, 8, 17), base, amount)
    if data["mono"]:
        palette = {k: (round(sum(rgb) / 3),) * 3 for k, rgb in palette.items()}
    colors = {k: color(v) for k, v in palette.items()}
    cells = [[(" ", None)] * width for _ in range(height)]

    def put(x, y, s, role):
        if not (0 <= y < height and 0 <= x < width):
            return
        for offset, ch in enumerate(s[: width - x]):
            if unicodedata.category(ch)[0] == "C" or unicodedata.combining(ch):
                ch = " "
            elif unicodedata.east_asian_width(ch) in ("F", "W"):
                ch = "·"
            cells[y][x + offset] = (ch, role)

    if not data.get("pixelRails"):
        for x, y, ch, lvl in border(style, width, height, phase, still):
            put(x, y, ch, lvl)
    put(2, 0, " " + style.upper() + " ", 3)
    source = "DEMO" if data["demo"] else data["source"]
    mark = "PAUSED" if data["paused"] else STATUS[state]
    if data["health"] != "connected":
        mark = "UNLINKED" if data["health"] == "unlinked" else "UNAVAILABLE"
    if width > len(mark) + len(style) + 9:
        put(width - len(mark) - 4, 0, " " + mark + " ", "accent")
    pad = 3 if width > 44 else 2
    body = "main" if view == "progress" and data.get("history") else view
    title = (
        "Controls"
        if data["settings"] and view == "progress"
        else ("History" if view == "progress" and body == "main" else LABELS[view])
    )
    if view == "main" and data["demo"]:
        title = "Agent Canvas  /  Guided replay"
    if view == "activity" and data.get("review"):
        title = "Reviewing  ·  " + _clock(data["review"], data.get("demo"))
    if view == "activity" and data.get("details"):
        title = "Process details" if not data.get("review") else title
    if view == "activity" and not data.get("learn", True) and not data.get("review"):
        title = "Live status"
    tabs = view == "progress" and not data["settings"] and height >= 8
    if view == "activity" and not data.get("review") and width >= 34:
        title = " " * 28
    elif not tabs:
        put(pad, 2, title.upper(), "ink")
    if not tabs and width > len(source) + len(title) + 9:
        put(width - pad - len(source), 2, source, "peer")
    if data["settings"] and view == "progress":
        start = max(0, 4)
        size = max(1, height - 7)
        options = controls(data)
        for i, (key, desc) in enumerate(
            options[(data["page"] % math.ceil(len(options) / size)) * size :][:size]
        ):
            put(pad, start + i, key, "accent")
            put(pad + 7, start + i, desc[: max(0, width - pad * 2 - 7)], "ink")
    elif tabs and panels.active(data) not in ("History", "Summary"):

        def body_put(x, y, text, role):
            if 0 <= x < width - 2 * pad and 0 <= y < height - 7:
                put(x + pad, y + 4, text[: width - 2 * pad - x], role)

        panels.draw(body_put, data, width - 2 * pad, height - 7, 0 if still else phase)
    else:
        for x, y, run, role in content(
            body, data, width - 2 * pad, max(0, height - 7), phase, still
        ):
            put(x + pad, y + 4, run[: max(0, width - 2 * pad - x)], role)
    steps = trail(data, width - 2 * pad) if view == "activity" and height >= 14 else []
    for left, _, _, _ in steps[1:]:
        put(pad + left - 3, height - 3, " → ", "dim")
    for x, y, label, key in buttons(view, data, width, height):
        if key.startswith("review/"):
            selected = any(target == key and active for _, _, target, active in steps)
            put(x, y, label, "accent" if selected else "peer")
            continue
        put(x, y, label, "accent" if key in ("o", "x") or label.startswith("● ") else "dim")
    if not data.get("pixelRails"):
        for i in range(1, pad):
            put(
                i, height // 2, "◆" if i == 1 else "─", 3 if still else 1 + int((phase * 4 + i) % 3)
            )
    rows = []
    for row in cells:
        parts = []
        previous = None
        for ch, role in row:
            if role is not None and role != previous:
                parts.append(colors[role])
                previous = role
            parts.append(ch)
        rows.append("".join(parts) + RESET)
    return rows


def paint(current, previous):
    changed = len(previous) != len(current)
    out = ["\033[2J"] if changed else []
    for i, row in enumerate(current):
        if changed or previous[i] != row:
            out.append(f"\033[{i + 1};1H" + row)
    if out:
        os.write(1, ("\033[?2026h" + "".join(out) + "\033[?2026l").encode())
