"""Launch dedicated native panes and control only this controller's Kitty children.

The controller owns one registry per process. Passive views have no control
socket. An interactive director gets a private socket just for its instance.
Neither placement nor cleanup sends shell input or focus requests.
"""

from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass
from functools import lru_cache
import glob
import json
import os
from pathlib import Path
import re
import shlex
import stat
import sys
import subprocess
import time

from Xlib import X, Xatom, Xutil
from Xlib.error import ConnectionClosedError, DisplayError, XError
from windows import WindowManager, WindowUnavailableError


if __package__:
    from .portable import host_env, kitty_command, python_command
else:
    from portable import host_env, kitty_command, python_command


KITTY = kitty_command()
NATIVE = Path(__file__).resolve().with_name("native.py")
WM_CLASS = "AgentCanvasViews"
_TITLES = {"main": "Main", "activity": "Activity", "progress": "Progress"}


@dataclass
class _Child:
    process: subprocess.Popen
    pid: int
    owner: int
    display: str | None
    interactive: bool
    xid: int | None = None
    icon_due: float | None = None


_children = {}


@lru_cache(maxsize=1)
def _app_icon():
    """X11 icons are a width, height and row-major 32-bit ARGB pixels."""
    from PIL import Image

    path = NATIVE.parents[2] / "assets/branding/agent-canvas-app.png"
    with Image.open(path) as image:
        icon = image.convert("RGBA").resize((128, 128), Image.Resampling.LANCZOS)
    pixels = icon.tobytes("raw", "BGRA")
    return [128, 128, *(int.from_bytes(pixels[i:i+4], "little") for i in range(0, len(pixels), 4))]


def _set_icon(wm, window):
    window.change_property(wm._atom("_NET_WM_ICON"), Xatom.CARDINAL, 32, _app_icon())
    wm.display.flush()


def _registered(proc):
    child = _children.get(id(proc))
    if (
        child is None
        or child.process is not proc
        or child.owner != os.getpid()
        or child.pid != proc.pid
    ):
        return None
    if proc.poll() is not None:
        _children.pop(id(proc), None)
        return None
    return child


def _rectangle(rect):
    if (
        not isinstance(rect, (tuple, list))
        or len(rect) != 4
        or not all(type(n) is int for n in rect)
        or not all(-32768 <= n <= 32767 for n in rect[:2])
        or not all(0 < n <= 65535 for n in rect[2:])
    ):
        raise ValueError("Expected an X11 pixel rectangle (x, y, width, height)")
    return tuple(rect)


def _command(title, rect, *, compact=False):
    args = [
        str(KITTY),
        "--config",
        "NONE",
        *([] if sys.platform == "darwin" else ["--class", WM_CLASS, "--name", WM_CLASS]),
        "--title",
        "Agent Canvas · " + title,
    ]
    width, height = ("56c", "22c") if compact else ("92c", "32c")
    if rect is not None:
        x, y, width, height = _rectangle(rect)
        args.append(f"--position={x}x{y}")
    for setting in (
        *([] if sys.platform == "darwin" else ["linux_display_server=x11"]),
        "remember_window_size=no",
        f"initial_window_width={width}",
        f"initial_window_height={height}",
        "hide_window_decorations=yes",
        "resize_in_steps=no",
        "resize_debounce_time=0.025 0.08",
        "window_border_width=0",
        "tab_bar_style=hidden",
        "font_family=Menlo" if sys.platform == "darwin" else "font_family=DejaVu Sans Mono",
        "font_size=12",
        "background=#030811",
        "foreground=#DDEAF5",
        "selection_background=#315377",
        "enable_audio_bell=no",
        "shell_integration=disabled",
    ):
        args.extend(("-o", setting))
    if sys.platform == "darwin":
        args.extend(
            (
                "-o",
                "background_image_linear=yes",
                "-o",
                "macos_quit_when_last_window_closed=yes",
                "-o",
                "update_check_interval=0",
                "-o",
                "input_delay=1",
                "-o",
                "repaint_delay=2",
            )
        )
    return args


def open_view(mode, rect=None, *, env=None, layer=None, solid=False):
    """Start one pane with optional X11 position and pixel size hints.

    Use OwnedWindows.place after launch to enforce a layout on compositors
    that ignore initial placement hints. Only the mode is passed to native.py.
    """
    if not isinstance(mode, str) or mode not in _TITLES:
        raise ValueError("Unknown Agent Canvas pane")
    args = _command(_TITLES[mode], rect, compact=mode != "main")
    for setting in (
        "window_padding_width=6",
        "allow_remote_control=no",
        "close_on_child_death=yes",
        "confirm_os_window_close=0",
        "clear_all_shortcuts=yes",
        "map=ctrl+shift+c copy_to_clipboard",
        "map=ctrl+shift+plus change_font_size all +1.0",
        "map=ctrl+shift+minus change_font_size all -1.0",
        "map=ctrl+shift+0 change_font_size all 0",
    ):
        args.extend(("-o", setting))
    snug = rect and rect[2] < 550
    if snug:
        args.extend(("-o", "font_size=10"))
    if layer:
        socket = Path(layer) / "kitty.sock"
        if not socket.with_name("auth.py").is_file():
            raise ValueError("The background policy is missing")
        args.extend(("--listen-on", "unix:" + str(socket)))
        for option in (
            *_control_options(socket),
            "window_padding_width=12" if snug else "window_padding_width=16",
            *([] if solid else ["background_image=" + glob.escape(str(Path(layer) / "layer.png"))]),
            "background_image_layout=scaled",
            "background_tint=0.05",
        ):
            args.extend(("-o", option))
    args.extend((python_command(), "-B", str(NATIVE), "--pane", mode))
    return _launch(args, env, interactive=False)


def _argv(command):
    if (
        not isinstance(command, (list, tuple))
        or not command
        or not all(isinstance(s, str) and not re.search(r"[\r\n\0]", s) for s in command)
        or not command[0]
        or command[0].startswith("-")
    ):
        raise ValueError("Expected a program and its arguments")
    return command


def _control_options(path):
    # Kitty expands variables in --listen-on. Keep the literal validated path.
    if (
        not path.is_absolute()
        or "$" in str(path)
        or len(os.fsencode(path)) >= 108
        or os.path.lexists(path)
    ):
        raise ValueError("Expected a new private Unix socket path")
    parent = path.parent.lstat()
    if (
        not stat.S_ISDIR(parent.st_mode)
        or parent.st_uid != os.getuid()
        or stat.S_IMODE(parent.st_mode) != 0o700
    ):
        raise ValueError("Expected an owned private runtime directory with mode 0700")
    auth = path.with_name("auth.py")
    try:
        info = auth.lstat()
    except FileNotFoundError:
        return ("allow_remote_control=socket-only",)
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
        raise ValueError("Expected a regular control policy owned by this user")
    return (
        "allow_remote_control=password",
        'remote_control_password="" ' + json.dumps(str(auth), ensure_ascii=False),
    )


def open_shell(program, rect=None, *, env=None, listen_path, image_path, bindings):
    """Open an independent director. The caller provides a fresh private runtime.

    A sibling auth.py restricts Kitty actions for this one process. Without a
    policy only the private Unix socket is accepted. No global config changes.
    """
    socket = Path(listen_path)
    # Metal already paints the artwork over Kitty's solid #030811 background.
    # Even a 2 px image switches the terminal to its full-window image path.
    image = [] if image_path is None else [
        "background_image=" + glob.escape(str(Path(image_path).absolute()))
    ]
    args = _command("Director", rect)
    args.extend(("--listen-on", "unix:" + str(socket)))
    for setting in (
        *_control_options(socket),
        "window_padding_width=20",
        "cursor_shape=beam",
        "confirm_os_window_close=-1",
        *image,
        "background_image_layout=cscaled",
        "background_image_linear=yes" if sys.platform == "darwin" else "background_image_linear=no",
        "background_tint=0.05",
        "background_tint_gaps=0.05",
    ):
        args.extend(("-o", setting))
    for key, argv in bindings.items():
        if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9_+-]{1,64}", key):
            raise ValueError("Expected a Kitty shortcut key")
        args.extend(("-o", f"map={key} launch --type=background {shlex.join(_argv(argv))}"))
    args.extend(_argv(program))
    return _launch(args, env, interactive=True)


def _launch(args, env, *, interactive):
    child_env = host_env()
    for name in ("KITTY_LISTEN_ON", "KITTY_PID", "KITTY_WINDOW_ID", "KITTY_PUBLIC_KEY"):
        child_env.pop(name, None)
    if env is not None:
        child_env.update(env)
    for prior in list(_children.values()):
        _registered(prior.process)  # Reap panes closed directly by their user.
    proc = subprocess.Popen(
        args,
        env=child_env,
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=None if sys.platform == "darwin" else subprocess.DEVNULL,
    )
    if sys.platform == "darwin" and "--listen-on" in args:
        proc.focus_folder = Path(args[args.index("--listen-on") + 1].removeprefix("unix:")).parent
    _children[id(proc)] = _Child(proc, proc.pid, os.getpid(), child_env.get("DISPLAY"), interactive)
    return proc


def sync_group(wm, ids, previous):
    """Raise the active workspace as separate windows, clicked member last.

    Supply {XID: PID} to recheck the owner, or an iterable of XIDs independently
    verified by the caller. Pass the return value back on the next observation.
    A switch to an unrelated app clears the latch without inspecting that app.
    """
    members = ids if isinstance(ids, Mapping) else dict.fromkeys(ids)
    try:
        active = wm.active_window()
        if not active or active not in members:
            return None
        if active == previous or len(members) == 1:
            return active

        desktop = wm.current_desktop()
        hidden = wm._atom("_NET_WM_STATE_HIDDEN")

        def member(xid):
            if type(xid) is not int or xid <= 0:
                return None
            window = wm._window(xid)
            pid = members[xid]
            if (
                window.get_wm_class() != (WM_CLASS, WM_CLASS)
                or (pid is not None and wm._property(window, "_NET_WM_PID") != [pid])
                or wm.desktop(xid) not in (desktop, 0xFFFFFFFF)
            ):
                return None
            if hidden in wm._property(window, "_NET_WM_STATE"):
                # Only a confirmed iconified child can be restored. A hidden
                # workspace or a withdrawn window is not a minimized pane.
                if pid is not None and wm._property(window, "WM_STATE")[:1] == [Xutil.IconicState]:
                    return window, True
                return None
            if window.get_attributes().map_state == X.IsViewable:
                return window, False
            return None

        selected = member(active)
        if not selected or selected[1]:
            return None
        siblings = []
        for xid in members:
            if xid == active:
                continue
            # A companion can disappear while the user is switching panes.
            with suppress(XError, WindowUnavailableError):
                sibling = member(xid)
                if sibling is not None:
                    siblings.append(sibling)
        if siblings:
            if wm.current_desktop() != desktop or wm.active_window() != active:
                return None
            restoring = False
            for window, minimized in siblings:
                if minimized:
                    # A minimize can itself give focus to another member. Do
                    # not undo it until a click or a return from another app.
                    if previous is None:
                        wm._send(window, "_NET_ACTIVE_WINDOW", [2, X.CurrentTime, active, 0, 0])
                        restoring = True
                    continue
                # Fluxbox needs an explicit sibling. Mutter treats Below as
                # satisfied even if another app is between the two windows,
                # so also request an absolute raise and finish with the target.
                wm._send(window, "_NET_RESTACK_WINDOW", [2, active, X.Below, 0, 0])
                wm._send(window, "_NET_RESTACK_WINDOW", [2, 0, X.Above, 0, 0])
            if restoring:
                wm._send(selected[0], "_NET_ACTIVE_WINDOW", [2, X.CurrentTime, 0, 0, 0])
            wm._send(selected[0], "_NET_RESTACK_WINDOW", [2, 0, X.Above, 0, 0])
            wm.display.flush()
        return active
    except (OSError, ConnectionClosedError, DisplayError, XError, WindowUnavailableError):
        return None


class OwnedWindows:
    """One X connection per display, used from the controller's main thread."""

    def __init__(self):
        self._managers = {}
        self._active = None
        self._members = {}
        self._pressed = False

    def sync_stack(self, processes):
        """Follow active-pane transitions for this director and its placed views."""
        main = _registered(processes.get("main"))
        if not main or not main.xid or main.display not in self._managers:
            self._active = None
            return
        ids = {main.xid: main.pid}
        for name in ("activity", "progress"):
            child = _registered(processes.get(name))
            if child and child.xid and child.display == main.display:
                ids[child.xid] = child.pid
        wm = self._managers[main.display]
        # Kitty can install its own icon after the initial X11 placement.
        # Reapply once after startup, verifying each owner again.
        now = time.monotonic()
        for proc in processes.values():
            child = _registered(proc)
            if not child or child.xid not in ids or child.display != main.display:
                continue
            if child.icon_due is None or now < child.icon_due:
                continue
            child.icon_due = None
            with suppress(ConnectionClosedError, DisplayError, XError, OSError):
                window = wm._window(child.xid)
                if (window.get_wm_class() == (WM_CLASS, WM_CLASS)
                        and wm._property(window, "_NET_WM_PID") == [child.pid]):
                    _set_icon(wm, window)
        previous = self._active if self._members == ids else None
        self._members = ids
        # An already active pane can be clicked again without a focus event.
        # Sample only the primary-button state over that owned window. Selecting
        # XI2 button events on Kitty's window would steal the terminal's clicks.
        pressed = False
        if previous is not None and len(ids) > 1:
            with suppress(ConnectionClosedError, DisplayError, XError, OSError):
                window = wm._window(previous)
                pointer = window.query_pointer()
                if isinstance(pointer.mask, int) and pointer.mask & X.Button1Mask:
                    geometry = window.get_geometry()
                    pressed = (
                        0 <= pointer.win_x < geometry.width and 0 <= pointer.win_y < geometry.height
                    )
                    if pressed and not self._pressed:
                        previous = None
        self._pressed = pressed
        self._active = sync_group(wm, ids, previous)

    def place(self, proc, rect):
        """Request the exact outer rectangle. Return False if ownership is uncertain.

        The initial lookup allows a bounded startup delay. Subsequent moves use
        the pinned XID, checking its owner and class again before every resize.
        """
        child = _registered(proc)
        if child is None:
            return False
        target = _rectangle(rect)
        try:
            if child.display not in self._managers:
                self._managers[child.display] = WindowManager(child.display)
            wm = self._managers[child.display]
            xid = child.xid or wm.find_by_pid(child.pid, timeout=2.0)
            window = wm._window(xid)
            if (
                window.get_wm_class() != (WM_CLASS, WM_CLASS)
                or wm._property(window, "_NET_WM_PID") != [child.pid]
                or _registered(proc) is not child
            ):
                return False
            if child.xid is None:
                # Only touch an owned, verified window on its first placement.
                with suppress(OSError, XError):
                    _set_icon(wm, window)
                    child.icon_due = time.monotonic() + 1
            child.xid = xid
            if wm.rectangle(xid) != target:
                wm.move(xid, target)
            return True
        except ConnectionClosedError:
            self._managers.pop(child.display, None)
            return False
        except (OSError, DisplayError, XError, WindowUnavailableError):
            return False

    def visible(self, proc):
        """Suspend continuous rendering on inactive X11 desktops."""
        child = _registered(proc)
        if not child or not child.xid:
            return True
        wm = self._managers.get(child.display)
        if not wm:
            return True
        with suppress(OSError, ConnectionClosedError, DisplayError, XError, WindowUnavailableError):
            return wm.desktop(child.xid) in (wm.current_desktop(), 0xFFFFFFFF)
        return True

    def restore_director(self, director, new_view):
        """Undo focus stealing by a newly mapped passive view only."""
        main, other = _registered(director), _registered(new_view)
        if not (main and other and main.xid and other.xid and main.display == other.display):
            return
        wm = self._managers.get(main.display)
        with suppress(OSError, ConnectionClosedError, DisplayError, XError, WindowUnavailableError):
            if (
                wm
                and wm.active_window() == other.xid
                and wm.desktop(main.xid) == wm.current_desktop()
                and wm._property(wm._window(main.xid), "_NET_WM_PID") == [main.pid]
            ):
                wm.focus(main.xid)

    def close(self, proc):
        """Stop one exact child and reap it. Never signal a supplied PID or group."""
        if _registered(proc) is None:
            return False
        proc.terminate()
        try:
            proc.wait(timeout=0.6)
        except subprocess.TimeoutExpired:
            if _registered(proc) is not None:
                proc.kill()
                proc.wait(timeout=0.6)
        _children.pop(id(proc), None)
        return True

    def detach(self, proc):
        """Relinquish a child without touching its window, process or socket."""
        if _registered(proc) is None:
            return False
        del _children[id(proc)]
        return True

    def shutdown(self):
        """Release passive panes. The caller owns interactive shell lifetime."""
        for child in list(_children.values()):
            if child.interactive:
                continue
            with suppress(OSError, subprocess.TimeoutExpired):
                self.close(child.process)
        for wm in self._managers.values():
            with suppress(OSError, ConnectionClosedError):
                wm.close()
        self._managers.clear()
        self._active = None
