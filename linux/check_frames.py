"""Render the Mac reference inputs through the Linux workspace renderer."""
import argparse
import json
from pathlib import Path
import sys

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app/focus"))
from linux_gl import Renderer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    output = parser.parse_args().directory
    output.mkdir(parents=True, exist_ok=True)
    frames = json.loads((ROOT / "parity/metal/frames.json").read_text())
    if output.resolve() == (ROOT / "parity/metal").resolve():
        parser.error("Choose a separate output directory")
    renderer = Renderer()
    try:
        print(renderer.device)
        for name, params in frames.items():
            size, rgba = renderer.render(params)
            Image.frombytes("RGBA", size, rgba).convert("RGB").save(output / name)
    finally:
        renderer.close()


if __name__ == "__main__":
    main()
