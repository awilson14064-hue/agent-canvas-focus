"""Conceptual input → operation → output, independent of task progress."""

from math import cos, sin, tau


if __package__:
    from . import call_lesson
else:
    import call_lesson

# These fallback captions illustrate a capability, not
# observed substeps or an assertion that a particular result was produced.
_FLOWS = {
    "Read": (("page", "File"), ("book", "Open"), ("text", "Text")),
    "Search": (("text", "Pattern"), ("lens", "Search"), ("matches", "Matches")),
    "Edit": (("page", "File"), ("pencil", "Edit"), ("diff", "Changes")),
    "List files": (("folder", "Folder"), ("lens", "List"), ("text", "Names")),
    "View image": (("picture", "Image"), ("eye", "View"), ("pixels", "Details")),
    "Shell": (("shell", "Command"), ("working", "Run"), ("page", "Result")),
    "Tool call": (("bubble", "Request"), ("plug", "Tool"), ("page", "Response")),
    "Git": (("book", "Versions"), ("git", "Compare"), ("diff", "Changes")),
    "Python": (("script", "Script"), ("working", "Run"), ("shell", "Result")),
    "Test": (("flask", "Test"), ("checks", "Checks"), ("page", "Result")),
    "Check": (("page", "Work"), ("lens", "Inspect"), ("checks", "Result")),
    "Web search": (("bubble", "Question"), ("web", "Search"), ("links", "Links")),
    "Web fetch": (("links", "Address"), ("fetch", "Fetch"), ("page", "Page")),
    "Message": (("robot", "Sender"), ("out", "Message"), ("person", "Receiver")),
    "Delegate": (("robot", "Main"), ("branch", "Task"), ("person", "Helper")),
    "Helper finished": (("person", "Helper"), ("checks", "Task"), ("flag", "Ended")),
    "Reply": (("person", "Helper"), ("in", "Reply"), ("robot", "Main")),
    "Update": (("robot", "Agent"), ("out", "Update"), ("bubble", "Chat")),
    "Start": (("bubble", "Request"), ("robot", "Agent"), ("working", "Work")),
    "Resume": (("pause", "Pause"), ("play", "Resume"), ("working", "Work")),
    "Wait": (("robot", "Agent"), ("sand", "Waits for"), ("in", "Reply")),
    "Needs attention": (("attention", "Alert"), ("bubble", "Chat"), ("eye", "Review")),
    "Step warning": (("working", "Step"), ("warning", "Warning"), ("eye", "Review")),
    "Turn finished": (("robot", "Main"), ("bubble", "Turn"), ("flag", "Ended")),
}


def _nodes(event, art):
    name = art._inspected(event)[0]
    if name not in _FLOWS:
        return [("pause", "Idle", "dim")] if name == "Idle" else [("lost", "No signal", "dim")]
    lesson = call_lesson.explain(name, event)
    first, middle, last = lesson.nodes if lesson else _FLOWS[name]
    peer = art._peer(event)
    if peer and name in ("Delegate", "Message"):
        first, last = ("robot", "Main"), ("person", peer)
    elif peer and name in ("Reply", "Helper finished"):
        first = ("person", peer)
    color = "peer"
    if name in art._TOOLS or name == "Check":
        if event.get("outcome") == "failed" or event.get("kind") == "warning":
            last, color = ("warning", "Failed"), "warn"
        elif event.get("outcome") == "success" and name in (
            "Test",
            "Check",
            "Shell",
            "Python",
            "Tool call",
        ):
            last, color = ("done", "Success"), "success"
    return [(*first, "ink"), (*middle, "accent"), (*last, color)]


def _picture(put, art, x0, y0, w, h, glyph, tone, phase):
    """Draw a 24-unit silhouette on a 2 by 4 dot grid per character."""
    rx, ry = w - 1, 2 * h - 1
    radius = min(rx, ry) * 0.96
    cells = {}

    def dot(x, y, color):
        x, y = round(x + rx), round(y + ry)
        if 0 <= x < 2 * w and 0 <= y < 4 * h:
            pos = x // 2, y // 4
            bits, _ = cells.get(pos, (0, tone))
            cells[pos] = bits | art._BITS[x % 2][y % 4], color

    def line(x, y, u, v, color):
        steps = max(1, round(max(abs(u - x), abs(v - y)) * 1.5))
        for i in range(steps + 1):
            dot(x + (u - x) * i / steps, y + (v - y) * i / steps, color)

    def path(*points, color=tone):
        r = radius / 12
        for (x, y), (u, v) in zip(points, points[1:]):
            line((x - 12) * r, (y - 12) * r, (u - 12) * r, (v - 12) * r, color)

    def circle(x, y, radius, color=tone):
        path(
            *((x + radius * cos(i * tau / 36), y + radius * sin(i * tau / 36)) for i in range(37)),
            color=color,
        )

    if glyph == "code":
        path((8, 5), (1, 12), (8, 19), color="accent")
        path((16, 5), (23, 12), (16, 19), color="accent")
        path((14, 2), (10, 22))
    elif glyph == "settings":
        for y, x in ((5, 7), (12, 17), (19, 10)):
            path((1, y), (x - 3, y))
            path((x + 3, y), (23, y))
            circle(x, y, 2.6, "accent")
    elif glyph == "browser":
        path((1, 3), (23, 3), (23, 21), (1, 21), (1, 3))
        path((1, 8), (23, 8))
        path((5, 12), (19, 12), color="ink")
        path((5, 16), (14, 16), color="ink")
    elif glyph == "book":
        for side in (-1, 1):

            def point(x, y):
                return 12 + side * x, y

            path((12, 6), point(5, 3), point(11, 3), point(11, 18), point(5, 18), (12, 21))
            for y in (7, 11, 15):
                path(point(3, y + 1), point(8, y), color="ink")
        path((12, 6), (12, 21))
    elif glyph in ("text", "matches", "diff", "checks"):
        for row, y in enumerate((3, 9, 15, 21)):
            start = 2
            if glyph == "checks":
                path((2, y - 2), (6, y - 2), (6, y + 2), (2, y + 2), (2, y - 2))
                start = 10
            if glyph == "diff" and row in (1, 2):
                path((1, y), (7, y), color="ink")
                if row == 2:
                    path((4, y - 2), (4, y + 2), color="ink")
                start = 10
            if glyph == "matches" and row == 1:
                path((1, 7), (23, 7), (23, 11), (1, 11), (1, 7), color="accent")
                continue
            path((start, y), (16 if row == 3 else 22, y))
    elif glyph == "eye":
        path((1, 12), (6, 6), (12, 4), (18, 6), (23, 12), (18, 18), (12, 20), (6, 18), (1, 12))
        circle(12, 12, 5, "ink")
        circle(12, 12, 1.5)
    elif glyph == "pixels":
        for x in (2, 10, 18):
            for y in (2, 10, 18):
                path(
                    (x, y),
                    (x + 4, y),
                    (x + 4, y + 4),
                    (x, y + 4),
                    (x, y),
                    color="ink" if x == y else tone,
                )
    elif glyph == "links":
        for a, b in ((1, 10), (14, 23)):
            path((a + 2, 7), (b, 7), (b, 17), (a + 2, 17), (a, 15), (a, 9), (a + 2, 7))
        path((6, 12), (18, 12), color="accent")
    elif glyph == "robot":
        path((2, 6), (22, 6), (22, 20), (2, 20), (2, 6))
        path((12, 2), (12, 6))
        circle(12, 2, 1.3)
        for x in (7, 17):
            circle(x, 11, 1.4, "accent")
        path((8, 16), (16, 16))
    elif glyph == "person":
        circle(12, 6.5, 5)
        path((2, 22), (3, 17), (7, 14), (17, 14), (21, 17), (22, 22), (2, 22))
    elif glyph == "flag":
        path((4, 23), (4, 2), (11, 2), (15, 5), (22, 5), (22, 15), (15, 15), (11, 12), (4, 12))
    else:
        art._icon(dot, line, radius, phase, glyph, tone)
    for (x, y), (bits, color) in cells.items():
        put(x0 + x, y0 + y, chr(0x2800 + bits), color)


def diagram(put, event, w, h, phase):
    """Paint one explanatory diagram inside a zero-based content rectangle."""
    if w <= 0 or h <= 0:
        return
    # native_content may call this module while drawing its Progress pane.
    if __package__:
        from . import native_content as art
    else:
        import native_content as art

    nodes = _nodes(event or {}, art)
    if w < 18:
        nodes = [nodes[len(nodes) // 2]]
    count = len(nodes)
    column = w // count
    height = min(h - 1, 10, max(0, (column - 2) // 2))
    size = height * 2
    top = max(0, (h - height - 1) // 2)
    last = None
    for i, (glyph, label, tone) in enumerate(nodes):
        center = (2 * i + 1) * w // (2 * count)
        left = center - size // 2
        if height >= 2:
            _picture(put, art, left, top, size, height, glyph, tone, phase)
            if last is not None:
                gap = left - last
                # A soft shared pulse lights both links together. Their positions
                # and the three illustrations never indicate task progress.
                color = "accent" if cos(phase * 2.3) > 0 else "dim"
                padding = 1 if gap >= 4 else 0
                put(
                    last + padding,
                    top + (height - 1) // 2,
                    "─" * (gap - 2 * padding - 1) + "→",
                    color,
                )
            last = left + size
        # Keep a distinguishing suffix on long file and host labels.
        if len(label) > column >= 9 and "." in label:
            split = (column - 1) // 2
            label = label[:split] + "…" + label[-(column - split - 1):]
        label = art._fit(label, column)
        put(center - len(label) // 2, top + height, label, tone)
