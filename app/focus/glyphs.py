"""Render a scene's light as terminal cells before color and text compositing.

Every output is an L mask with the same bounds as the input. Output glyphs
live in the Kitty background so they cannot change the terminal's font grid.
"""

from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont

if __package__:
    from .preferences import DETAILS
else:
    from preferences import DETAILS

_RAMPS = {"ASCII": " .:-=+*#%@", "Letters": "veRn", "Edges": "-/|\\."}
_BLOCKS = {
    "Half blocks": (1, 2),
    "Quadrants": (2, 2),
    "Sextants": (2, 3),
    "Braille": (2, 4),
    "Octants": (2, 4),
    "Sharp 32": (4, 8),
    "Fine": (2, 4),
    "Fine Sharp": (4, 8),
}


@lru_cache(maxsize=6)
def _tiles(detail):
    try:
        font = ImageFont.truetype("DejaVuSansMono.ttf", 10)
    except OSError:
        font = ImageFont.load_default()
    return glyph_tiles(detail, font)


def glyph_tiles(detail, font):
    """Rasterize a ramp with an explicit font for reproducible GPU atlases."""
    tiles = []
    for char in _RAMPS[detail]:
        tile = Image.new("L", (7, 12))
        ctx = ImageDraw.Draw(tile)
        left, top, right, bottom = ctx.textbbox((0, 0), char, font=font)
        ctx.text(((7 - right - left) // 2, (12 - bottom - top) // 2), char, fill=255, font=font)
        tiles.append(np.asarray(tile))
    return np.stack(tiles)


def _letters(mask, detail, phase):
    w, h = mask.size
    cols, rows = max(2, w // 7), max(2, h // 12)
    values = np.asarray(mask.resize((cols, rows), Image.Resampling.BOX), dtype=np.float32)
    peak = np.asarray(mask.resize((cols, rows), Image.Resampling.BILINEAR), dtype=np.float32)
    light = np.maximum(values, peak)
    tiles = _tiles(detail)
    if detail == "Letters":
        y, x = np.indices(light.shape)
        indices = (x + y + int(phase * 1.2)) % 4
    elif detail == "ASCII":
        indices = np.minimum(len(tiles) - 1, np.ceil(light * ((len(tiles) - 1) / 180))).astype(int)
    else:
        # The stroke follows the tangent to each contour.
        dy, dx = np.gradient(values)
        indices = np.rint(np.arctan2(dx, dy) * (4 / np.pi)).astype(int) % 4
        indices[np.hypot(dx, dy) < 5] = 4
    alpha = np.minimum(1, light / 94)
    letters = tiles[indices] * alpha[:, :, None, None]
    ink = letters.transpose(0, 2, 1, 3).reshape(rows * 12, cols * 7)
    return Image.fromarray(ink.astype("uint8")).resize(mask.size, Image.Resampling.NEAREST)


_Y, _X = np.mgrid[-3.5:4, -1.5:2].astype("f").reshape(2, 32, 1)


def _sharp(blocks, avg):
    """Fit an edge to each 4x8 tile. Each column is one glyph."""
    dx = (blocks * _X).mean(axis=0) / 1.25
    dy = (blocks * _Y).mean(axis=0) / 5.25
    plane = avg + dx * _X + dy * _Y
    mid = (blocks.min(axis=0) + blocks.max(axis=0)) * 0.5
    # Preserve narrow strokes and corners when a single gradient fits poorly.
    bad = np.abs(blocks - plane).mean(axis=0) > 18
    return np.where(bad, blocks >= mid, plane >= mid)


def _spread(mask):
    """A separable 3x3 maximum keeps single-pixel contours legible."""
    p = np.pad(np.asarray(mask), 1, mode="edge")
    row = np.maximum(p[:, :-2], p[:, 1:-1])
    np.maximum(row, p[:, 2:], out=row)
    result = np.maximum(row[:-2], row[1:-1])
    np.maximum(result, row[2:], out=result)
    return Image.fromarray(result)


def _cells(mask, detail):
    w, h = mask.size
    sx, sy = _BLOCKS[detail]
    width = 4 if detail.startswith("Fine") else 8
    cols, rows = max(1, w // width), max(1, h // (width * 2))
    grid = mask.resize((cols * sx, rows * sy), Image.Resampling.BOX)
    samples = np.asarray(grid, dtype=np.float32)
    # Each block glyph has foreground and background intensities. Fit them
    # independently instead of quantizing the entire animated letter.
    if detail == "Braille":
        # Stamp all five pixels of every 3x3 dot in five array passes.
        pixels = np.minimum(255, np.rint(samples * 1.8)).astype("uint8")
        pixels[samples <= 5] = 0
        dots = np.zeros((rows * 16, cols * 8), dtype="uint8")
        for dy, dx in ((0, 1), (1, 0), (1, 1), (1, 2), (2, 1)):
            dots[dy::4, dx::4] = pixels
        return Image.fromarray(dots).resize((w, h), Image.Resampling.NEAREST)
    # Arrange like positions in successive cells together, so each pass
    # works on a contiguous row instead of thousands of tiny rectangles.
    blocks = samples.reshape(rows, sy, cols, sx).transpose(1, 3, 0, 2).reshape(sy * sx, -1)
    total = blocks.sum(axis=0)
    avg = total / (sy * sx)
    if detail in ("Sharp 32", "Fine Sharp"):
        on = _sharp(blocks, avg)
    else:
        on = blocks >= avg
    n = on.sum(axis=0)
    high = (blocks * on).sum(axis=0)
    hi = high / np.maximum(n, 1)
    lo = (total - high) / np.maximum(sx * sy - n, 1)
    shades = np.minimum(255, np.stack((lo, hi)) * 1.12).astype("uint8")
    levels = np.where(on, shades[1], shades[0]).reshape(sy, sx, rows, cols)
    output = Image.fromarray(levels.transpose(2, 0, 3, 1).reshape(rows * sy, cols * sx))
    return output.resize((w, h), Image.Resampling.NEAREST)


def encode(mask, detail, phase=0.0):
    """Render without advancing or resetting the scene's animation clock."""
    if detail not in DETAILS or mask.mode != "L":
        raise ValueError("Expected a supported glyph style and a grayscale scene")
    if detail == "Smooth":
        return mask.copy()
    if detail == "Shade":
        tile = np.asarray(
            mask.resize((max(1, mask.width // 6), max(1, mask.height // 10)), Image.Resampling.BOX)
        )
        grid = np.asarray(Image.fromarray(tile).resize(mask.size, Image.Resampling.NEAREST))
        dither = np.array([[0, 128], [192, 64]], dtype="uint8")
        pattern = np.tile(dither, ((mask.height + 1) // 2, (mask.width + 1) // 2))[
            : mask.height, : mask.width
        ]
        return Image.fromarray(np.where(grid > pattern, 220, 0).astype("uint8"))
    if detail in _RAMPS:
        # A faint continuous underlay preserves thin contours between cells.
        bright = _spread(mask)
        glyphs = _letters(bright, detail, phase)
        return Image.blend(glyphs, mask, 0.08)
    return _cells(mask, detail)
