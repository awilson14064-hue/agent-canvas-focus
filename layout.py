"""Deterministic layouts for independent director and agent terminal windows.

All rectangles are outer window rectangles in desktop pixels. The caller passes
IDs in presentation order, with the director first. No desktop state is read or
changed here.
"""
from __future__ import annotations

import math
from collections.abc import Iterable, Sequence

Rect = tuple[int, int, int, int]
MIN_WIDTH = 320
MIN_HEIGHT = 180
MAX_WINDOWS = 9


def _rect(value: Sequence[int], name: str) -> Rect:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence) or len(value) != 4:
        raise ValueError(f"{name} must contain x, y, width and height")
    if any(type(v) is not int for v in value):
        raise ValueError(f"{name} coordinates and dimensions must be integers")
    x, y, width, height = value
    if width <= 0 or height <= 0:
        raise ValueError(f"{name} dimensions must be positive")
    return x, y, width, height


def _segments(total: int, count: int, gap: int, minimum: int) -> list[int]:
    remaining = total - (count - 1) * gap
    if remaining < count * minimum:
        raise ValueError("The workarea is too small for this many terminal windows")
    base, extra = divmod(remaining, count)
    return [base + (index < extra) for index in range(count)]


def layout(workarea: Sequence[int], ids: Iterable[str], gap: int = 12) -> dict[str, Rect]:
    """Fit one director and up to eight agents without overlapping windows.

    ``gap`` is both the outside margin and the space between windows. The
    director gets approximately 62% of the horizontal space for one or two
    agents, 58% for three, and 50% for four or more. Larger clusters use two
    agent columns; an odd final agent spans the last row. Width preferences
    yield to the minimum terminal size of 320 x 180 pixels.

    Invalid IDs, dimensions, or a workarea that cannot fit the requested count
    raise ValueError. The supplied order and coordinates are preserved.
    """
    x, y, width, height = _rect(workarea, "workarea")
    if type(gap) is not int or gap < 0:
        raise ValueError("gap must be a non-negative integer")
    if isinstance(ids, (str, bytes)):
        raise ValueError("ids must be an iterable of individual window IDs")
    try:
        names = list(ids)
    except TypeError as exc:
        raise ValueError("ids must be an iterable of window IDs") from exc
    if not 1 <= len(names) <= MAX_WINDOWS:
        raise ValueError(f"A cluster needs between 1 and {MAX_WINDOWS} windows")
    if any(not isinstance(name, str) or not name.strip() for name in names):
        raise ValueError("Window IDs must be non-empty strings")
    if len(set(names)) != len(names):
        raise ValueError("Window IDs must be unique")

    x += gap
    y += gap
    width -= 2 * gap
    height -= 2 * gap
    if width < MIN_WIDTH or height < MIN_HEIGHT:
        raise ValueError("The workarea is too small for a terminal window")
    if len(names) == 1:
        return {names[0]: (x, y, width, height)}

    agents = len(names) - 1
    columns = 1 if agents <= 3 else 2
    rows = agents if columns == 1 else math.ceil(agents / columns)
    row_heights = _segments(height, rows, gap, MIN_HEIGHT)
    min_right = MIN_WIDTH * columns + gap * (columns - 1)
    split_width = width - gap
    if split_width < MIN_WIDTH + min_right:
        raise ValueError("The workarea is too narrow for this terminal cluster")
    fraction = 0.62 if agents <= 2 else 0.58 if agents == 3 else 0.50
    director_width = min(max(round(split_width * fraction), MIN_WIDTH), split_width - min_right)
    right_width = split_width - director_width
    right_x = x + director_width + gap
    column_widths = _segments(right_width, columns, gap, MIN_WIDTH)
    result = {names[0]: (x, y, director_width, height)}

    index = 1
    row_y = y
    for row_height in row_heights:
        remaining = len(names) - index
        # The last agent in an odd group has a useful full-width terminal.
        widths = [right_width] if columns == 2 and remaining == 1 else column_widths
        column_x = right_x
        for column_width in widths:
            result[names[index]] = (column_x, row_y, column_width, row_height)
            index += 1
            column_x += column_width + gap
        row_y += row_height + gap
    return result


def interpolate_rect(start: Sequence[int], target: Sequence[int], t: float) -> Rect:
    """Smoothstep between two rectangles, clamping finite ``t`` to 0..1.

    Each rectangle remains positive and its endpoints are exact. Interpolating
    several windows independently does not guarantee non-overlap during a
    topology change; the final ``layout`` rectangles do provide that guarantee.
    """
    first = _rect(start, "start")
    last = _rect(target, "target")
    if isinstance(t, bool) or not isinstance(t, (int, float)) or not math.isfinite(t):
        raise ValueError("t must be a finite number")
    amount = min(1.0, max(0.0, float(t)))
    eased = amount * amount * (3.0 - 2.0 * amount)
    return tuple(round(a + (b - a) * eased) for a, b in zip(first, last))
