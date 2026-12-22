"""Check the moving Circuit light at the Windows 125% pane dimensions."""

import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app/focus"))
from gl_scene import Renderer


def circuit(renderer, role, width, height, params):
    """Probe the same physical pixel column as the three pulses pass it."""
    p = list(params)
    p[:2] = width, height
    p[6], p[16], p[18] = role, 1, max(0, role - 1)
    p[28], p[32] = 7, 2  # isolate the working border
    k = min(1.32, max(0.62, min(width, height) / 720))
    r = 36 * k
    length = 2 * (width + height - 4 * r) + 2 * math.pi * r
    gate = width - 3 * r + math.pi * r / 2 + height / 2
    col = width // 2
    x = width - col - 0.5 if role else col + 0.5
    lap = ((gate - (x - r)) * (-1 if role == 2 else 1) / length) % 1
    arrival = 2.35 + p[18] * 1.904 + 0.382 + lap * 1.14 if role else lap * 2.35

    def sample(u):
        p[4] = arrival + 0.285 * u
        _, pixels = renderer.render(p)
        return (
            np.frombuffer(pixels, dtype=np.uint8)
            .reshape(height, width, 4)[:36, col, :3]
            .astype(int)
        )

    # Sample on both sides of each formerly abrupt brightness transition.
    jumps = [
        abs(sample(u + 0.001) - sample(u - 0.001)).max() for u in (0.26, 0.39, 0.54, 0.71, 0.81)
    ]
    dark = sample(-0.1)
    peaks = [int((sample(u) - dark).max()) for u in (0.13, 0.465, 0.76)]
    print(
        f"role={role} {width}x{height}  peak channel steps={list(map(int, jumps))}  pulses={peaks}"
    )
    return max(jumps) < 10 and min(peaks) > 8


def main():
    frames = json.loads((ROOT / "parity/metal/frames.json").read_text())
    params = frames["relay-beam-main-0.png"]
    renderer = Renderer()
    try:
        results = [
            circuit(renderer, i, w, h, params)
            for i, (w, h) in enumerate(((1163, 990), (713, 488), (713, 488)))
        ]
    finally:
        renderer.close()
    return int(not all(results))


if __name__ == "__main__":
    raise SystemExit(main())
