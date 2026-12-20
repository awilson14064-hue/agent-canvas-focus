"""Generate shared desktop exports. Only SVG authors need resvg-py."""
import argparse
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


def render(master):
    import resvg_py

    return resvg_py.svg_to_bytes(
        svg_string=master.read_text(encoding="utf-8"), skip_system_fonts=True,
        width=1024, height=1024,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-svg", action="store_true",
                        help="Regenerate the shared PNG from the vector master first")
    if parser.parse_args().from_svg:
        try:
            png = render(SOURCE.with_suffix(".svg"))
        except ModuleNotFoundError:
            parser.error("SVG export requires resvg-py. See assets/branding/README.md")
        SOURCE.write_bytes(png)
        print(SOURCE)
    print(build())
