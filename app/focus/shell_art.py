"""Procedural Agent Canvas shell backgrounds. Time and destinations belong to the host.

Only a narrow ribbon of edge pixels is shaded per frame. All paths are generated
locally from window geometry. No artwork assets, terminal reads or transport.
"""

from functools import lru_cache
from math import isfinite, pi, sin
from numbers import Integral, Real

import numpy as np
from PIL import Image, ImageDraw

if __package__:
    from .preferences import STYLES
else:
    from preferences import STYLES

PALETTES = {
    "working": ((57, 222, 238), (144, 119, 249)),
    "waiting": ((250, 195, 97), (226, 133, 75)),
    "attention": ((255, 128, 96), (254, 200, 88)),
    "complete": ((53, 224, 161), (172, 236, 134)),
    "idle": ((112, 162, 196), (119, 121, 174)),
    "unknown": ((130, 156, 177), (153, 151, 183)),
}


# The editable accent pair follows the work state. Amber, coral and green
# stay reserved for waiting, attention and completion across all color sets.
_ACCENTS = {
    "tide": {
        "working": ((43, 230, 210), (66, 154, 252)),
        "waiting": ((255, 206, 91), (219, 159, 81)),
        "attention": ((255, 109, 97), (251, 156, 106)),
        "complete": ((59, 229, 155), (121, 239, 178)),
        "idle": ((96, 169, 187), (93, 130, 171)),
        "unknown": ((122, 160, 170), (132, 148, 174)),
    },
    "ember": {
        "working": ((255, 157, 89), (232, 100, 175)),
        "waiting": ((255, 219, 94), (251, 178, 64)),
        "attention": ((255, 87, 78), (255, 145, 88)),
        "complete": ((122, 228, 131), (178, 239, 141)),
        "idle": ((188, 144, 125), (157, 118, 151)),
        "unknown": ((165, 150, 141), (155, 141, 162)),
    },
    "iris": {
        "working": ((181, 146, 255), (250, 127, 211)),
        "waiting": ((249, 199, 113), (231, 152, 81)),
        "attention": ((255, 97, 125), (247, 141, 113)),
        "complete": ((93, 226, 164), (172, 225, 144)),
        "idle": ((150, 137, 197), (167, 122, 166)),
        "unknown": ((146, 148, 177), (161, 144, 173)),
    },
}
PALETTE_NAMES = tuple(_ACCENTS)


def _colors(style, state, palette, mono):
    """Keep the caller's clock independent of edits to the accent colors."""
    if state == "ready":
        state = "complete"
    if style not in STYLES or state not in PALETTES:
        raise ValueError("Unknown style or state")
    if palette is not None and palette not in PALETTE_NAMES:
        raise ValueError("Unknown accent palette")
    if mono:
        return ((202,) * 3, (163,) * 3)
    return PALETTES[state] if palette is None else _ACCENTS[palette][state]


# Keep the solo layout plus all three panel sizes. Companion heights can
# differ by one pixel when the desktop has an odd number of usable rows.
@lru_cache(maxsize=4)
def _geometry(width, height, mono):
    """Map four edge strips to distance along, and depth into, a rounded frame."""
    scale = min(1.32, max(0.62, min(width, height) / 720))
    band = min(round(27 * scale), min(width, height) // 3)
    r = min(36 * scale, min(width, height) / 2)
    w, h = width - 2 * r, height - 2 * r
    length = (2 * (w + h) + 2 * pi * r) / scale
    # A single sheet contains top and bottom, then the two sides transposed.
    y, x = np.mgrid[:band, : width + height - 2 * band].astype("f")
    side = x >= width
    x, y = np.where(side, y, x) + 0.5, np.where(side, x - width + band, y) + 0.5
    x = np.concatenate([x, width - x])
    y = np.concatenate([y, height - y])
    dx, dy = x - np.clip(x, r, width - r), y - np.clip(y, r, height - r)
    depth = (r - np.hypot(dx, dy)) / scale
    arc = np.arctan2(dx, -dy) % (2 * pi)
    # From the top-left tangent, clockwise. The end joins the beginning.
    along = np.select(
        [
            (dx == 0) & (dy < 0),
            (dx > 0) & (dy < 0),
            (dx > 0) & (dy == 0),
            (dx > 0) & (dy > 0),
            (dx == 0) & (dy > 0),
            (dx < 0) & (dy > 0),
            (dx < 0) & (dy == 0),
        ],
        [x - r, w, w + y - r, w + h, w + h + width - r - x, 2 * w + h, 2 * w + h + height - r - y],
        default=2 * w + 2 * h,
    )
    distance = (along + r * arc) / scale
    # Subpixel sampling keeps narrow curves continuous around the corners.
    count = max(8, round(length * 3))
    index = np.rint(distance * (count / length)).astype(np.intp) % count
    s = np.arange(count, dtype="f") * (length / count)
    field = Image.new("RGB", (width, height), (8, 8, 8) if mono else (3, 8, 17))
    draw = ImageDraw.Draw(field)
    step = round(24 * scale)
    for yy in range(height // 2 % step, height, step):
        draw.point(
            [(xx, yy) for xx in range(width // 2 % step, width, step)],
            fill=(13, 13, 13) if mono else (9, 16, 25),
        )
    falloff = np.clip((27 - depth) / 6, 0, 1) * np.clip((depth + 4) / 5, 0, 1)
    halo = (_light((depth - 8) / 9), _light((depth - 11) / 11))
    return field, scale, band, length, s, index, _units(depth), falloff, halo


def _light(x):
    """A soft halo with a sharp core, in units of the local radius."""
    return 1 / (1 + x * x)


_ENERGY = {"Ambient": (0.38, 0.56), "Balanced": (1.0, 1.0), "Busy": (1.32, 1.23)}
_RATE = {"working": 1.0, "waiting": 0.76, "attention": 1.1, "complete": 0.52,
         "idle": 0.44, "unknown": 0.35}


def _motion(phase, still, state, energy):
    if not isinstance(energy, str) or energy not in _ENERGY:
        raise ValueError("Unknown energy setting")
    if state == "ready":
        state = "complete"
    speed, gain = _ENERGY[energy]
    return (0.0 if still else float(phase) * speed * _RATE[state]), gain


def _signals(s, length, t):
    """Two independent swells follow the closed loop, including the corners."""
    def pulse(spacing, speed, offset, rate):
        # Antipodal tracks share the same passing head, letting the inset
        # reuse two strips without desynchronizing the opposite two sides.
        period = length / max(2, 2 * round(length / (2 * spacing)))
        x = (s - speed * t + offset) / period
        x = (x - np.rint(x)) * period
        # The crest rises quickly, then leaves a longer, gently fading wake.
        wake = _light(x / np.where(x > 0, np.float32(11), np.float32(58)))
        wake *= 1 - np.minimum(1, (x * (2 / period)) ** 2)
        head = _light(x / 3.6)
        wave = np.sin(s * (2 * pi * max(1, round(length / (spacing * 1.8))) / length)
                      - rate * t + spacing * 0.15)
        bloom = 0.93 + 0.17 * wave + 0.065 * sin(rate * 1.79 * t + spacing)
        return (0.76 * head + 0.63 * wake) * bloom, wave

    p, left = pulse(417, 91, 21, 0.86)
    q, right = pulse(589, 58, 202 + 7.5 * sin(0.65 * t), 0.57)
    return p, q, left, right


def _units(distance):
    return np.rint(distance * 128).astype(np.int16)


@lru_cache(maxsize=24)
def _profile(width, offset=0):
    """Sample a narrow line and its penumbra to 1/128 px. Negative deltas
    index the second half of the table. The gutter spans less than 64 units.
    """
    x = np.arange(-8192, 8192, dtype="f") / 128 - offset
    values = 0.76 * _light(x / width) ** 2 + 0.24 * _light(x / (width * 4))
    return np.roll(values, 8192)


@lru_cache(maxsize=4)
def _relay_tracks(width, height, mono):
    # Relay lanes are stationary. Cache only geometry, never phase or ink.
    _, _, _, length, s, ix, z, _, _ = _geometry(width, height, mono)
    pitch = length / max(1, round(length / 178))
    x = abs(s % pitch - pitch / 2)
    d = z - _units(5 + np.clip(32 - x, 0, 6))[ix]
    via = _light((x - 54) / 1.7)[ix] * _light((z.astype("f") / 128 - 15) / 1.7)
    a = _rail(z, 0.48, 2.1) * 0.20 + via * 0.94
    b = _rail(z, 0.69, 15) * (0.37 * (x < 54)[ix]).astype("f")
    b += _rail(z, 0.60, 19) * (0.24 * (x < 36)[ix]).astype("f")
    b += _rail(z, 1.9, 8.4) * (0.26 * ((x > 61) & (x < 77))[ix]).astype("f")
    return a, b, _rail(d, 0.91), _rail(d, 0.78, 4)


def _rail(delta, width, offset=0):
    return _profile(width, offset).take(delta, mode="wrap")


# The complete sequence repeats an integer number of times around the window.
# Keep pin locations invariant as the two triangular leaves open and close.
_PHI_WIDTHS = np.array([5, 8, 13, 21, 34, 55, 89], dtype="f")
_PHI_PINS = np.r_[np.float32(0), np.cumsum(_PHI_WIDTHS)]
_GOLDEN_ANGLE = pi * (3 - 5 ** 0.5)


def _phi_fold(distance, length, t):
    """Return half the diamond height and the distance to its nearest hinge."""
    span = _PHI_PINS[-1]
    repeats = max(1, round(length / float(span)))
    scale = repeats * float(span) / length
    x = (distance * scale) % span
    index = np.searchsorted(_PHI_PINS[1:-1], x, side="right")
    width = _PHI_WIDTHS[index]
    local = x - _PHI_PINS[index]
    nearest = np.minimum(local, width - local)
    # Stagger the folds by the golden angle. Advance along the perimeter too,
    # so a complete block never snaps shut in unison with its neighbours.
    phase = (distance - local / scale) * (2 * pi * max(1, round(repeats / 5)) / length)
    opening = 0.64 + 0.36 * np.cos(phase + index.astype("f") * _GOLDEN_ANGLE - t * 0.84)
    rise = np.minimum(9.25, width * 0.38) * (2 * nearest / width) * opening
    return rise, nearest / scale


def _ribbon(style, t, length, s, ix, z, falloff, halo, colors, base, gain, geometry):
    def wave(size, shift):
        return np.sin(s * (2 * pi * max(1, round(length / size)) / length) + shift)

    def expand(profile):
        return profile.take(ix, mode="clip")

    p, q, left, right = _signals(s, length, t)
    pins = None
    if style == "phi":
        rise, nearest = _phi_fold(s, length, t)
        center = z - _units(11.5)
        offset = expand(_units(rise))
        a = _rail(center + offset, 0.89) * expand(0.46 + 0.64 * p)
        b = _rail(center - offset, 1.04) * expand(0.42 + 0.66 * q)
        # The folded brace is a smaller, inverted pair of facets inside each leaf.
        brace = expand(_units(rise * 0.382))
        a += _rail(center - brace, 0.56) * expand(0.14 + 0.21 * q)
        b += _rail(center + brace, 0.56) * expand(0.12 + 0.19 * p)
        pins = _rail(center, 1.32) * expand(_light(nearest / 1.55)) * falloff
    elif style == "relay":
        # Chamfered circuit lanes. A soft glimmer picks out each passing via.
        fixed_a, fixed_b, lane, trace = _relay_tracks(*geometry)
        a = lane * expand(0.34 + 0.73 * p + 0.04 * left)
        a += fixed_a * (0.88 + 0.09 * sin(0.97 * t))
        b = trace * expand(0.26 + 0.71 * q + 0.04 * right)
        b += fixed_b * (0.94 + 0.09 * sin(0.63 * t + 1.4))
    elif style == "orbit":
        # Satellites share each crest's displacement but swell independently.
        front = 10 + 5.3 * wave(294, -0.68 * t) + 1.5 * wave(137, 0.39 * t)
        back = 11 - 6.4 * wave(371, -0.51 * t + 0.7)
        d = z - expand(_units(front))
        a = _rail(d, 1.15) * expand(0.41 + 0.61 * p + 0.04 * left)
        a += _rail(d, 0.60, 3) * expand(0.13 + 0.37 * np.roll(p, -43))
        a += _rail(d, 2.8) * expand(0.46 * np.maximum(0, p - 0.66))
        d = z - expand(_units(back))
        b = _rail(d, 1.49) * expand(0.38 + 0.62 * q + 0.05 * right)
        b += _rail(d, 0.6, -2.8) * 0.22 + _rail(z, 0.42, 2) * 0.15
    else:
        # Alternating passes over and under the other two fibers.
        angle = (2 * pi * max(1, round(length / 211)) / length) * s - 0.68 * t
        a = np.zeros_like(falloff)
        b = np.zeros_like(falloff)
        for k, tint in enumerate((0.95, 0.06, 0.54)):
            turn = angle + k * (2 * pi / 3)
            front = 0.5 + 0.5 * np.cos(turn)
            d = z - expand(_units(10.6 + 9.25 * np.sin(turn)))
            power = 0.16 + 0.41 * front + (0.26 + 0.4 * front) * (tint * p + (1 - tint) * q)
            fiber = _rail(d, 0.97) * expand(power)
            fiber += _rail(d, 0.50, 2.25) * expand(0.06 + 0.19 * front)
            a += tint * fiber
            b += (1 - tint) * fiber

    # Broad pools of light between the two rails. The hues never cross-fade
    # to white, so the state palette remains visible under the moving cores.
    a += expand(0.052 + 0.027 * left + (0.090 + 0.032 * sin(1.32 * t)) * p) * halo[0]
    b += expand(0.054 + 0.029 * right + (0.084 + 0.037 * sin(0.89 * t + 2)) * q) * halo[1]
    a *= falloff
    b *= falloff
    rgb = np.empty(z.shape + (3,), dtype=np.uint8)
    for i in range(3):
        ink = a * (gain * colors[0][i]) + b * (gain * colors[1][i])
        if pins is not None:
            gold = 202 if geometry[2] else (253, 192, 80)[i]
            ink += pins * (gain * gold * 0.82)
        rgb[..., i] = np.minimum(255, base[i] + ink)
    return Image.fromarray(rgb)


@lru_cache(maxsize=4)
def _junction(width, height, targets, scale, colors):
    """Fan out from a common node in the right gutter, with independent paths."""
    tracks = []
    mid = height * 0.5
    size = min(width, round(34 * scale))
    x0 = size - 25 * scale
    ink, alt = colors
    # Only this narrow strip is supersampled.
    zoom = 3
    image = Image.new("RGBA", (size * zoom, height * zoom))
    draw = ImageDraw.Draw(image)

    def line(points, color, weight):
        draw.line(
            [(round(x * zoom), round(y * zoom)) for x, y in points],
            fill=color,
            width=max(1, round(weight * scale * zoom)),
            joint="curve",
        )

    def dot(x, y, radius, color):
        r = radius * scale * zoom
        draw.ellipse((x * zoom - r, y * zoom - r, x * zoom + r, y * zoom + r), color)

    for i, fraction in enumerate(targets):
        y1 = min(height - 1, fraction * height)
        sign = 1 if y1 > mid else -1
        bend = min(12 * scale, abs(y1 - mid) * 0.35)
        # Two tangent bends connect a long trunk and a short horizontal outlet.
        points = [
            (x0 + 5 * scale * (1 - (1 - u) ** 2), mid + sign * bend * u * u)
            for u in (n / 10 for n in range(11))
        ]
        points += [
            (x0 + (5 + 10 * u * u) * scale, y1 - sign * bend * (1 - u) ** 2)
            for u in (n / 10 for n in range(11))
        ]
        points.append((size, y1))
        color = alt if i % 2 else ink
        line(points, (4, 9, 16, 235), 5)
        line(points, color + (196,), 1.55)
        path = np.array(points)
        path[:, 0] += width - size
        dist = np.r_[0.0, np.hypot(*np.diff(path, axis=0).T).cumsum()]
        tracks.append((path, dist, color))
        dot(size - 4 * scale, y1, 4, (5, 10, 17))
        dot(size - 4 * scale, y1, 2.6, color)
    dot(x0, mid, 5.6, ink)
    dot(x0, mid, 4.2, (4, 9, 16))
    dot(x0, mid, 2.2, ink)
    if colors[0][0] == colors[0][1] == colors[0][2]:
        image = image.convert("LA").convert("RGBA")
    image = image.resize((size, height), Image.Resampling.LANCZOS)
    return image, tracks


def _branch_phase(t, index, distance, scale):
    # Each outlet has its own current. Ease the leading and trailing fades
    # through zero before wrapping from the outlet to the shared node.
    period = distance + 32 * scale
    head = ((t * (78 - 5 * (index % 4)) + 3.8 * sin(0.93 * t + index)) * scale
            + (index * 0.382) * period) % period
    strength = max(0., min(1., head / (9 * scale), (distance + 22 * scale - head) / (22 * scale)))
    return head, strength * strength * (3 - 2 * strength)


def _branch_colors(colors, gain):
    if gain == 1:
        return colors
    return tuple(tuple(min(255, round(ch * gain)) for ch in col) for col in colors)


def _glint(frame, x, y, scale, color, strength):
    """Fractional positioning keeps the small traveling core smooth at low speed."""
    radius = round(9 * scale)
    samples = np.arange(-radius, radius + 1, dtype="f") + 0.5
    cx, cy = round(x), round(y)
    u = ((samples + cx - x) / scale) ** 2
    v = ((samples + cy - y) / scale) ** 2
    d2 = v[:, None] + u
    halo = 0.48 / (1 + d2 / 7) + 0.52 / (1 + d2 / 2)
    mask = np.minimum(1., (halo * 1.45 - 0.07).clip(min=0))
    alpha = Image.fromarray((255 * strength * mask).astype("uint8"))
    core = (1 / (1 + d2 / 1.8) ** 2)[..., None]
    rgb = np.asarray(color, dtype="f")
    spot = Image.fromarray((rgb + core * (246 - rgb)).astype("uint8"))
    frame.paste(spot, (cx - radius, cy - radius), alpha)


def _branches(frame, targets, scale, colors, t, gain):
    # Cache the antialiased forks. Only small glints need fresh samples.
    colors = _branch_colors(colors, gain)
    image, tracks = _junction(frame.width, frame.height, targets, scale, colors)
    frame.paste(image, (frame.width - image.width, 0), image)
    draw = ImageDraw.Draw(frame, "RGBA")
    for index, (path, dist, color) in enumerate(tracks):
        head, strength = _branch_phase(t, index, dist[-1], scale)
        if not strength:
            continue
        # Arc-length interpolation gives equal speed on short and long arms.
        sample = np.clip(head - np.linspace(16 * scale, 0, 6), 0, dist[-1])
        curve = list(zip(*(np.interp(sample, dist, col) for col in path.T)))
        for i, (p, q) in enumerate(zip(curve, curve[1:])):
            draw.line((p, q), fill=color + (round(31 * strength * (i + 1)),), width=max(1, round(2 * scale)))
        x, y = curve[-1]
        strength *= min(gain, 1) * (0.92 + 0.08 * sin(2.2 * t + index))
        _glint(frame, x, y, scale, color, strength)


def render(
    style,
    width,
    height,
    phase,
    state="working",
    still=False,
    mono=False,
    targets=(),
    *,
    palette=None,
    energy="Balanced",
):
    """Return a fresh RGB image. Phase is elapsed seconds, targets are y fractions."""
    colors = _colors(style, state, palette, mono)
    if (
        any(
            not isinstance(n, Integral) or isinstance(n, bool) or not 1 <= n <= 8192
            for n in (width, height)
        )
        or width * height > 16_777_216
    ):
        raise ValueError("Invalid background dimensions")
    if not isinstance(phase, Real) or not isfinite(phase):
        raise ValueError("Expected a finite phase")
    rows = set()
    for i, fraction in enumerate(targets):
        if (
            i >= 16
            or isinstance(fraction, bool)
            or not isinstance(fraction, Real)
            or not 0 <= fraction <= 1
        ):
            raise ValueError("Expected at most sixteen target fractions in [0, 1]")
        rows.add(float(fraction))
    width, height = int(width), int(height)
    t, gain = _motion(phase, still, state, energy)
    if min(width, height) < 32:
        return Image.new("RGB", (width, height), (8, 8, 8) if mono else (3, 8, 17))
    geometry = width, height, bool(mono)
    field, scale, band, length, s, ix, z, falloff, halo = _geometry(*geometry)
    base = (8, 8, 8) if mono else (3, 8, 17)
    sheet = _ribbon(style, t, length, s, ix, z, falloff, halo, colors, base, gain, geometry)
    result = field.copy()
    # Undo the half-turn used to pack the bottom and right strips.
    for i in (0, 1):
        top = sheet.crop((0, i * band, width, (i + 1) * band))
        side = sheet.crop((width, i * band, sheet.width, (i + 1) * band))
        side = side.transpose(Image.Transpose.TRANSVERSE if i else Image.Transpose.TRANSPOSE)
        if i:
            top = top.transpose(Image.Transpose.ROTATE_180)
        result.paste(top, (0, height - band if i else 0))
        result.paste(side, (width - band if i else 0, band))
    if rows:
        _branches(result, tuple(sorted(rows)), scale, colors, t, gain)
    return result


def _check_image(image):
    if not isinstance(image, Image.Image):
        raise TypeError("Expected a PIL image")
    w, h = image.size
    if min(w, h) < 1 or max(w, h) > 8192 or w * h > 16_777_216:
        raise ValueError("Invalid image dimensions")


@lru_cache(maxsize=8)
def _edge_samples(width, height):
    """Project the square outer edge onto the same curved clock as the rails."""
    scale = min(1.32, max(0.62, min(width, height) / 720))
    r = min(36 * scale, min(width, height) / 2)
    w, h = width - 2 * r, height - 2 * r
    length = (2 * (w + h) + 2 * pi * r) / scale

    def edge(n):
        d = np.arange(n, dtype="f") + 0.5 - r
        projection = np.clip(d, 0, n - 2 * r)
        return projection + r * np.arctan2(d - projection, max(0.5, r - 0.5))

    top = edge(width) / scale
    right = (w + pi * r / 2 + edge(height)) / scale
    return length, np.concatenate((top, right, top[::-1] + length / 2, right[::-1] + length / 2))


def _surface(image, in_place):
    if image.mode != "RGB":
        return image.convert("RGB")
    return image if in_place else image.copy()


def draw_outer(
    image, style, phase, state="working", still=False, mono=False, targets=(), *,
    palette=None, energy="Balanced", in_place=False,
):
    """Light the full-bleed keyline. An owned RGB surface can opt into in-place drawing.

    Use the same phase, style and state passed to render(). Only the outermost
    three pixels can change, including the intersections with the right outlets.
    """
    from PIL import ImageChops

    _check_image(image)
    colors = _colors(style, state, palette, mono)
    if not isinstance(phase, Real) or not isfinite(phase):
        raise ValueError("Expected a finite phase")
    rows = set()
    for i, y in enumerate(targets):
        if i >= 16 or isinstance(y, bool) or not isinstance(y, Real) or not 0 <= y <= 1:
            raise ValueError("Expected at most sixteen target fractions in [0, 1]")
        rows.add(float(y))

    width, height = image.size
    t, gain = _motion(phase, still, state, energy)
    length, s = _edge_samples(width, height)
    p, q, left, right = _signals(s, length, t)
    p = p * 0.58 + 0.027 * left
    q = q * 0.48 + 0.027 * right
    weight = {"relay": 0.38, "orbit": 0.32, "thread": 0.28, "phi": 0.35}[style]
    breath = weight + 0.035 * sin(0.92 * t)
    mix = 0.5 + 0.36 * np.sin((2 * pi * max(1, round(length / 720)) / length) * s - 0.38 * t)
    a, b = np.array(colors, dtype="f")
    key = (breath * mix + p)[:, None] * a + (breath * (1 - mix) + q)[:, None] * b
    if style == "phi":
        _, nearest = _phi_fold(s, length, t)
        key += (0.23 * _light(nearest / 1.6))[:, None] * a
    elif style == "relay":
        pitch = length / max(1, round(length / 178))
        key += (0.13 * _light((abs(s % pitch - pitch / 2) - 54) / 2))[:, None] * a
    elif style == "orbit":
        sweep = np.sin(2 * pi * max(1, round(length / 294)) * s / length - 0.68 * t)
        key += (0.19 * _light(7 * (1 + sweep)))[:, None] * a
    else:
        # The same three strands graze the keyline on alternating sweeps.
        angle = 2 * pi * max(1, round(length / 211)) * s / length - 0.68 * t
        for k, tint in enumerate((0.95, 0.06, 0.54)):
            gap = 1 + np.sin(angle + k * (2 * pi / 3))
            key += (0.24 * _light(9 * gap))[:, None] * (tint * a + (1 - tint) * b)
    thickness = min(3, width, height)
    falloff = np.array([1, 0.50, 0.19][:thickness], dtype="f")
    strip = key[None, :, :] * (gain * falloff[:, None, None])
    # The port brightens exactly as its own branch pulse arrives.
    if rows:
        scale = min(1.32, max(0.62, min(width, height) / 720))
        _, tracks = _junction(width, height, tuple(sorted(rows)), scale, _branch_colors(colors, gain))
    for i, y in enumerate(sorted(rows)):
        end = tracks[i][1][-1]
        head, lit = _branch_phase(t, i, end, scale)
        arrive = lit * _light((end - head) / (13 * scale))
        row = min(height - 1, round(y * height))
        lo, hi = max(0, row - 8), min(height, row + 9)
        strength = _light((np.arange(lo, hi) - row) / 2.5)
        port = np.asarray(colors[i % 2]) * strength[:, None]
        strip[:, width + lo : width + hi] += port[None, :, :] * (gain * (0.74 + 0.42 * arrive))

    result = _surface(image, in_place)
    line = Image.fromarray(np.minimum(255, strip).astype("uint8"))
    offset = 0
    for index, size in enumerate((width, height, width, height)):
        part = line.crop((offset, 0, offset + size, thickness))
        offset += size
        if index in (1, 2):
            part = part.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        if index in (1, 3):
            part = part.transpose(Image.Transpose.TRANSPOSE)
        x = width - thickness if index == 1 else 0
        y = height - thickness if index == 2 else 0
        below = result.crop((x, y, x + part.width, y + part.height))
        result.paste(ImageChops.lighter(below, part), (x, y))
    return result


@lru_cache(maxsize=3)
def _field_mask(size, opacity):
    """Feather inside the text field, keeping both rails and branches clear."""
    w, h = size
    scale = min(1.32, max(0.62, min(w, h) / 720))
    margin = round(35 * scale)
    fade = min(round(34 * scale), min(w, h) // 2 - margin)
    mask = Image.new("L", size)
    draw = ImageDraw.Draw(mask)
    for i in range(fade):
        gap = margin + i
        u = (i + 1) / fade
        draw.rectangle(
            (gap, gap, w - 1 - gap, h - 1 - gap), fill=round(opacity * u * u * (3 - 2 * u))
        )
    return mask


def composite_field(image, artwork, dim=0.82, mono=False):
    """Center-crop PIL artwork behind the text field, preserving transparency.

    The default shows at most 18% of the artwork. dim=1 hides it. This function
    never opens a path, mutates either input, or adds an outer line by itself.
    """
    from PIL import ImageChops, ImageOps

    _check_image(image)
    _check_image(artwork)
    if isinstance(dim, bool) or not isinstance(dim, Real) or not 0 <= dim <= 1:
        raise ValueError("Expected a dimming fraction in [0, 1]")
    result = image.copy() if image.mode == "RGB" else image.convert("RGB")
    if dim == 1:
        return result
    alpha = "A" in artwork.getbands() or "transparency" in artwork.info
    mode = "RGBA" if alpha else "RGB"
    layer = artwork if artwork.mode == mode else artwork.convert(mode)
    if layer.size != result.size:
        layer = ImageOps.fit(layer, result.size, method=Image.Resampling.BILINEAR)
    mask = _field_mask(result.size, round(255 * (1 - dim)))
    if alpha:
        mask = ImageChops.multiply(mask, layer.getchannel("A"))
    result.paste(layer.convert("L") if mono else layer, (0, 0), mask)
    return result


@lru_cache(maxsize=8)
def _field_grid(length, depth, scale, offset):
    """Reuse the horizontal and vertical sampling grids for each window."""
    x = np.linspace(0, length / scale, length // 3, dtype="f")[None, :]
    z = np.linspace(0, 1, depth // 2, dtype="f")[:, None]
    side = np.clip(np.minimum(x, length / scale - x) / (depth / scale), 0, 1)
    fade = side * np.minimum(1, 18 * z) * (1 - z) ** 1.35
    return x + offset, z, fade


@lru_cache(maxsize=8)
def _return_lanes(length, depth, scale, offset):
    """Only the light moves on the inset relay paths."""
    s, z, _ = _field_grid(length, depth, scale, offset)
    gap = abs(s % 312 - 156)
    lane = 0.14 + np.clip((gap - 66) / 110, 0, 0.31)
    primary = _light((z - lane) * 76)
    via = _light((z - 0.62) * 28) * _light((gap - 50) / 3.5)
    secondary = _light((z - lane - 0.065) * 95) * 0.27
    secondary += _light((z - 0.62) * 74) * 0.58 * (gap < 50)
    return primary, via, secondary


def field(
    image, style, phase, state="working", still=False, mono=False, strength=1.0, *,
    palette=None, energy="Balanced", in_place=False,
):
    """Add a low-contrast continuation of the edge motif, leaving the center clear.

    Strength ranges from 0 (no effect) to 2. Work is limited to two compact
    strips and their rotated counterparts. Pass in_place=True on owned RGB frames.
    """
    from PIL import ImageChops

    _check_image(image)
    colors = _colors(style, state, palette, mono)
    if not isinstance(phase, Real) or not isfinite(phase):
        raise ValueError("Expected a finite phase")
    if not isinstance(strength, Real) or not 0 <= strength <= 2:
        raise ValueError("Expected a field strength between 0 and 2")
    t, gain = _motion(phase, still, state, energy)
    result = _surface(image, in_place)
    w, h = image.size
    scale = min(1.32, max(0.62, min(w, h) / 720))
    margin = round(35 * scale)
    depth = min(round(112 * scale), min(w, h) // 4 - margin)
    if not strength or depth < 8:
        return result
    loop, _ = _edge_samples(w, h)
    tangent = margin / scale - 36

    def strip(length, offset):
        # The outer rails retain full resolution. Low-frequency interior curves
        # sample a 3 × 2 pixel grid and fade before crossing the reading area.
        s, z, fade = _field_grid(length, depth, scale, offset)
        p, q, left, right = _signals(s, loop, t)
        if style == "phi":
            # Six intersecting circles around each hub. Rigid spacing keeps
            # neighbouring blooms linked as their petals expand and rotate.
            x = s % 144 - 72
            y = (z - 0.36) * (depth / scale)
            radius = 18 + 4 * np.sin((s - x) * (2 * pi / (144 * 5)) - 0.61 * t)
            radial = np.hypot(x, y)
            a = _light((radial - radius) / 1.9) * 0.51
            b = _light((radial - 2 * radius) / 1.9) * 0.42
            for i in range(6):
                angle = i * pi / 3 + t * 0.12
                arc = np.hypot(x - radius * sin(angle), y - radius * sin(angle + pi / 2))
                a += _light((arc - radius) / 1.55) * 0.29
            b += _light(y / 1.9) * 0.24
        elif style == "relay":
            lane, via, secondary = _return_lanes(length, depth, scale, offset)
            a = lane * (0.39 + 0.22 * p) + via
            b = secondary.copy()
        elif style == "orbit":
            lane = 0.24 + 0.18 * np.sin(s * 0.012 - 0.48 * t) + 0.13 * np.sin(s * 0.024 - 0.27 * t)
            a = _light((z - lane) * 24) * 0.31 + _light((z - lane) * 8) * 0.16
            b = _light((z - 0.35 + 0.26 * np.sin(s * 0.018 - 0.36 * t)) * 34) * 0.36
            b += _light((z - lane - 0.095) * 51) * 0.28
        else:
            angle = 2 * pi * s / 422 - 0.68 * t
            a, b = 0, 0
            for k, tint in enumerate((0.95, 0.06, 0.54)):
                turn = angle + k * (2 * pi / 3)
                fiber = _light((z - 0.31 - 0.265 * np.sin(turn)) * 60)
                fiber *= 0.44 + 0.21 * np.cos(turn)
                a += fiber * tint
                b += fiber * (1 - tint)
        a *= 1 + 0.16 * left + 0.25 * p
        b *= 1 + 0.16 * right + 0.28 * q
        a += 0.092 * p * _light((z - 0.19) * 6)
        b += 0.085 * q * _light((z - 0.25) * 5)
        ink = np.empty((depth // 2, length // 3, 3), dtype="uint8")
        base = (8, 8, 8) if mono else (3, 8, 17)
        opacity = fade * (0.24 * strength * gain)
        for i in range(3):
            glow = a * colors[0][i] + b * colors[1][i]
            ink[..., i] = base[i] + np.minimum(32, glow * opacity)
        return Image.fromarray(ink).resize((length, depth), Image.Resampling.BILINEAR)

    def add(layer, x, y):
        below = result.crop((x, y, x + layer.width, y + layer.height))
        result.paste(ImageChops.lighter(below, layer), (x, y))

    top = strip(w - 2 * margin, tangent)
    right = strip(h - 2 * margin, w / scale - 72 + 18 * pi + tangent)
    right = right.transpose(Image.Transpose.ROTATE_270)
    add(top, margin, margin)
    add(top.transpose(Image.Transpose.ROTATE_180), margin, h - margin - depth)
    add(right, w - margin - depth, margin)
    add(right.transpose(Image.Transpose.ROTATE_180), margin, margin)
    return result
