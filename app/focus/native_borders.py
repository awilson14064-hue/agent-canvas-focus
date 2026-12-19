"""One-cell terminal rails and connectors. The host supplies time and colors.

Each generator yields (column, row, glyph, brightness) once per painted cell.
Distances use two units per row to keep motion even in a tall terminal font.
"""

from math import cos, pi

if __package__:
    from .preferences import STYLES as STYLES
else:
    from preferences import STYLES as STYLES

# Horizontal, vertical, clockwise corners from upper left, then junctions.
_LINES = {
    "relay": "─│┌┐┘└├┤┬┴┼",
    "orbit": "═║╔╗╝╚╠╣╦╩╬",
    "thread": "─│╭╮╯╰├┤┬┴┼",
    "phi": "─│╔╗╝╚├┤┬┴┼",
}
# Travel speed, nominal pulse spacing, approximate branching point, source.
_PROFILES = {
    "relay": (12, 38, 0.32, "◆"),
    "orbit": (9, 52, 0.50, "◎"),
    "thread": (6, 34, 0.40, "○"),
    "phi": (8, 55, 0.382, "◇"),
}


def _pulse(style, distance, period, phase, vertical):
    """Cosine falloff with a longer trailing edge. Phase is never frame-counted."""
    speed = _PROFILES[style][0]
    delta = (distance - phase * speed + period / 2) % period - period / 2
    if style == "orbit":
        # Two beads travel as a pair, the second following closely.
        delta = min((delta, delta + period * 0.13), key=abs)
    radius = 1 if vertical else 0.5
    if -radius <= delta < radius:
        return 3
    reach = min(period * 0.42, 8 if delta < 0 else 3)
    if abs(delta) >= reach:
        return 0
    return round(1 + cos(pi * delta / reach))


def _rail(style, vertical, step, glow):
    """Keep highlights on the rail itself, including in monochrome terminals."""
    if style == "relay":
        if glow == 3:
            return "◆"
        if glow >= 2 or step % 17 in (0, 1):
            return "━┃"[vertical]
    elif style == "orbit":
        if glow == 3:
            return "◎"
        if glow == 2 and step == 3:
            return "○"
    elif style == "thread":
        if glow == 3:
            return "●"
        if not glow:
            return "╌╎"[vertical]
    elif style == "phi":
        if glow == 3:
            return "◆"
        # Repeat four Fibonacci spans (3 + 5 + 8 + 13) from each corner.
        if step % 29 in (0, 3, 8, 16):
            return "◇"
        if glow == 2:
            return "═║"[vertical]
    return _LINES[style][vertical]


def _perimeter(w, h):
    # Clockwise around the rectangle, never visiting a corner twice.
    for x in range(w + 1):
        yield x, 0, x
    for y in range(1, h + 1):
        yield w, y, w + 2 * y
    if h:
        for x in range(w - 1, -1, -1):
            yield x, h, 2 * w + 2 * h - x
    if w:
        for y in range(h - 1, 0, -1):
            yield 0, y, 2 * w + 4 * h - 2 * y


def border(style, width, height, phase, still=False):
    """Paint only the outer perimeter. Static mode retains landmarks and nodes."""
    if width < 1 or height < 1:
        return
    w, h = width - 1, height - 1
    lines = _LINES[style]
    corners = (
        {(0, 0): lines[2], (w, 0): lines[3], (w, h): lines[4], (0, h): lines[5]} if w and h else {}
    )
    # Fit an integer number of pulses, avoiding a jump at the top-left seam.
    length = max(1, 2 * w + 4 * h)
    period = length / max(1, round(length / _PROFILES[style][1]))
    for x, y, distance in _perimeter(w, h):
        vertical = not w or y not in (0, h)
        step = min(y, h - y) if vertical else min(x, w - x)
        glow = 0 if still else _pulse(style, distance, period, phase, vertical)
        if (x, y) in corners:
            yield x, y, corners[x, y], max(2, glow)
            continue
        accent = 1
        if style == "relay" and step % 17 in (0, 1):
            accent = 2
        elif style == "orbit" and step == 3:
            glow = max(2, glow)
        elif style == "thread":
            accent = 0 if step % 5 else 1
        yield x, y, _rail(style, vertical, step, glow), max(accent, glow)


def branch(style, width, height, targets, phase, still=False):
    """Draw one shared trunk with a left inlet and a right outlet per target."""
    if width < 1 or height < 1:
        return
    rows = sorted({y for y in targets if type(y) is int and 0 <= y < height})
    if not rows:
        return
    _, spacing, split, port = _PROFILES[style]
    mid, right = height // 2, width - 1
    spine = max(0, min(right - 1, max(1, round(right * split))))
    top, bottom = min(mid, rows[0]), max(mid, rows[-1])
    lines = _LINES[style]
    # Direction mask N=1 E=2 S=4 W=8, including the external ports.
    joints = dict(zip((10, 5, 6, 12, 9, 3, 7, 13, 14, 11, 15), lines))
    period = min(spacing, max(8, right + 2 * max(mid - top, bottom - mid) + 3))

    def paint(x, y, shape):
        distance = x + 2 * abs(y - mid)
        glow = 0 if still else _pulse(style, distance, period, phase, shape == 5)
        if x == 0 and x < spine:
            return x, y, port, max(2, glow)
        if x == right and x > spine:
            return x, y, "▸", max(2, glow)
        if shape not in (10, 5):
            return x, y, joints[shape], max(2, glow)
        char = _rail(style, shape == 5, distance, glow)
        return x, y, char, max(1, glow)

    for x in range(spine):
        yield paint(x, mid, 10)
    outlets = set(rows)
    for y in range(top, bottom + 1):
        mask = (y > top) + 2 * (y in outlets) + 4 * (y < bottom) + 8 * (y == mid)
        yield paint(spine, y, mask)
    for x in range(spine + 1, width):
        for y in rows:
            yield paint(x, y, 10)
