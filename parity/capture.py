"""Run from the project root after compiling mac/preview.m."""
import json
from pathlib import Path
import subprocess
import sys

from PIL import Image

THEMES = ("relay", "orbit", "thread", "phi")
WORDS = ("beam", "halo", "matrix", "turn", "checkers", "tide", "tilt", "off")
ROLES = ("main", "activity", "progress")


def capture(output):
    output.mkdir(parents=True, exist_ok=True)
    cases = [(i, 0, 0, 0) for i in range(4)]
    cases += [(3, i, 30, 0) for i in range(8)]
    cases += [(3, 7, 30, role) for role in (1, 2)]
    manifest = {}
    for style, word, frame, role in cases:
        name = f"{THEMES[style]}-{WORDS[word]}-{ROLES[role]}-{frame}.png"
        result = subprocess.run(
            ["build/ParityPreview", "1", *map(str, (style, word, frame, role))],
            capture_output=True, check=True,
        )
        params = json.loads(next(line for line in result.stderr.splitlines()
                                 if line.startswith(b"[")))
        size = tuple(map(int, params[:2]))
        image = Image.frombytes("RGBA", size, result.stdout, "raw", "BGRA")
        image.convert("RGB").save(output / name)
        manifest[name] = params
    (output / "frames.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    capture(Path(sys.argv[1]))
