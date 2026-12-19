"""Apply the wordmark's cell renderer to the four illuminated edge ribbons."""

from math import isfinite

from PIL import Image

if __package__:
    from .glyphs import DETAILS, encode
else:
    from glyphs import DETAILS, encode


# Keep the shell's dark ground intact between glyphs. The narrow highlights
# have to light an entire cell, so amplify their local color before stamping.
_LIGHT = [max(0, min(255, 2 * (v - 9))) for v in range(256)]
_TINT = [min(255, round(v * 3.4)) for v in range(256)] * 3
_UNDER = {
    mono: [v if v <= base else base + (v - base) // 3 for base in ground for v in range(256)]
    for mono, ground in ((False, (3, 8, 17)), (True, (8, 8, 8)))
}


def apply(image, detail, phase, mono=False):
    """Style an owned RGB frame in place and return it. Freeze phase for stills."""
    if image.mode != "RGB" or detail not in DETAILS or not isfinite(phase):
        raise ValueError("Expected RGB, a known glyph style and finite phase")
    w, h = image.size
    if detail == "Smooth" or min(w, h) < 32:
        return image

    # Match shell_art's ribbon geometry and exclude draw_outer's 3px keyline.
    scale = min(1.32, max(0.62, min(w, h) / 720))
    band = min(round(27 * scale), min(w, h) // 3)
    inset = 3
    depth = band - inset
    across = w - 2 * inset
    down = h - 2 * band
    # Pack all four runs into one mask. Along the sides letters read from
    # the outside of the frame, with no changes to the text-bearing center.
    strips = (
        ((inset, inset, w - inset, band), None, None),
        ((inset, h - band, w - inset, h - inset), None, None),
        ((inset, band, band, h - band), Image.Transpose.ROTATE_270, Image.Transpose.ROTATE_90),
        (
            (w - band, band, w - inset, h - band),
            Image.Transpose.ROTATE_90,
            Image.Transpose.ROTATE_270,
        ),
    )
    gutter = 12  # keep cells from sampling the next edge's color
    sheet = Image.new("RGB", (2 * (across + down) + 3 * gutter, depth))
    x = 0
    for box, turn, _ in strips:
        run = image.crop(box)
        if turn is not None:
            run = run.transpose(turn)
        sheet.paste(run, (x, 0))
        x += run.width + gutter

    light = sheet.convert("L")
    signal = light.point(_LIGHT)
    if depth < 18 and detail in ("ASCII", "Letters"):
        # The encoder needs two rows for its gradient. Give it a spare row
        # instead of squeezing both into a short companion window's ribbon.
        padded = Image.new("L", (sheet.width, 2 * depth))
        padded.paste(signal)
        mask = encode(padded, detail, phase).crop((0, 0, sheet.width, depth))
    else:
        mask = encode(signal, detail, phase)
    if mono:
        sheet = light.convert("RGB")
    color = sheet.reduce(4).point(_TINT).resize(sheet.size, Image.Resampling.NEAREST)
    sheet = sheet.point(_UNDER[bool(mono)])
    sheet.paste(color, mask=mask)

    x = 0
    for box, _, undo in strips:
        end = x + (down if undo is not None else across)
        run = sheet.crop((x, 0, end, depth))
        if undo is not None:
            run = run.transpose(undo)
        image.paste(run, box)
        x = end + gutter
    return image
