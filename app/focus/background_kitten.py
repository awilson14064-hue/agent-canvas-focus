"""Deliver only a validated surface from this Kitty's private runtime."""

import os
import stat
import struct
import sys
from pathlib import Path

from kittens.tui.handler import result_handler

PANE_COMMAND: list[str]  # Fixed by the controller in its private copy.


def main(args):
    pass


def open_rgba(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_mode & 0o077
        ):
            raise ValueError("Expected a private frame")
        w, h = struct.unpack("<II", os.pread(fd, 8, 0))
        if not (
            0 < w <= 8192
            and 0 < h <= 8192
            and w * h <= (16777216 if sys.platform == "darwin" else 2097152)
            and info.st_size == 8 + w * h * 4
        ):
            raise ValueError("Invalid native surface")
        return w, h, fd
    except Exception:
        os.close(fd)
        raise


@result_handler(no_ui=True)
def handle_result(args, result, target_window_id, boss):
    folder = Path(args[0]).resolve().parent
    if sys.platform == "darwin":
        ident = folder / "window-id"
        if args[1] == "open" and folder.name.isdecimal():
            from kitty.tabs import SpecialWindow

            mode = args[2]
            if mode not in ("activity", "progress") or ident.exists():
                return False
            wid = boss._new_os_window(
                SpecialWindow(
                    [*PANE_COMMAND, mode],
                    override_title="Agent Canvas · " + mode.title(),
                    env={"CANVAS_VIEW_SOCKET": str(folder.parent / "events.sock")},
                )
            )
            win = next(w for w in boss.window_id_map.values() if w.os_window_id == wid)
            ident.write_text(str(win.id))
            (folder / "role").write_text(mode)
            if int(args[5]) < 550:
                boss._change_font_size({wid: 10.0})
            return mac_window(folder, wid, ["place", *args[3:]])
        if not ident.exists() and not folder.name.isdecimal():
            ident.write_text(str(target_window_id))
        target_window_id = int(ident.read_text())
        win = boss.window_id_map.get(target_window_id)
        if win is None:
            (folder / "closed").touch()
            return False
        if args[1] == "close" and folder.name.isdecimal():
            boss.mark_window_for_close(win)
            return True
        if args[1] == "inspect" and not folder.name.isdecimal():
            if (folder / "rails.json").exists():
                update_rails(folder, boss)
            for other in folder.glob("[0-9]*/window-id"):
                try:
                    if int(other.read_text()) not in boss.window_id_map:
                        (other.parent / "closed").touch()
                except (OSError, ValueError):
                    pass
    if len(args) > 1 and args[1] in ("place", "inspect", "focus"):
        win = boss.window_id_map.get(target_window_id)
        return bool(win and mac_window(folder, win.os_window_id, args[1:]))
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


def mac_window(folder, wid, args):
    import json

    import kitty.fast_data_types as f

    if args[0] == "place":
        x, y, w, h = map(int, args[1:])
        f.set_os_window_size(wid, w, h)
        f.set_os_window_pos(wid, x, y)
    elif args[0] == "focus":
        f.focus_os_window(wid, True)
    size = f.get_os_window_size(wid)
    state = dict(
        host=os.getpid(),
        window=wid,
        cocoa=f.cocoa_window_id(wid),
        framebuffer=[size["framebuffer_width"], size["framebuffer_height"]],
        rect=[*f.get_os_window_pos(wid), size["width"], size["height"]],
        focused=f.current_focused_os_window_id() == wid,
        hidden=f.os_window_is_invisible(wid),
    )
    if folder.name.isdecimal():
        state["parent"] = parent_window(folder, state["cocoa"])
    path = folder / "window.json"
    if not path.exists() or path.read_text() != json.dumps(state):
        path.write_text(json.dumps(state))
    return True


def parent_window(folder, number):
    """Called only by the Kitty main thread. Resolve both NSWindows in this app."""
    import ctypes as c
    import json

    objc = c.CDLL("/usr/lib/libobjc.A.dylib")
    ptr = c.c_void_p
    objc.objc_getClass.restype = objc.sel_registerName.restype = ptr

    def message(receiver, selector, result=ptr, types=(), *args):
        call = c.CFUNCTYPE(result, ptr, ptr, *types)(("objc_msgSend", objc))
        return call(receiver, objc.sel_registerName(selector), *args)

    app = message(objc.objc_getClass(b"NSApplication"), b"sharedApplication")

    def lookup(n):
        return message(app, b"windowWithWindowNumber:", ptr, (c.c_long,), n)

    director = json.loads((folder.parent / "window.json").read_text())
    parent = lookup(director["cocoa"])
    child = lookup(number)
    if not parent or not child or child == parent or director["host"] != os.getpid():
        raise RuntimeError("Cannot locate the workspace windows")
    if message(child, b"parentWindow") != parent:
        message(parent, b"addChildWindow:ordered:", None, (ptr, c.c_long), child, 1)
    return message(message(child, b"parentWindow"), b"windowNumber", c.c_long)


def update_rails(folder, boss):
    import ctypes as c
    import json
    import time

    import kitty.fast_data_types as f

    mac = Path(PANE_COMMAND[2]).parents[2] / "mac"
    marker = folder / "rails-active"
    error = folder / "rails-error"
    if error.exists():
        return
    fn = None
    try:
        fn = c.CDLL(str(mac / "Rails.dylib")).focusRails
        fn.argtypes = [c.c_int, c.c_char_p, c.c_char_p, c.POINTER(c.c_float)]
        stamp, params = json.loads((folder / "rails.json").read_text())
        for layer in [folder, *folder.glob("[0-9]*")]:
            if not (layer / "window-id").is_file():
                continue
            win = boss.window_id_map.get(int((layer / "window-id").read_text()))
            if not win:
                continue
            role = (layer / "role").read_text() if layer != folder else "main"
            data = params[("main", "activity", "progress").index(role)]
            data[20] = time.monotonic() - stamp
            ok = fn(
                f.cocoa_window_id(win.os_window_id),
                os.fsencode(mac / "Rails.metal"),
                os.fsencode(layer / "presented.json"),
                (c.c_float * 36)(*data),
            )
            if not ok:
                raise RuntimeError("Metal unavailable or presentation stalled")
            if ok == 2:
                # The GPU is compiling. Keep native input live and use the
                # seed color until the next appearance poll.
                break
        if not marker.exists():
            marker.touch()
    except Exception as exc:
        # Stop all links before CPU fallback. Do not retry a failed driver
        # or recreate layers on subsequent visibility polls.
        if fn is not None:
            for layer in [folder, *folder.glob("[0-9]*")]:
                try:
                    win = boss.window_id_map.get(int((layer / "window-id").read_text()))
                    if win:
                        fn(
                            f.cocoa_window_id(win.os_window_id),
                            None,
                            None,
                            (c.c_float * 36)(),
                        )
                except (OSError, ValueError, KeyError):
                    pass
        marker.unlink(missing_ok=True)
        error.write_text(str(exc))
