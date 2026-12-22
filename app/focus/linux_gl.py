"""Offscreen Linux EGL rendering. The context belongs to one worker thread."""

import sys

__all__ = ["ATLAS", "RenderError", "Renderer", "frame_size", "start", "timed_parameters"]

if __package__:
    from .gl_scene import ATLAS, Renderer, RenderError, timed_parameters
else:
    from gl_scene import ATLAS, Renderer, RenderError, timed_parameters


def frame_size(rect):
    """Stay within Kitty's Linux private-frame limit, preserving aspect ratio."""
    w, h = rect[2:]
    scale = min(1, 8192 / max(w, h), (2097152 / (w*h)) ** 0.5)
    return max(1, int(w * scale)), max(1, int(h * scale))


def start(stack):
    """Return a worker and renderer, or leave the existing CPU path intact."""
    import os
    from concurrent.futures import ThreadPoolExecutor

    if os.getenv("FOCUS_QUALITY") == "cpu" or not ATLAS.is_file():
        return None
    pool = stack.enter_context(ThreadPoolExecutor(max_workers=1, thread_name_prefix="EGL"))
    try:
        renderer = pool.submit(Renderer).result()
    except Exception as exc:
        print("Focus: using CPU artwork:", exc, file=sys.stderr)
        return None
    stack.callback(lambda: pool.submit(renderer.close).result())
    print("Focus OpenGL:", renderer.device, file=sys.stderr, flush=True)
    return pool, renderer
