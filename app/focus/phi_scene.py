"""Portable Phi field, following mac/Phi.metal in centered, y-up coordinates.

Complex numbers encode planar vectors. Multiplication by 1j turns an arm
through 90 degrees. Pillow approximates shader coverage with alpha strokes.
"""

from cmath import rect
from math import cos, sin, sqrt, tau

from PIL import ImageDraw

STEP = 2.39996322973
RATIO = 1.61803398875


def mix(a, b, weight):
    return tuple(round(x + (y - x) * weight) for x, y in zip(a, b))


def smooth(x):
    x = max(0, min(1, x))
    return x * x * (3 - 2 * x)


def plates(t, origin):
    """Yield pin, tip, left and right face corners, then lighting parameters."""
    for band, count in enumerate((5, 8, 13)):
        sign = -1 if band == 1 else 1
        reach = (0.208, 0.199, 0.195)[band]
        for k in range(count):
            turn = tau * k / count
            beat = t * tau / (count + 8) + 2 * turn + origin + band * STEP
            opening = smooth((cos(beat) + 0.87) / 1.78)
            angle = turn + origin + sign * t * 0.093 * 8 / count + 0.21 * sin(beat / 2 + turn)
            arm = rect(reach, angle + sign * (0.56 - 0.68 * opening))
            pin = rect((0.315, 0.512, 0.717)[band] + 0.032 * sin(beat), angle)
            tip = pin + arm * (0.72 + 0.28 * opening)
            ridge = pin + (tip - pin) * 0.418
            lift = 1.33 - 1.16 * opening
            wing = 1j * arm * 0.59 * cos(lift)
            energy = 0.78 + 0.22 * cos(beat - 0.83)
            tint = 0.5 + 0.44 * sin(turn + band + 0.16 * t)
            yield pin, tip, ridge, wing, arm, lift, opening, energy, tint


def paint(image, t, role, colors, strength):
    """Composite onto a private RGB frame before drawing text and veRn."""
    if not strength:
        return
    draw = ImageDraw.Draw(image, "RGBA")
    radius = min(image.size) * 0.439
    cx, cy = image.width / 2, image.height / 2
    origin = STEP * ("main", "activity", "progress").index(role)
    gain = 255 * strength * (1 if role == "main" else 0.72)
    a, b = colors
    ice = mix(mix(a, b, 0.35), (255,) * 3, 0.32)

    def xy(z):
        return cx + z.real * radius, cy - z.imag * radius

    def ink(color, power):
        return (*color, min(255, round(gain * power)))

    def segment(start, end, color, power):
        draw.line((xy(start), xy(end)), ink(color, power))

    def glow(z, color, power, size):
        x, y = xy(z)
        for scale, weight in ((1, 0.08), (0.62, 0.23), (0.29, 0.69)):
            r = size * scale
            draw.ellipse((x-r, y-r, x+r, y+r), ink(color, power * weight))

    hinges = tuple(plates(t, origin))
    for pin, _, _, _, _, _, _, energy, tint in hinges:
        glow(pin, mix(a, b, tint), energy * 0.118, radius * 0.13)

    spread = 0.5 - 0.5 * cos(tau * t / 21)
    ring_radius = 0.274 - 0.028 * spread
    for ring in range(19):
        rotation = origin - 0.044 * t
        orbit = 0
        if 1 <= ring <= 6:
            orbit = 1
            rotation += (ring - 1) * tau / 6
        elif ring > 6:
            orbit = sqrt(3) if (ring - 7) % 2 else 2
            rotation += (ring - 7) * tau / 12
        center = rect(orbit * (0.274 + 0.042 * spread), rotation)
        dye = mix(b, a, 0.5 + 0.42 * cos(rotation))
        start = center + rect(ring_radius, rotation)
        for i in range(48):
            angle = rotation + i * tau / 48
            end = center + rect(ring_radius, angle + tau / 48)
            mask = smooth((abs(start) - 0.17) / 0.23)
            shimmer = 0.5 + 0.5 * cos(2 * angle + rotation - t * 0.55)
            segment(start, end, dye, mask * (0.063 + 0.097 * shimmer))
            start = end

    for n in range(5):
        rotation = n * tau / 5 + origin + 0.055 * t
        sweep = 0.84 + 0.16 * cos(t * tau / 13 + rotation)
        step = tau * 0.72 * sweep / 55
        growth = rect(RATIO ** (step * 4 / tau), step)
        start = rect(0.222, rotation)
        for i in range(55):
            f = i / 55
            h = 0.5 + 0.5 * cos(f * tau - t * 0.74 + rotation)
            segment(start, start * growth, mix(a, b, f), (0.065 + 0.18 * h * h) * f)
            start *= growth
        glow(start, b, 0.47, 4.4)

    for pin, tip, ridge, wing, arm, lift, opening, energy, tint in hinges:
        primary = mix(a, b, tint)
        shoulder = tip + arm * 0.078
        pivot = shoulder + arm * (0.035 + 0.109 * opening)
        for side in (wing, -wing):
            corner = ridge + side
            sunny = side == wing
            hue = primary if sunny else mix(primary, b, 0.58)
            weight = 0.047 + 0.052 * sin(lift) if sunny else 0.026 + 0.02 * opening
            draw.polygon((xy(pin), xy(tip), xy(corner)), ink(hue, energy * weight * 0.8))
            end = ridge + side * 0.618
            for point in (pin, tip):
                segment(point, corner, primary, energy * 0.25)
                segment(point + (end - point) * 0.15, end, primary, 0.18 * energy * opening)
            segment(shoulder + side * 0.23, pivot, primary, 0.31 * energy)
        segment(pin, tip, ice, energy * 0.163)
        glow(pin, ice, energy * 0.49, 3.4)
        glow(tip, ice, energy * 0.49, 2.1)

    for n in range(89):
        angle = n * tau / 89 + origin - 0.027 * t
        light = (0.5 + 0.5 * cos(5 * angle - 0.76 * t)) ** 4
        length = (0.043 if n % 13 == 0 else 0.014) + 0.019 * light
        segment(rect(0.959, angle), rect(0.959 + length, angle), ice, 0.127 + 0.2 * light)
        segment(rect(0.945, angle), rect(0.945, angle + tau / 89), a, 0.096 + 0.155 * light)
    for n in range(55):
        angle = n * tau / 55 + origin + 0.065 * t
        wave = 0.5 + 0.5 * cos(n * 34 % 55 * tau / 55 + t * 0.84)
        pivot = rect(0.664 + wave * 0.027, angle + tau / 110)
        for offset in (0, tau / 55):
            segment(rect(0.649, angle + offset), pivot, b, 0.082 + 0.126 * wave)
    for n in range(89):
        angle = n * STEP + origin + 0.037 * t
        light = 0.5 + 0.5 * cos(t * 0.92 + n * 0.38)
        r = sqrt((n + 8) / 97)
        pos = rect(0.88 * r + 0.024 * light, angle)
        dye = mix(a, b, r)
        target = rect(0.88 * sqrt((n + 29) / 97), angle + 21 * STEP)
        segment(pos, pos + (target - pos) * (0.18 + 0.43 * light), dye, 0.12 * light)
        glow(pos, dye, 0.13 + 0.28 * light, 1.52 + 1.2 * light)
