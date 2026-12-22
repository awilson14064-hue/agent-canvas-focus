"""A browsable illustrated reference. It never reads the activity stream."""

if __package__:
    from .native_content import _BY_KIND, _EVENTS, _EXAMPLES, _INSPECT, _TOOLS, _art, _fit, _wrapped, target_lines
else:
    from native_content import _BY_KIND, _EVENTS, _EXAMPLES, _INSPECT, _TOOLS, _art, _fit, _wrapped, target_lines

_CARDS = {**_TOOLS, **{name: (glyph, line) for name, glyph, line in _EVENTS.values()}}
_SAMPLES = {
    **_EXAMPLES,
    "Status unavailable": "A link to the chat is lost.",
    "Idle": "A prompt awaits the next request.",
}
_KINDS = {
    **{name: kind for kind, name in _BY_KIND.items()},
    **{name: kind for kind, (name, _, _) in _EVENTS.items()},
    "List files": "read",
    "View image": "check",
    "Git": "command",
    "Python": "command",
    "Test": "check",
    "Web search": "search",
    "Web fetch": "read",
}
_SHORT = {
    "Helper finished": "Helper done",
    "Needs attention": "Attention",
    "Step warning": "Warning",
    "Turn finished": "Turn done",
    "Status unavailable": "No signal",
}
NAMES = tuple(_CARDS)
COUNT = len(NAMES)


def event_for(index):
    """A diagram selector with no invented observations or live metadata."""
    name = NAMES[index % COUNT]
    event = {"kind": _KINDS[name]}
    if name in _TOOLS:
        event["toolName"] = name
    return event


def _layout(w, h, index):
    """The dots and both preview tiles share drawing and click geometry."""
    tiles = []
    dots = []
    if w < 3 or h < 3:
        return h, tiles, dots
    height = 3 if w >= 39 and h >= 10 else 1
    top = h - height
    half = w // 2
    for left, offset in ((0, -1), (w - half, 1)):
        tiles.append((left, top, half, height, (index + offset) % COUNT))
    if w >= COUNT + 1 and top >= 7:
        top -= 1
        # A gap separates tool calls from lifecycle events.
        stride = 2 if w >= 2 * COUNT else 1
        start = (w - ((COUNT - 1) * stride + 2)) // 2
        dots = [(start + stride * i + (i >= len(_TOOLS)), top, i) for i in range(COUNT)]
    return top, tiles, dots


def gallery_hits(w, h, index):
    """Map body-local cells to zero-based reference entries."""
    _, tiles, dots = _layout(w, h, index)
    hits = {(x, y): i for x, y, i in dots}
    for left, top, width, height, i in tiles:
        for y in range(top, top + height):
            for x in range(left, left + width):
                hits[x, y] = i
    return hits


def _picture(put, name, x, y, width, height, phase, tone):
    def draw(col, row, text, role):
        put(x + col, y + row, text, role)

    _art(draw, "relay", width, height, 0, phase, "idle", tone, _CARDS[name][0], compact=True)


def _caption(text, width, rows):
    """Balance two lines so the last word rarely sits alone."""
    lines = _wrapped(text, width, rows)
    if len(lines) == 2 and "…" not in lines[-1]:
        breaks = (i for i, c in enumerate(text) if c == " ")
        for i in sorted(breaks, key=lambda i: abs(2 * i + 1 - len(text))):
            if text[:i].endswith((" a", " an", " the", " to", " and", " or", " with", " from")):
                continue
            if max(i, len(text) - i - 1) <= width:
                return [text[:i], text[i + 1 :]]
    return lines


def _entry(put, index, w, h, phase, example_allowed=True, explanation=""):
    name = NAMES[index]
    # At 45×10, six rows fit the large icon beside the complete definition
    # and a clearly labeled example. Smaller bodies prioritize the definition.
    min_text = 18 if h >= 8 else 24
    icon = min(2 * h + 1, 26, w - min_text - 2)
    left = icon + 2 if h >= 4 and icon >= 8 else 0
    if left:
        _picture(put, name, 0, 0, icon, h, phase, "accent")
    width = w - left
    meaning = _caption(explanation or _CARDS[name][1], width, h - 1)
    example = _caption(_SAMPLES[name], width, h)
    show = example_allowed and len(meaning) + len(example) + 2 <= h and width >= 8
    remaining = h - 1 - len(meaning) - (1 + len(example) if show else 0)
    gap = 1 if show and remaining >= 1 and h > 6 else 0
    y = (remaining - gap) // 2
    title = name.upper()
    if not left and name in _INSPECT and width >= len(title) + 2:
        title = _INSPECT[name][0] + " " + title
    put(left, y, _fit(title, width), "accent")
    count = f"{index + 1:02} / {COUNT}"
    if width >= len(title) + len(count) + 2:
        put(w - len(count), y, count, "dim")
    for line in meaning:
        y += 1
        put(left, y, line, "ink")
    if show:
        y += 1 + gap
        put(left, y, "EXAMPLE", "peer")
        if width > 8:
            put(left + 8, y, "─" * (width - 8), "dim")
        for line in example:
            y += 1
            put(left, y, line, "ink")


def gallery(put, index, w, h, phase, label="", detail="", explanation=""):
    """Draw one reference entry and its neighbors. Pass zero phase for stills."""
    if w <= 0 or h <= 0:
        return
    index %= COUNT
    body, tiles, dots = _layout(w, h, index)
    if detail and body >= 3:
        # Use the full card width for a page or filename. Keep the same hit map.
        lines = target_lines(detail, w, 2 if body >= 6 else 1)
        rows = 1 + len(lines)
        _entry(put, index, w, body - rows, phase, example_allowed=False, explanation=explanation)
        put(0, body - rows, _fit(label.upper(), w), "peer")
        if w > len(label) + 2:
            put(len(label) + 1, body - rows, "─" * (w - len(label) - 1), "dim")
        for i, line in enumerate(lines):
            put(0, body - len(lines) + i, line, "accent")
    else:
        _entry(put, index, w, body, phase)
    if dots:
        margin = dots[0][0] - 1
        if margin > 0:
            put(0, body, "─" * margin, "dim")
            put(w - margin, body, "─" * margin, "dim")
        for x, y, target in dots:
            if target == index:
                put(x, y, "●", "accent")
            else:
                put(x, y, "·", "dim")
    for x, y, width, height, target in tiles:
        name = NAMES[target]
        room = width - (7 if height == 3 else 2)
        label = _SHORT.get(name, name) if len(name) > room else name
        label = _fit(label, room) if room > 0 else ""
        if height == 3:
            icon = 6
            _picture(put, name, x if not x else w - icon, y, icon, 3, 0, "peer")
            hint = "Next →" if x else "← Previous"
            put(w - icon - 1 - len(hint) if x else icon + 1, y, hint, "dim")
            put(w - icon - 1 - len(label) if x else icon + 1, y + 1, label, "peer")
        else:
            text = (label + " →").lstrip() if x else ("← " + label).rstrip()
            put(w - len(text) if x else 0, y, text, "peer")


def _dimensions(w, h):
    cols = max(1, min(8, w // 11))
    rows = max(1, min(4, h // (4 if h < 10 else 5)))
    return cols, rows


def page_step(w, h):
    """Number of entries on a full page at the given body size."""
    cols, rows = _dimensions(w, h)
    return min(COUNT, cols * rows)


def _tiles(w, h, index):
    if w < 1 or h < 1:
        return
    cols, rows = _dimensions(w, h)
    step = page_step(w, h)
    first = index % COUNT // step * step
    count = min(COUNT - first, step)
    # Give a short final page the whole body, with the same reading order.
    rows = (count + cols - 1) // cols
    for i in range(count):
        row, col = divmod(i, cols)
        across = min(cols, count - row * cols)
        x, y = w * col // across, h * row // rows
        yield x, y, w * (col + 1) // across - x, h * (row + 1) // rows - y, first + i


def grid_hits(w, h, index):
    """Resolve a click anywhere on a tile, including its label and margins."""
    return {
        (x, y): target
        for left, top, width, height, target in _tiles(w, h, index)
        for y in range(top, top + height)
        for x in range(left, left + width)
    }


def grid(put, index, w, h, phase):
    """Draw a page of miniature illustrations, with corners on the selection."""
    for x, y, width, height, target in _tiles(w, h, index):
        name = NAMES[target]
        selected = target == index % COUNT
        tone = "accent" if selected else "peer"
        size = min(width - 2, 2 * (height - 1), 22)
        if size >= 4:
            _picture(put, name, x + 1, y, width - 2, height - 1, phase, tone)
            if selected:
                for row, pair in ((y, "╭╮"), (y + height - 2, "╰╯")):
                    put(x, row, pair[0], "accent")
                    put(x + width - 1, row, pair[1], "accent")
        label = _SHORT.get(name, name) if len(name) >= width else name
        label = _fit(label, width)
        put(x + (width - len(label)) // 2, y + height - 1, label, "accent" if selected else "ink")
