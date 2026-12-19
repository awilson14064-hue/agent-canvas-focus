"""Original veRn lettering and low-luminance motion for native shell backgrounds."""

from functools import lru_cache
from math import cos, isfinite, pi, sin, tau

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

if __package__:
    from .shell_art import _colors
else:
    from shell_art import _colors


VARIANTS = ("Beam", "Halo", "Matrix", "Turn", "Checkers", "Tide", "Tilt")
_PERIODS = {"Checkers": 8.0, "Tide": 12.0, "Tilt": 10.0}

# Hand-drawn on a 334 x 100 grid. Six coordinates indicate cubic handles
# and endpoint. The last two paths are the counters inside the e and R.
_PATHS = (
    ((0, 27), (22, 27), (42, 79), (62, 27), (83, 27), (53, 100), (31, 100)),
    (
        (158, 69),
        (103, 69),
        (106, 87, 128, 91, 141, 76),
        (156, 84),
        (137, 115, 82, 105, 82, 64),
        (82, 13, 162, 10, 158, 69),
    ),
    (
        (170, 0),
        (212, 0),
        (257, 0, 260, 51, 230, 62),
        (255, 100),
        (230, 100),
        (208, 66),
        (192, 66),
        (192, 100),
        (170, 100),
    ),
    (
        (263, 27),
        (282, 27),
        (282, 36),
        (297, 17, 334, 22, 334, 54),
        (334, 100),
        (313, 100),
        (313, 59),
        (313, 36, 284, 38, 284, 59),
        (284, 100),
        (263, 100),
    ),
    ((103, 56), (107, 36, 135, 36, 138, 56)),
    ((192, 19), (211, 19), (234, 19, 234, 48, 211, 48), (192, 48)),
)


def _curve(path):
    x, y = path[0]
    yield x, y
    for segment in path[1:]:
        if len(segment) == 2:
            yield segment
        else:
            a, b, c, d, e, f = segment
            for i in range(1, 33):
                t = i / 32
                u = 1 - t
                yield (
                    u**3 * x + 3 * u * u * t * a + 3 * u * t * t * c + t**3 * e,
                    u**3 * y + 3 * u * u * t * b + 3 * u * t * t * d + t**3 * f,
                )
        x, y = segment[-2:]


@lru_cache(maxsize=6)
def _letters(w, h):
    """Antialias the custom paths once per viewport."""
    fill = Image.new("L", (3 * w, 3 * h))
    line = Image.new("L", fill.size)
    solid, edge = ImageDraw.Draw(fill), ImageDraw.Draw(line)
    scale = 3 * w * 0.82 / 334
    for i, path in enumerate(_PATHS):
        points = [
            (round(1.5 * w + (x - 167) * scale), round(1.5 * h + (y - 50) * scale))
            for x, y in _curve(path)
        ]
        solid.polygon(points, 255 if i < 4 else 0)
        edge.line(points + [points[0]], 255, max(3, round(scale * 0.97)), joint="curve")
    fill = fill.resize((w, h), Image.Resampling.LANCZOS)
    line = line.resize((w, h), Image.Resampling.LANCZOS)
    blur = line.filter(ImageFilter.GaussianBlur(max(1.0, w / 160)))
    return fill, line, blur


def _bands(w, h, values, slope=0):
    row = Image.fromarray(np.clip(values, 0, 255).astype("uint8")[None, :])
    if not slope:
        return row.resize((w, h), Image.Resampling.NEAREST)
    return row.transform((w, h), Image.Transform.AFFINE, (1, slope, -slope * h / 2, 0, 0, 0.5))


@lru_cache(maxsize=4)
def _beam_relief(w, h):
    fill, edge, glow = _letters(w, h)
    return fill, ImageChops.add(edge, glow, scale=3)


def _beam(w, h, t):
    fill, relief = _beam_relief(w, h)
    x = np.arange(w, dtype="f") / w
    head = (t * 0.21 + 0.25) % 1.36 - 0.18
    d = x - head
    light = 101 + 25 * np.sin(11 * x - t * 1.29) + 63 * np.exp(-((d / 0.075) ** 2))
    light += 96 * np.exp(-((d / 0.008) ** 2)) + 38 * np.exp(-(((d + 0.032) / 0.006) ** 2))
    ink = ImageChops.multiply(fill, _bands(w, h, light, 0.24))
    ink = ImageChops.add(ink, relief)
    # Narrow diffraction rays leave the diagonal sweep at the letter edges.
    rays = Image.new("L", (w, h))
    draw = ImageDraw.Draw(rays)
    for i in range(25):
        u = (i * 0.618 + t * (0.083 + 0.005 * (i % 4))) % 1
        x0 = round((0.04 + 0.92 * u) * w)
        y = round(h * (0.2 + 0.61 * ((i * 0.3571) % 1)))
        length = int(w * (0.018 + 0.064 * (i % 6) / 5))
        power = int((22 + 34 * (i % 4 == 0)) * sin(pi * u) ** 2)
        draw.line((x0 - length, y, x0, y), power, 1)
        draw.point((x0, y), 2 * power)
    for row in (0.29, 0.48, 0.72):
        x0 = round(head * w - (row - 0.5) * h * 0.24)
        y = round(h * row)
        if 0 < x0 < w and fill.getpixel((x0, y)) > 140:
            for i in range(8):
                r = round(w * 0.13 * (1 - i / 8) ** 2)
                draw.line((x0 - r, y, x0 + r, y), 24 + i * 21)
            draw.line((x0, y - 3, x0, y + 3), 150)
    return ImageChops.add(ink, rays)


@lru_cache(maxsize=4)
def _halo_layers(w, h):
    """Cache fixed contour, occlusion and orbit samples, never the frame clock."""
    fill, line, glow = _letters(w, h)
    relief = ImageChops.add(glow, fill.point(lambda v: v * 0.09))
    occlusion = ImageChops.invert(fill).resize((2 * w, 2 * h), Image.Resampling.NEAREST)
    angle = np.linspace(0, tau, 241)
    depth = np.sin(angle)
    orbits = []
    for i in range(3):
        x = np.cos(angle) * (0.474 - i * 0.019)
        projected_x = w + 2 * w * x * (1 + 0.044 * depth)
        orbits.append((projected_x.tolist(), x * 0.51))
    return line, relief, occlusion, depth, orbits


def _halo(w, h, t):
    line, relief, occlusion, depth, samples = _halo_layers(w, h)
    x = np.arange(w, dtype="f") / w
    light = 183 + 61 * np.sin(x * 16 - 1.38 * t)
    ink = ImageChops.multiply(line, _bands(w, h, light))
    ink = ImageChops.add(ink, relief)
    # Draw the back and front halves separately so the letters occlude
    # receding paths. Each orbit is projected from a tilted circular plane.
    trails = Image.new("L", (w * 2, h * 2))
    draw = ImageDraw.Draw(trails)
    orbits = []
    for i, (xx, tilt) in enumerate(samples):
        spin = t * 0.34 + i * 2.094
        yy = depth * (0.245 + 0.083 * cos(spin)) + tilt * sin(spin)
        points = list(zip(xx, (h + 2 * h * yy).tolist()))
        head = (t * (0.116 + 0.012 * i) + 0.31 * i) % 1 * 240
        orbits.append((points, head))
    for rear in (True, False):
        if not rear:
            trails = ImageChops.multiply(trails, occlusion)
            draw = ImageDraw.Draw(trails)
        for points, head in orbits:
            draw.line(points[120:] if rear else points[:121], 62 if rear else 85, 2)
            for k in range(22, -1, -1):
                index = (int(head) - k) % 240
                if (index >= 120) == rear:
                    draw.line(points[index : index + 2], 78 + int(166 * (1 - k / 23) ** 2), 2)
            if (head >= 120) == rear:
                j, f = int(head), head % 1
                px, py = [x * (1 - f) + y * f for x, y in zip(points[j], points[j + 1])]
                r = max(2, w / 150)
                draw.ellipse((px - r, py - r, px + r, py + r), 248)
    # The paths already carry four subpixel coverage samples per pixel.
    return ImageChops.add(ink, trails.reduce(2))


# Four equal-pitch, nine-column glyphs. Lowercase letters use a nine-row x-height.
_BITS = (
    (0, 0, 0, 0, 0x183, 0x183, 0x183, 0x0C6, 0x0C6, 0x06C, 0x06C, 0x038, 0x038),
    (0, 0, 0, 0, 0x07C, 0x0FE, 0x183, 0x183, 0x1FF, 0x180, 0x183, 0x0FE, 0x07C),
    (0x1FC, 0x1FE, 0x183, 0x183, 0x183, 0x1FE, 0x1FC, 0x1B0, 0x198, 0x18C, 0x18C, 0x186, 0x183),
    (0, 0, 0, 0, 0x1BC, 0x1FE, 0x1C3, 0x183, 0x183, 0x183, 0x183, 0x183, 0x183),
)


@lru_cache(maxsize=4)
def _dots(w, h):
    # Each rounded square stores its logical cell index. The animated pass
    # reads just one table of intensities instead of drawing hundreds of dots.
    columns, rows = 51, 21
    pitch = w / columns
    tile = Image.new("I", (w, h))
    draw = ImageDraw.Draw(tile)
    radius = pitch * 0.39
    for y in range(rows):
        for x in range(columns):
            px = (x + 0.5) * pitch
            py = (y - rows // 2) * pitch + h / 2
            rect = (px - radius, py - radius, px + radius, py + radius)
            draw.rounded_rectangle(rect, pitch * 0.13, 1 + y * columns + x)
    return np.asarray(tile)


def _matrix(w, h, t):
    # Animate brightness on the logical grid before expanding its pixels.
    columns, rows = 51, 21
    yy, xx = np.mgrid[:rows, :columns]
    sweep = (t * 8.5 + 8) % 65 - 6
    delta = xx - sweep
    noise = (xx * 97 + yy * 43 + xx * yy * 11) % 59
    veil = np.exp(-(((delta - 1) / 3.2) ** 2))
    value = (noise % 7 == 1) * (9 + 8 * np.sin(yy * 0.91 - t * 2.3))
    value += veil * (noise % 4 == 0) * 90
    for i, glyph in enumerate(_BITS):
        start = i * 11 + 4
        block = np.s_[4:17, start : start + 9]
        bits = (np.array(glyph)[:, None] >> np.arange(8, -1, -1)) & 1
        level = 172 + 27 * np.sin(0.43 * xx[block] - t) + 65 * np.exp(-((delta[block] / 1.35) ** 2))
        value[block] += bits * level * (1 - 0.58 * veil[block] * (noise[block] % 5 == 1))
    levels = np.zeros(value.size + 1, dtype="uint8")
    levels[1:] = np.where(value > 4, np.minimum(255, np.rint(value)), 0).ravel()
    return Image.fromarray(levels[_dots(w, h)])


@lru_cache(maxsize=4)
def _checker_grid(w, h):
    """Each cell has a fixed diagonal delay and a soft square aperture."""
    nx, ny = 30, 15
    y, x = np.mgrid[:ny, :nx]
    parity = (x + y) % 2
    delays = 0.205 * x + 0.16 * y + 0.72 * parity
    # A single byte per pixel identifies its distance from the tile edge.
    u = (np.arange(w, dtype="f") + 0.5) * nx / w
    v = (np.arange(h, dtype="f") + 0.5) * ny / h
    radius = np.maximum(abs(u % 1 - 0.5), abs(v[:, None] % 1 - 0.5))
    aperture = Image.fromarray((radius * 440).astype("uint8"))
    return delays, parity, aperture


def _checkers(w, h, t):
    """A wave of opening tiles moves between alternating checkerboard ranks."""
    fill, edge, _ = _letters(w, h)
    delay, parity, aperture = _checker_grid(w, h)
    phase = t * tau / _PERIODS["Checkers"]
    opening = 0.5 + 0.5 * np.cos(delay - phase)
    eased = opening * opening * (3 - 2 * opening)
    radius = (69 + 186 * eased).astype("uint8")
    tiles = Image.fromarray(radius).resize((w, h), Image.Resampling.NEAREST)
    windows = ImageChops.subtract(tiles, aperture, scale=0.22)
    light = (118 + 54 * (1 - parity) + 56 * opening).astype("uint8")
    colors = Image.fromarray(light).resize((w, h), Image.Resampling.NEAREST)
    # Keep a dim silhouette visible between bright tiles even at minimum size.
    checks = ImageChops.multiply(windows, colors)
    ink = ImageChops.multiply(fill, ImageChops.add(checks, fill, scale=1.25, offset=-155))
    return ImageChops.add(ink, edge.point(lambda p: p * 0.3))


@lru_cache(maxsize=4)
def _tide_grid(w, h):
    """Keep the full-size letter edges, sample only the broad moving light."""
    x = np.linspace(-1, 1, max(2, w // 3), dtype="f")[None, :]
    y = np.linspace(-1, 1, max(2, h // 3), dtype="f")[:, None]
    return x, y


def _tide(w, h, t):
    fill, line, glow = _letters(w, h)
    x, y = _tide_grid(w, h)
    a = t * tau / _PERIODS["Tide"]
    # A slow waterline lifts across the silhouettes. A second swell, moving
    # against the first, refracts the thin highlight and its softer reflection.
    level = 0.14 * np.sin(5 * x - 2 * a) + 0.24 * cos(a)
    swell = 0.075 * np.sin(11 * x + a + 2 * np.sin(3 * x - 2 * a))
    d = y - level - swell
    ripple = np.sin(x * 12 - a * 3 + y * 6 + 0.9 * np.sin(7 * x + a))
    wet = 0.5 + 0.5 * np.tanh(d * 9)
    shine = 90 / (1 + (d * 29) ** 2) + 42 / (1 + ((d - 0.09) * 53) ** 2)
    value = 47 + (110 + 31 * ripple) * wet + shine
    light = Image.fromarray(np.clip(value, 0, 255).astype("uint8"))
    ink = ImageChops.multiply(fill, light.resize((w, h), Image.Resampling.BILINEAR))
    # Thin, fading ripples continue across the spaces between letters.
    crest = 77 / (1 + (d * 52) ** 2) + 28 / (1 + ((d - 0.09) * 38) ** 2)
    crest *= np.clip((0.95 - np.abs(x)) * 5, 0, 1)
    wake = Image.fromarray(crest.astype("uint8")).resize((w, h), Image.Resampling.BILINEAR)
    rim = ImageChops.add(line, glow, scale=3.5)
    return ImageChops.add(ImageChops.add(ink, wake), rim)


# Extrude the same closed outlines as Beam. The two caps are parallel,
# and each wall is a vertical plane through one segment of the outline.
_EYE = 570.0
_HALF_DEPTH = 12.0


def _turn_angle(t):
    # A positive angular velocity everywhere, lingering at the front.
    phase = tau * (t % 10) / 10
    return phase - 0.83 * sin(phase)


def _partition(edges):
    """Split intersecting wall spans once for exact far-to-near painter order."""
    if not edges:
        return None
    pivot = edges.pop(len(edges) // 2)
    x, y, _, _, nx, ny = pivot
    back, front = [], []
    for edge in edges:
        x0, y0, x1, y1, a, b = edge
        d0 = nx * (x0 - x) + ny * (y0 - y)
        d1 = nx * (x1 - x) + ny * (y1 - y)
        if max(d0, d1) <= 1e-7:
            back.append(edge)
        elif min(d0, d1) >= -1e-7:
            front.append(edge)
        else:
            u = d0 / (d0 - d1)
            px, py = x0 + u * (x1 - x0), y0 + u * (y1 - y0)
            (back if d0 < 0 else front).append((x0, y0, px, py, a, b))
            (front if d0 < 0 else back).append((px, py, x1, y1, a, b))
    return pivot, _partition(back), _partition(front)


@lru_cache(maxsize=1)
def _solid():
    outlines = []
    walls = []
    for i, path in enumerate(_PATHS):
        ring = [(x - 167, y - 50) for x, y in _curve(path)]
        outlines.append(ring)
        pairs = list(zip(ring, ring[1:] + ring[:1]))
        area = sum(x * v - y * u for (x, y), (u, v) in pairs)
        # Counter walls point inward, toward the openings of e and R.
        sign = (1 if area > 0 else -1) * (1 if i < 4 else -1)
        for (x, y), (u, v) in pairs:
            dx, dy = u - x, v - y
            length = (dx * dx + dy * dy) ** 0.5
            if length > 1e-7:
                walls.append((x, y, u, v, sign * dy / length, -sign * dx / length))
    return outlines, _partition(walls)


def _visible_walls(tree, eye_x, eye_y=0.0):
    """Visit exposed planes back-to-front without a recursive drawing closure."""
    stack = [tree]
    while stack:
        node = stack.pop()
        if node is None:
            continue
        if len(node) == 6:
            yield node
            continue
        wall, back, front = node
        x, y, _, _, nx, ny = wall
        if (eye_x - x) * nx + (eye_y - y) * ny > 0:
            stack.extend((front, wall, back))
        else:
            stack.extend((back, front))


def _turn(w, h, t):
    return _project_solid(w, h, t, _turn_angle(t))


def _tilt_pose(t):
    a = tau * t / _PERIODS["Tilt"]
    yaw = 0.53 * sin(a + 0.35)
    pitch = 0.42 * cos(2 * a - 0.24) + 0.08 * sin(a)
    roll = 0.095 * sin(a - 0.35) - 0.035 * sin(2 * a)
    return yaw, pitch, roll


def _tilt(w, h, t):
    return _project_solid(w, h, t, *_tilt_pose(t))


def _project_solid(w, h, t, theta, pitch=0.0, roll=0.0):
    """Rotate the extruded outlines in 3D, then project onto the image plane."""
    c, s = cos(theta), sin(theta)
    cp, sp = cos(pitch), sin(pitch)
    cr, sr = cos(roll), sin(roll)
    # Transform the camera and directional light back into the object's frame.
    eye_x, eye_y, eye_z = -_EYE * s, _EYE * c * sp, _EYE * c * cp
    lx = -0.44 * cr - 0.72 * sr
    ly = 0.44 * sr - 0.72 * cr
    light_x = lx * c - 0.33 * s
    light_y = sp * (lx * s + 0.33 * c) + ly * cp
    outlines, tree = _solid()
    surface = Image.new("L", (w * 2, h * 2))
    draw = ImageDraw.Draw(surface)
    focal = w * 2 * 0.805 * _EYE / 334

    def project(x, y, z):
        if pitch or roll:
            y, z = y * cp - z * sp, y * sp + z * cp
        scale = focal / (_EYE + x * s - z * c)
        x = x * c + z * s
        if roll:
            x, y = x * cr - y * sr, x * sr + y * cr
        return round(w + x * scale), round(h + y * scale)

    for x, y, u, v, nx, ny in _visible_walls(tree, eye_x, eye_y):
        a, b = project(x, y, -_HALF_DEPTH), project(u, v, -_HALF_DEPTH)
        d, e = project(x, y, _HALF_DEPTH), project(u, v, _HALF_DEPTH)
        # Diffuse light on the curved walls and a bevel on each rim.
        shine = max(0.0, nx * light_x + ny * light_y)
        level = round(52 + 81 * shine + 22 * abs(nx * s))
        draw.polygon((a, b, e, d), level)
        draw.line((a, b), min(245, level + 60), 2)
        draw.line((d, e), min(255, level + 91), 2)

    # A visible cap is always the nearest intersection on its ray. A mask
    # preserves walls seen through its counters. Between cap planes the
    # camera sees walls only, including at the exact edge-on angle.
    if abs(eye_z) > _HALF_DEPTH:
        z = _HALF_DEPTH if eye_z > 0 else -_HALF_DEPTH
        mask = Image.new("L", surface.size)
        painter = ImageDraw.Draw(mask)
        caps = [[project(x, y, z) for x, y in ring] for ring in outlines]
        for i, polygon in enumerate(caps):
            painter.polygon(polygon, 255 if i < 4 else 0)
        x = np.linspace(0, 1, w * 2, dtype="f")
        glint = np.exp(-(((x - 0.5 - 0.44 * sin(t * tau / 5)) / 0.042) ** 2))
        intensity = 114 + 63 * abs(c) + 54 * glint + 17 * np.cos(x * 8 - theta)
        if eye_z < 0:
            intensity *= 0.64
        # The projected cap shrinks to a sliver near an edge-on view.
        # Shade just its visible bounds in the original screen coordinates.
        bounds = mask.getbbox()
        if bounds:
            left, top, right, bottom = bounds
            row = Image.fromarray(np.clip(intensity, 0, 255).astype("uint8")[None, :])
            face = row.transform(
                (right - left, bottom - top),
                Image.Transform.AFFINE,
                (1, 0.14, left + 0.14 * (top - h), 0, 0, 0.5),
            )
            surface.paste(face, (left, top), mask.crop(bounds))
        for polygon in caps:
            draw.line(polygon + polygon[:1], 240 if eye_z > 0 else 172, 2)
    # Four samples per output pixel. Use the integer reduction path instead
    # of a second full-frame filter over the already supersampled geometry.
    return surface.reduce(2)


def composite(
    image,
    variant,
    phase,
    state="working",
    still=False,
    mono=False,
    strength=1.0,
    palette=None,
    detail="Smooth",
    *,
    in_place=False,
):
    """Return a fresh RGB frame, or paint an owned RGB frame when opted in."""
    if variant not in VARIANTS:
        raise ValueError("Unknown wordmark variant")
    if not isfinite(phase) or not 0 <= strength <= 2:
        raise ValueError("Expected a finite phase and strength between 0 and 2")
    colors = _colors("relay", state, palette, mono)
    if in_place and image.mode != "RGB":
        raise ValueError("In-place compositing requires an RGB frame")
    result = image if in_place else image.convert("RGB")
    width, height = image.size
    inset = max(32, round(min(1.32, min(width, height) / 720) * 35))
    size = min(round(0.866 * width), width - 2 * inset, 2 * (height - 2 * inset))
    if not strength or size < 96:
        return result
    t = 0.0 if still else float(phase)
    import sys
    w = size if sys.platform=="darwin" else min(740, size)
    h = w // 2
    scenes = {
        "Beam": _beam, "Halo": _halo, "Matrix": _matrix, "Turn": _turn,
        "Checkers": _checkers, "Tide": _tide, "Tilt": _tilt,
    }
    # Local loops must never reset a separate glyph animation clock.
    detail_time = t
    if variant in _PERIODS:
        t %= _PERIODS[variant]
    ink = scenes[variant](w, h, t)
    if detail != "Smooth":
        if __package__:
            from .glyphs import encode
        else:
            from glyphs import encode
        ink = encode(ink, detail, detail_time)
    # Resample only the single-channel light, then tint just its footprint.
    # Keep sampling positions continuous across changes in the projected bounds.
    if size != w:
        ink = ink.resize((size, size // 2), Image.Resampling.BILINEAR)
    bounds = ink.getbbox()
    if bounds is None:
        return result
    left, top, right, bottom = bounds
    ink = ink.crop(bounds)
    # Color break in the gap between ve and Rn, with a little reflected light.
    x = np.arange(left, right, dtype="f") / size
    split = np.clip((x - 0.481) / 0.023, 0, 1)
    if variant == "Turn":
        # The color divide follows the rotating face and reverses on its back.
        angle = _turn_angle(t)
        c = cos(angle)
        edge = sin(angle) * (_HALF_DEPTH * 0.805 / 334) * (1 if c >= 0 else -1)
        split = np.clip(0.5 + (x - 0.5 - edge) * c / (0.018 * c * c + 0.0008), 0, 1)
        t = tau * (t % 10) / 10
    elif variant in _PERIODS:
        if variant == "Tilt":
            yaw, pitch, _ = _tilt_pose(t)
            offset = sin(yaw) * cos(pitch) * (_HALF_DEPTH * 0.805 / 334)
            split = np.clip((x - 0.466 - offset) / 0.053, 0, 1)
        t = tau * t / _PERIODS[variant]
    blend = 0.05 + 0.89 * split + 0.045 * np.sin(12 * x - t)
    a, b = np.array(colors, dtype="f")
    row = (1 - blend[:, None]) * a + blend[:, None] * b
    row *= min(0.46, 0.37 * strength)
    dye = Image.fromarray(row.astype("uint8")[None, :, :]).resize(ink.size, Image.Resampling.NEAREST)
    light = ImageChops.multiply(dye, ink.convert("RGB"))
    x0, y0 = (width - size) // 2, (height - size // 2) // 2
    region = result.crop((x0 + left, y0 + top, x0 + right, y0 + bottom))
    result.paste(ImageChops.add(region, light), (x0 + left, y0 + top))
    return result
