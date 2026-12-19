"""Local reactions and arrangements for the owned RGB background layer."""

from functools import lru_cache
from math import cos, sin, pi

import numpy as np
from PIL import Image, ImageChops

if __package__:
    from . import shell_art, wordmark
else:
    import shell_art
    import wordmark


def arrangement(image, layout, variant, phase, **options):
    """Reuse one live wordmark sample for a field of independently fading tiles."""
    if layout == "Single":
        return wordmark.composite(image, variant, phase, **options, in_place=True)
    width, height = image.size
    margin = max(32, round(min(1.32, min(width, height) / 720) * 35))
    span, depth = width - 2 * margin, height - 2 * margin
    cols = min(5, span // 162)
    if cols < 2 or depth < 158:
        return wordmark.composite(image, variant, phase, **options, in_place=True)
    pitch = span // cols
    rows = min(6, max(2, round(depth / (pitch * 0.57))))
    step = depth // rows
    # The inset here belongs only to the letter renderer. Crop it before
    # tiling so a compact panel still gets a readable silhouette.
    pad = 32
    src = Image.new("RGB", (pitch + pad * 2, step + pad * 2))
    wordmark.composite(src, variant, phase, **options, in_place=True)
    tile = src.crop((pad, pad, pitch + pad, step + pad))
    t = 0 if options["still"] else phase
    drift = layout == "Drift"
    for row in range(rows):
        for col in range(cols):
            # Opposite squares exchange light in a continuous diagonal wave.
            u = 0.5 + 0.5 * cos(0.85 * t - col * 0.52 - row * 0.71 + pi * ((col + row) % 2))
            light = 0.12 + 0.68 * u * u * (3 - 2 * u)
            x = margin + (span - pitch * cols) // 2 + pitch * col
            y = margin + (depth - step * rows) // 2 + step * row
            if drift:
                x += round(0.16 * pitch * sin(t * 0.29 + row * 1.5))
                y += round(0.14 * step * cos(t * 0.39 + col * 1.34))
            # Clip the whole moving field to the same safe region as Single.
            l, r = max(x, margin), min(x + pitch, width - margin)
            top, bottom = max(y, margin), min(y + step, height - margin)
            if r <= l or bottom <= top:
                continue
            region = image.crop((l, top, r, bottom))
            view = tile.crop((l - x, top - y, r - x, bottom - y)) if drift else tile
            image.paste(Image.blend(region, ImageChops.add(region, view), light), (l, top))
    return image


@lru_cache(maxsize=12)
def _flare(radius, color):
    rng = np.arange(-radius, radius + 1, dtype="f") / radius
    r2 = rng[:, None] ** 2 + rng**2
    light = (0.47 * np.exp(-4.7 * r2) + 0.6 * np.exp(-56 * r2)) * np.maximum(0, 1 - r2)
    return Image.fromarray(
        np.minimum(255, light[..., None] * np.array(color, dtype="f")).astype("uint8")
    )


def react(image, view, targets, phase, state, palette):
    """Pulse the route to the view that received a new observed action."""
    if not targets or not view["react"] or view["still"] or view["health"] != "connected":
        return
    roles = view.get("routes", ())
    live = [
        (idx, phase - start)
        for role, start in view.get("pulses", ())
        for idx, r in enumerate(roles)
        if role == r and idx < len(targets) and 0 <= phase - start < 1.48
    ]
    if not live:
        return
    w, h = image.size
    scale = min(1.32, max(0.62, min(w, h) / 720))
    colors = shell_art._colors(view["style"], state, palette, view["mono"])
    _, tracks = shell_art._junction(w, h, targets, scale, colors)
    gain = {"Ambient": 0.38, "Balanced": 0.78, "Busy": 1.0}[view["energy"]]
    for idx, age in live:
        path, dist, color = tracks[idx]
        u = min(1, age / 1.07)
        pos = dist[-1] * u * u * (3 - 2 * u)
        x, y = (round(float(np.interp(pos, dist, axis))) for axis in path.T)
        radius = round(scale * 15)
        flare = _flare(radius, color)
        box = (x - radius, y - radius, x + radius + 1, y + radius + 1)
        below = image.crop(box)
        intensity = gain * sin(pi * age / 1.48) ** 2
        image.paste(Image.blend(below, ImageChops.add(below, flare), intensity), box[:2])
