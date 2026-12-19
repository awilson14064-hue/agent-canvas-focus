"""Optional local image pack. The default needs no provider, files or network."""

import json
from pathlib import Path

from PIL import Image, ImageOps


class LocalPack:
    """A data-only manifest names up to 32 local PNG/JPEG/WebP frames."""

    def __init__(self, manifest):
        manifest = Path(manifest).expanduser().resolve(strict=True)
        if not manifest.is_file() or manifest.stat().st_size > 16384:
            raise ValueError("Expected a small local pack manifest")
        desc = json.loads(manifest.read_text())
        if not isinstance(desc, dict) or desc.get("version") != 1:
            raise ValueError("Expected an Agent Canvas version 1 image pack")
        paths = desc.get("frames")
        if not isinstance(paths, list) or not 1 <= len(paths) <= 32:
            raise ValueError("Choose 1 to 32 frames")
        self.fps = desc.get("fps", 4)
        if type(self.fps) not in (int, float) or not 0.1 <= self.fps <= 12:
            raise ValueError("Choose a playback speed from 0.1 to 12 fps")
        self.frames = []
        for entry in paths:
            if not isinstance(entry, str) or Path(entry).is_absolute():
                raise ValueError("Frame paths must be relative")
            p = (manifest.parent / entry).resolve(strict=True)
            if (
                not p.is_relative_to(manifest.parent)
                or not p.is_file()
                or p.stat().st_size > 16 * 1024 * 1024
            ):
                raise ValueError("Expected an image within the pack")
            with Image.open(p, formats=["PNG", "WEBP", "JPEG"]) as src:
                if src.width * src.height > 12_000_000:
                    raise ValueError("Frame exceeds 12 megapixels")
                src.thumbnail((800, 600))
                self.frames.append(ImageOps.exif_transpose(src).convert("RGB"))

    def frame(self, phase, still=False):
        return self.frames[0 if still else int(phase * self.fps) % len(self.frames)]
