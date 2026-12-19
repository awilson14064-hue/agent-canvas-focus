"""Darwin adapter for the Focus window registry. Never target an unrelated Kitty."""

import json
import time
import os
import socket
import sys

backing_scale = 1.0


def workarea():
    global backing_scale
    from AppKit import NSScreen

    screen = NSScreen.screens()[0]
    backing_scale = screen.backingScaleFactor()
    frame = screen.visibleFrame()
    return tuple(
        round(n)
        for n in (
            frame.origin.x,
            screen.frame().size.height - frame.origin.y - frame.size.height,
            frame.size.width,
            frame.size.height,
        )
    )


def send(proc, command, *args):
    from kitty_views import _registered

    host = getattr(proc, "host", proc)
    if _registered(host) is None or not hasattr(proc, "focus_folder"):
        return None
    folder = proc.focus_folder
    body = dict(
        cmd="kitten",
        version=[0, 50, 0],
        payload=dict(
            kitten=str(folder / "background.py"), args=[command, *map(str, args)]
        ),
    )
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(
            5
            if command == "open"
            or (
                command == "inspect"
                and (folder / "rails.json").exists()
                and not (folder / "rails-active").exists()
            )
            else 1
        )
        sock.connect(str(host.focus_folder / "kitty.sock"))
        sock.sendall(b"\x1bP@kitty-cmd" + json.dumps(body).encode() + b"\x1b\\")
        sock.shutdown(socket.SHUT_WR)
        data = b""
        while not data.endswith(b"\x1b\\") and len(data) < 8192:
            chunk = sock.recv(4096)
            if not chunk:
                break
            data += chunk
    reply = json.loads(data.split(b"@kitty-cmd")[-1][:-2])
    if not reply.get("ok") or not reply.get("data"):
        raise RuntimeError(reply.get("error", "Kitty placement failed"))
    if command == "close":
        return True
    return json.loads((folder / "window.json").read_text())


class Pane:
    """A native OS window in the director process, never a separate process."""

    def __init__(self, host, folder):
        self.host = host
        self.focus_folder = folder

    def poll(self):
        return 0 if (self.focus_folder / "closed").exists() else self.host.poll()


def manager(base):
    class MacWindows(base):
        def place(self, proc, rect):
            from kitty_views import _rectangle

            target = _rectangle(rect)
            end = time.monotonic() + 25
            while proc.poll() is None:
                try:
                    state = send(proc, "place", *target)
                    return bool(state and tuple(state["rect"]) == target)
                except (FileNotFoundError, ConnectionRefusedError):
                    if time.monotonic() > end:
                        return False
                    time.sleep(0.05)
                except (OSError, ValueError, RuntimeError) as exc:
                    print("Placement:", exc, file=sys.stderr)
                    return False
            return False

        def visible(self, proc):
            try:
                return not (send(proc, "inspect") or {}).get("hidden")
            except (OSError, ValueError, RuntimeError):
                return True

        def restore_director(self, director, new_view):
            try:
                if (send(new_view, "inspect") or {}).get("focused"):
                    send(director, "focus")
            except (OSError, ValueError, RuntimeError):
                pass

        def sync_stack(self, processes):
            # All three NSWindows now belong to the same application.
            pass

        def open_pane(self, name, folder, rect):
            pane = Pane(self.host, folder)
            send(pane, "open", name, *rect)
            self._members[name] = pane
            return pane

        def close(self, pane):
            if not isinstance(pane, Pane):
                return super().close(pane)
            if pane.poll() is None:
                try:
                    send(pane, "close")
                except (OSError, ValueError, RuntimeError):
                    return False
            return True

        def shutdown(self):
            for pane in self._members.values():
                self.close(pane)
            self._members.clear()

    return MacWindows


_surfaces = {}


def release(location):
    entry = _surfaces.pop(location, None)
    if entry:
        entry.close()


def write_frame(location, width, height, rgba):
    """One mapped file per window, reused only after its prior acknowledgment."""
    import mmap, struct

    path = location / "layer.rgba"
    size = len(rgba) + 8
    surface = _surfaces.get(location)
    if surface is None or len(surface) != size:
        release(location)
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            os.ftruncate(fd, size)
            surface = _surfaces[location] = mmap.mmap(fd, size)
        finally:
            os.close(fd)
    struct.pack_into("<II", surface, 0, width, height)
    surface[8:] = rgba
    return path


def cleanup():
    for location in tuple(_surfaces):
        release(location)
    _cache.clear()


# Background geometry changes slowly. Keep two exact samples per geometry,
# interpolate their light, and draw the fast traveler and veRn at display time.
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from PIL import Image

_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="Focus-rails")
_lock = Lock()
_cache = {}


def backing(key, clock, draw):
    with _lock:
        if key not in _cache:
            if len(_cache) >= 4:
                _cache.pop(next(iter(_cache)))
            _cache[key] = [clock, _pool.submit(draw, clock), None]
        entry = _cache[key]
        stamp, left, right = entry
        step = 0.26
        if right and right.done() and clock >= stamp + step:
            left, right = right, None
            stamp += step
        if clock < stamp - 0.01 or clock > stamp + step * 3:
            stamp = clock
            left = _pool.submit(draw, stamp)
            right = None
        if right is None:
            right = _pool.submit(draw, stamp + step)
        entry[:] = stamp, left, right
    a = left.result()
    if not right.done() or clock <= stamp:
        return a.copy()
    return Image.blend(a, right.result(), min(1, (clock - stamp) / step))
