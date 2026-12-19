"""A compact, clickable map of recorded calls. All coordinates are body-local."""

from functools import lru_cache

if __package__:
    from .native_content import _art, _clock, _evidence, _fit, _inspected, _OPERATIONS, _TOOLS
else:
    from native_content import _art, _clock, _evidence, _fit, _inspected, _OPERATIONS, _TOOLS


_SHORT = {
    "Tool call": "Tool",
    "List files": "Files",
    "View image": "Image",
    "Delegate": "Assign",
    "Message": "Send",
    "Helper finished": "Done",
    "Web search": "Web",
    "Web fetch": "Fetch",
}
_CALLS = _OPERATIONS | {"delegate", "message"}


def _recorded(event):
    kind, name, seq = event.get("kind"), event.get("toolName"), event.get("seq")
    if type(seq) is not int or seq < 0 or not isinstance(kind, str):
        return False
    return kind in _CALLS or (kind == "warning" and isinstance(name, str) and name in _TOOLS)


def _layout(snap, w, h):
    """Lay out one chronological path. Alternate rows read in opposite directions."""
    if w < 1 or h < 1 or snap.get("health") != "connected":
        return []
    calls = [e for e in (snap.get("frames") or ())[-32:] if _recorded(e)]
    if not calls:
        return []
    selected = (snap.get("review") or snap.get("lesson") or {}).get("seq")
    focus = next((i for i, e in enumerate(calls) if e["seq"] == selected), len(calls) - 1)

    margin = 2 if w >= 12 else 0
    cols = min(6, max(1, (w - 2 * margin + 3) // 11))
    capacity = cols * (min(5, max(1, h // 5)) if margin else 1)
    start = max(0, min(focus - capacity // 2, len(calls) - capacity))
    visible = calls[start : start + capacity]
    rows = (len(visible) + cols - 1) // cols
    cols = (len(visible) + rows - 1) // rows
    width = min(16, (w - 2 * margin - 3 * (cols - 1)) // cols)
    header = int(h >= 5 and w >= 12)
    height = min(8, (h - header + 1) // rows - 1)
    left = (w - (width + 3) * cols + 3) // 2
    top = header + (h - header - (height + 1) * rows + 1) // 2
    nodes = []
    for i, event in enumerate(visible):
        row, col = divmod(i, cols)
        if row % 2:
            col = cols - 1 - col
        x, y = left + col * (width + 3), top + row * (height + 1)
        nodes.append((x, y, width, height, event, start + i == focus))
    return nodes


def hits(snap, w, h):
    """Return the recorded sequence at each icon and its caption."""
    return {
        (x + dx, y + dy): event["seq"]
        for x, y, width, height, event, _ in _layout(snap, w, h)
        for dx in range(width)
        for dy in range(height)
    }


@lru_cache(maxsize=96)
def _symbol(glyph, width, height, beat):
    cells = []

    def place(x, y, ch, role):
        cells.append((x, y, ch, role))

    _art(place, None, width, height, 0, beat, "working", "accent", glyph, compact=True)
    return cells


def _receipt(put, snap, event, name, w, tone):
    status = "Latest"
    if (snap.get("review") or {}).get("seq") == event["seq"]:
        status = "Selected"
    elif (snap.get("lesson") or {}).get("seq") == event["seq"]:
        status = "Learn"
    label = status + "  ·  " + name
    elapsed, code, result = _evidence(event)
    stamp = _clock(event, snap.get("demo")).strip() if event.get("time") is not None else ""
    result = result or ("Exit " + code if code else "")
    label = label if len(label) <= w else _fit(name, w)
    put(0, 0, label, tone)
    for notes in ((elapsed, result, stamp), (elapsed, result), (result or elapsed or stamp,)):
        text = "  ·  ".join(item for item in notes if item)
        if text and len(label) + len(text) + 2 <= w:
            put(w - len(text), 0, text, "dim")
            break


def _join(put, prev, node, tone, w):
    px, py, width, height = prev[:4]
    x, y = node[:2]
    middle = max(0, height - 2) // 2
    if y == py:
        put(min(px, x) + width, y + middle, "──→" if x > px else "←──", tone)
        return
    if abs(2 * x + width - w) <= 1:
        # A single column connects vertically through the caption gap.
        put(x + width // 2, py + height, "↓", tone)
        return
    # A turn occupies only the two cells beside the edge of the grid.
    right = x + width // 2 >= w // 2
    edge = x + width if right else x - 2
    put(edge, py + middle, "─╮" if right else "╭─", tone)
    put(edge, y + middle, "←╯" if right else "╰→", tone)
    for line in range(py + middle + 1, y + middle):
        put(edge + int(right), line, "↓" if line == py + height else "│", tone)


def render(put, snap, w, h, phase):
    """Render only observed calls. The clock never advances a selection."""
    if w < 1 or h < 1:
        return
    nodes = _layout(snap, w, h)
    if not nodes:
        message = {
            "unlinked": "No chat linked",
            "connected": "No recorded calls yet",
        }.get(snap.get("health"), "Source unavailable")
        text = _fit(message, w)
        put((w - len(text)) // 2, h // 2, text, "dim")
        return
    previous = None
    moving = not snap.get("review") and snap["frames"][-1].get("state") == "working"
    for node in nodes:
        x, y, width, height, event, selected = node
        name, glyph, _ = _inspected(event)
        failed = event.get("outcome") == "failed" or event.get("kind") == "warning"
        tone = "warn" if failed else "accent" if selected else "peer"
        if previous:
            _join(put, previous, node, tone if selected else "dim", w)
        previous = node
        if selected and h >= 5 and w >= 12:
            _receipt(put, snap, event, name, w, tone)
        if height > 1:
            beat = int(phase * 1.4) % 3 if selected and moving else 0
            for dx, dy, ch, color in _symbol(glyph, width, height - 1, beat):
                put(x + dx, y + dy, ch, tone if color == "accent" else color)
        label = _SHORT.get(name, name)
        if selected and width >= 3:
            label = "[" + _fit(label, width - 2) + "]"
        else:
            label = label[:width]
        color = tone if selected or failed else "ink"
        put(x + (width - len(label)) // 2, y + height - 1, label, color)
