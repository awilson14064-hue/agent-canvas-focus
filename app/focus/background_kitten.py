"""Deliver only a validated surface from this Kitty's private runtime."""

import os
from pathlib import Path
import stat
import struct

from kittens.tui.handler import result_handler


def main(args):
    pass


def open_rgba(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("Expected a private frame")
        w, h = struct.unpack("<II", os.pread(fd, 8, 0))
        if not (
            0 < w <= 4096 and 0 < h <= 4096 and w * h <= 2097152 and info.st_size == 8 + w * h * 4
        ):
            raise ValueError("Invalid native surface")
        return w, h, fd
    except Exception:
        os.close(fd)
        raise


@result_handler(no_ui=True)
def handle_result(args, result, target_window_id, boss):
    folder = Path(args[0]).resolve().parent
    frame = folder / "layer.rgba"
    png = folder / "layer.png"
    if len(args) != 2 or args[1] not in (str(frame), str(png)):
        raise ValueError("Expected this window's prepared frame")
    window = boss.window_id_map.get(target_window_id)
    if window is None:
        return False
    if args[1] == str(png):
        with png.open("rb") as stream:
            data = stream.read(8 * 1024 * 1024 + 1)
        if len(data) > 8 * 1024 * 1024:
            raise ValueError("Image too large")
        boss.set_background_image(
            "/agent-canvas/view", (window.os_window_id,), False, "scaled", data
        )
        return True
    import kitty.render_cache as cache

    original = cache.default_image_render_cache
    loaded = False

    def surface(path):
        nonlocal loaded
        if path != str(frame):
            return original(path)
        loaded = True
        return open_rgba(frame)

    # The hook is synchronous and scoped to a single exact private path.
    cache.default_image_render_cache = surface
    try:
        boss.set_background_image(str(frame), (window.os_window_id,), False, "scaled")
        if not loaded:
            raise RuntimeError("Kitty did not request the supplied pixel surface")
    finally:
        cache.default_image_render_cache = original
    return True
