"""One traveling light. Each surface samples the same route in elapsed seconds."""

from functools import lru_cache
from math import cos, pi, sin

import numpy as np
from PIL import Image, ImageChops, ImageDraw

if __package__:
    from . import shell_art
else:
    import shell_art


MODES = ("Off", "Circuit", "Comet", "Ripple")
_LAP, _ARM, _CROSS, _SIDE = 2.35, 0.32, 0.062, 1.14
_TAIL = 0.285
_GAIN = {"Ambient": 0.49, "Balanced": 0.86, "Busy": 1.0}
_COUNT = 32


@lru_cache(maxsize=5)
def _schedule(routes):
    # Segment durations are shared even when three windows render at
    # different resolutions. A hidden pane costs no time on this clock.
    segments = [("main", 0.0, _LAP, "lap", 0)]
    start = _LAP
    for index, side in enumerate(routes):
        for role, duration, part in (
            ("main", _ARM, "out"),
            (side, _CROSS, "enter"),
            (side, _SIDE, "lap"),
            (side, _CROSS, "exit"),
            ("main", _ARM, "back"),
        ):
            segments.append((role, start, duration, part, index))
            start += duration
    # Keep the incoming tail continuous through the wrap to phase zero.
    role, _, duration, part, index = segments[-1]
    segments.insert(0, (role, -duration, duration, part, index))
    return segments, start


def visiting(phase, routes):
    """Return the side that needs its own frame, counting the fading tail."""
    segments, period = _schedule(tuple(routes))
    t = phase % period
    for role, start, duration, _, _ in segments:
        if role != "main" and start <= t < start + duration + _TAIL:
            return role
    return None


@lru_cache(maxsize=8)
def _circuit(width, height, scale, role):
    """Arc length, positions and inward normals on the rounded inset rail."""
    inset = 10 * scale
    radius = min(36 * scale, min(width, height) * 0.45)
    mid = height * 0.5
    path = [(width - inset, mid, -1, 0)]
    for n, (cx, cy) in enumerate(
        (
            (width - radius, radius),
            (radius, radius),
            (radius, height - radius),
            (width - radius, height - radius),
        )
    ):
        for j in range(13):
            angle = (n + j / 12) * pi / 2
            dx, dy = cos(angle), -sin(angle)
            path.append((cx + (radius - inset) * dx, cy + (radius - inset) * dy, -dx, -dy))
    path.append(path[0])
    x, y, nx, ny = np.array(path).T
    # Measure on the same virtual perimeter as shell_art, before insetting.
    steps = np.hypot(np.diff(x - inset * nx), np.diff(y - inset * ny))
    distance = np.r_[0, steps.cumsum()]
    if role != "main":
        x, nx = width - x, -nx
    if role == "progress":
        y, ny = height - y, -ny
    return distance, x, y, nx, ny


def _braid(lag, travel, drift, gap):
    """Ease between a broad crossing and paired loops along the same wake."""
    u = lag / _TAIL
    mix = 0.5 - 0.5 * cos(0.83 * travel)
    turns = 1.75 + 1.5 * mix
    weave = np.sin((2 * pi * turns) * u - 0.91 * travel)
    # Follow the second rail partway. Stay inside the original gutter even
    # on Thread's widest sweeps, and gather both strands at the moving tip.
    offset = 0.32 * gap + 8.5 * weave
    offset = np.clip(drift + offset, -9.0, 11.0) - drift
    return offset * (1 - (1 - u) ** 10) * (1 - u * u)


def _positions(size, scale, role, part, index, u, style, phase, targets, colors, lag, travel):
    width, height = size
    if part in ("out", "back"):
        # Follow the exact antialiased branch from the existing common node.
        _, tracks = shell_art._junction(width, height, targets, scale, colors)
        path, dist, _ = tracks[index]
        s = dist[-1] * (u if part == "out" else 1 - u)
        x, y = (np.interp(s, dist, axis) for axis in path.T)
        return x, y, None
    if part in ("enter", "exit"):
        x = 25 * scale * (u if part == "enter" else 1 - u)
        return x, np.full_like(x, height / 2), None

    distance, x, y, nx, ny = _circuit(width, height, scale, role)
    s = u * distance[-1]
    x, y, nx, ny = (np.interp(s, distance, axis) for axis in (x, y, nx, ny))
    # Smoothly dock at the same node as the outgoing arm (25 units in).
    dock = np.clip(np.minimum(s, distance[-1] - s) / (70 * scale), 0, 1)
    dock = dock * dock * (3 - 2 * dock)
    if not targets:
        dock = 1.0
    # Mirror the actual rail equations, including the reversal of Progress.
    r = 36 * scale
    length = (2 * (width + height - 4 * r) + 2 * pi * r) / scale
    gate = (width - 3 * r + pi * r / 2 + height / 2) / scale
    track = gate + (u if role == "progress" else -u) * length

    def angle(period):
        return track * (2 * pi * max(1, round(length / period)) / length)

    if style == "relay":
        pitch = length / max(1, round(length / 178))
        drift = np.clip(32 - abs(track % pitch - pitch / 2), 0, 6) - 5
        gap = 4
    elif style == "phi":
        rise, _ = shell_art._phi_fold(track, length, phase)
        drift, gap = 1.5 - rise, 2 * rise
    elif style == "orbit":
        drift = 5.3 * np.sin(angle(294) - 0.68 * phase) + 1.5 * np.sin(angle(137) + 0.39 * phase)
        gap = 1 - 6.4 * np.sin(angle(371) - 0.51 * phase + 0.7) - drift
    else:
        turn = angle(211) - 0.68 * phase
        drift = 0.6 + 9.25 * np.sin(turn)
        gap = 0.6 + 9.25 * np.sin(turn + 2 * pi / 3) - drift
    depth = (15 + dock * (drift - 15)) * scale
    other = _braid(lag, travel, drift, gap) * scale * dock
    return x + nx * depth, y + ny * depth, (nx * other, ny * other)


def _circuit_gain(u):
    """Match the three soft pulses in the OpenGL and Metal working light."""
    def smooth(t):
        t = min(1.0, max(0.0, t))
        return t * t * (3 - 2 * t)

    head = 1 - smooth((u - 0.14) / 0.19)
    echo = 1 - smooth(abs(u - 0.465) / 0.14)
    tail = 1 - smooth(abs(u - 0.76) / 0.125)
    return 0.42 + 0.58 * (head + echo + tail)


@lru_cache(maxsize=64)
def _brush(mode, colors, gain, scale):
    """Sample once per look. Indices increase from hot core to fading tail."""
    primary, accent = colors
    strokes = []
    for i in range(_COUNT):
        u = i / _COUNT
        fade = (1 - u) ** 1.35
        if mode == "Circuit":
            fade *= _circuit_gain(u)
        elif mode == "Ripple":
            fade *= 0.09 + 0.91 * cos(pi * 3.2 * u) ** 8
        hue = tuple(round(a + (b - a) * u) for a, b in zip(primary, accent))
        hot = tuple(round(c + (255 - c) * 0.80 * (1 - u) ** 4) for c in hue)
        alpha = gain * fade

        def ink(rgb, intensity, diameter):
            color = tuple(min(255, round(c * alpha * intensity)) for c in rgb)
            return color, max(1, round(scale * diameter))

        strokes.append(
            (
                ink(hue, 0.24, 16 - 8 * u),
                ink(hue, 0.62, 7 - 4 * u),
                ink(hot, 1.20, 3 - 2 * u),
                ink(accent, 0.93, 2.6),
            )
        )
    return strokes


@lru_cache(maxsize=64)
def _flare(radius, color, gain, ring):
    x = np.arange(-radius, radius + 1, dtype="f") / radius
    r = np.hypot(x[:, None], x)
    halo = 0.62 * np.exp(-5 * r * r) + 1.1 * np.exp(-62 * r * r)
    if ring:
        halo += 0.70 * np.exp(-(((r - 0.66) / 0.085) ** 2))
    ink = np.array(color, dtype="f") * 0.72 + 70
    return Image.fromarray(np.minimum(255, halo[..., None] * gain * ink).astype("uint8"))


def _light(image, x, y, radius, color, gain, ring):
    patch = _flare(radius, color, gain, ring)
    left, top = round(x) - radius, round(y) - radius
    old = image.crop((left, top, left + patch.width, top + patch.height))
    image.paste(ImageChops.add(old, patch), (left, top))


def draw(
    image,
    style,
    phase,
    state,
    *,
    mode,
    energy,
    role,
    routes,
    targets,
    mono,
    palette,
    still,
    rail_phase=None,
):
    """Add one pass to an owned RGB surface, after companion mirroring.

    Phase clocks the traveler and its wake. The optional rail_phase follows
    the underlying border independently, without changing the handoff times.
    """
    if state != "working" or still or mode == "Off" or min(image.size) < 64:
        return image
    if mode not in MODES or image.mode != "RGB":
        raise ValueError("Expected an RGB image and a supported chase mode")
    routes = tuple(routes)
    if role != "main" and role != visiting(phase, routes):
        return image
    segments, period = _schedule(routes)
    scale = min(1.32, max(0.62, min(image.size) / 720))
    gain = _GAIN[energy]
    colors = shell_art._colors(style, state, palette, mono)
    branch = shell_art._branch_colors(colors, shell_art._motion(1, False, state, energy)[1])
    brush = _brush(mode, colors, gain, scale)
    t = phase % period
    for owner, start, duration, part, index in segments:
        age = t - start
        if owner != role or age < 0 or age >= duration + _TAIL:
            continue
        if part in ("out", "back") and index >= len(targets):
            continue
        # Clip the wake at segment boundaries. The next pane can already
        # carry the head while the previous pane still holds its fading tail.
        lo, hi = max(0, age - duration), min(age, _TAIL)
        first, last = int(lo * _COUNT / _TAIL), min(_COUNT, int(hi * _COUNT / _TAIL) + 1)
        times = np.arange(first, last + 1) * (_TAIL / _COUNT)
        times[0], times[-1] = lo, hi
        x, y, twin = _positions(
            image.size,
            scale,
            role,
            part,
            index,
            (age - times) / duration,
            style,
            phase if rail_phase is None else rail_phase,
            tuple(targets),
            branch,
            times,
            phase,
        )
        # Paint additively in a small box, preserving the underlying rails.
        # Build the glow separately to avoid bright seams at segment joins.
        second = twin is not None
        margin = round(8 * scale) + 2
        xs = np.concatenate((x, x + twin[0])) if second else x
        ys = np.concatenate((y, y + twin[1])) if second else y
        left, top = int(xs.min()) - margin, int(ys.min()) - margin
        box = (left, top, int(xs.max()) + margin + 1, int(ys.max()) + margin + 1)
        old = image.crop(box)
        glow = Image.new("RGB", old.size)
        pen = ImageDraw.Draw(glow)

        def points(xs, ys):
            return list(zip((xs - left).round().tolist(), (ys - top).round().tolist()))

        primary = points(x, y)
        for layer in (0, 1, 3, 2) if second else (0, 1, 2):
            path = points(x + twin[0], y + twin[1]) if layer == 3 else primary
            # Each line retains all intermediate vertices. Group adjacent
            # samples of similar intensity to reduce Python/Pillow crossings.
            step = 2 if mode == "Comet" or layer != 2 else 1
            for sample in range(first - first % step, last, step):
                color, width = brush[sample][layer]
                i = sample - first
                pen.line(path[max(i, 0) : i + step + 1], fill=color, width=width)
        image.paste(ImageChops.add(old, glow), (left, top))
        if age < duration:
            size = {"Circuit": 12, "Comet": 19, "Ripple": 17}[mode]
            _light(image, x[0], y[0], round(size * scale), colors[0], gain, mode == "Ripple")
        if mode == "Ripple":
            for echo, radius, power in ((10, 13, 0.65), (20, 9, 0.38)):
                if first <= echo < last:
                    k = echo - first
                    _light(image, x[k], y[k], round(radius * scale), colors[1], gain * power, True)
    return image
