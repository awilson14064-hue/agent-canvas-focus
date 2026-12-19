"""Build the GPU atlas from Focus's original veRn paths and glyph alphabets."""

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFont

MAC = Path(__file__).resolve().parent
sys.path.insert(0, str(MAC.parent / "app" / "focus"))
import glyphs
import wordmark


def distance(mask):
    """Euclidean distance to the nearest set pixel. No external dependencies."""
    x = np.arange(mask.shape[1], dtype=np.int32)
    left = np.maximum.accumulate(np.where(mask, x, -1024), axis=1)
    right = np.minimum.accumulate(np.where(mask, x, 1024)[:, ::-1], axis=1)[:, ::-1]
    square = np.minimum(x - left, right - x) ** 2
    best = square.copy()
    # A 512 x 256 working mask covers 407 x 204 design units.
    for step in range(1, 80):
        np.minimum(best[step:], square[:-step] + step * step, out=best[step:])
        np.minimum(best[:-step], square[step:] + step * step, out=best[:-step])
    return np.sqrt(best)


def build():
    fill, stroke, glow = wordmark._letters(2048, 1024)
    mask = np.asarray(fill.resize((512, 256), Image.Resampling.BOX)) >= 128
    sdf = distance(mask) - distance(~mask)
    # The fourth channel encodes signed distance in half design units.
    sdf = (sdf - 0.5 * np.sign(sdf)) * (334 / 0.82 / 512)
    depth = Image.fromarray(np.clip(np.rint(128 + 2 * sdf), 0, 255).astype("uint8"))
    field = np.asarray(depth.resize(fill.size, Image.Resampling.BILINEAR)).copy()
    # This small corner lies outside the extruded letter bounds.
    # Use the reference Mac font even if the host has DejaVu installed.
    font = ImageFont.load_default()
    for i, name in enumerate(("ASCII", "Letters", "Edges")):
        for j, tile in enumerate(glyphs.glyph_tiles(name, font)):
            field[i * 12 : (i + 1) * 12, j * 7 : (j + 1) * 7] = tile
    image = Image.merge("RGBA", (fill, stroke, glow, Image.fromarray(field)))
    (MAC / "Letters.rgba").write_bytes(image.tobytes())


if __name__ == "__main__":
    build()
