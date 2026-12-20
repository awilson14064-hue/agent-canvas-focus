"""Build the Windows icon from the same PNG used for Linux, macOS and GitHub."""
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "assets/branding/agent-canvas.png"
SIZES = (16, 20, 24, 32, 40, 48, 64, 80, 96, 128, 256)


def build(source=SOURCE):
    output = source.with_suffix(".ico")
    with Image.open(source) as image:
        if image.width != image.height or image.width < 512:
            raise ValueError("Use a square PNG at least 512 pixels wide.")
        image.convert("RGBA").save(output, format="ICO", sizes=[(n, n) for n in SIZES])
    return output


if __name__ == "__main__":
    print(build())
