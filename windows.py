"""Bounded X11/Xwayland placement for Agent Canvas terminal windows.

All mutating methods require explicit window IDs. There is no desktop-wide
retile, global decoration change, shell input, or automatic focus stealing.
Use one WindowManager instance from one controller thread.
"""
from __future__ import annotations

import math
from pathlib import Path
import time
from typing import Iterable, Mapping, Sequence

from Xlib import X, display, error, protocol

Rect = tuple[int, int, int, int]


class WindowUnavailableError(RuntimeError):
    """An owned window closed or could not be found."""


def _rect(values: Sequence[int]) -> Rect:
    if len(values) != 4 or any(isinstance(v, bool) or not isinstance(v, int) for v in values):
        raise ValueError("A rectangle must contain four integer coordinates.")
    x, y, width, height = values
    if width <= 0 or height <= 0:
        raise ValueError("Window width and height must be positive.")
    return x, y, width, height


class WindowManager:
    def __init__(self, display_name: str | None = None):
        self.display = display.Display(display_name)
        self.root = self.display.screen().root
        self._atoms: dict[str, int] = {}
        self._closed = False

    def _atom(self, name: str) -> int:
        if name not in self._atoms:
            self._atoms[name] = self.display.intern_atom(name)
        return self._atoms[name]

    def _window(self, window_id: int):
        if isinstance(window_id, bool) or not isinstance(window_id, int) or window_id <= 0:
            raise ValueError("Expected a positive X11 window ID.")
        return self.display.create_resource_object("window", window_id)

    def _property(self, window, name: str) -> list:
        try:
            prop = window.get_full_property(self._atom(name), X.AnyPropertyType)
        except error.BadWindow:
            return []
        return list(prop.value) if prop is not None else []

    def _send(self, window, name: str, values: Sequence[int]):
        # ClientMessage fields are unsigned on the wire; negative monitor
        # coordinates retain their signed 32-bit representation.
        values = [int(value) & 0xFFFFFFFF for value in values]
        event = protocol.event.ClientMessage(
            window=window, client_type=self._atom(name), data=(32, values)
        )
        self.root.send_event(event, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)

    def current_desktop(self) -> int:
        values = self._property(self.root, "_NET_CURRENT_DESKTOP")
        return int(values[0]) if values else 0

    def active_window(self) -> int | None:
        values = self._property(self.root, "_NET_ACTIVE_WINDOW")
        return int(values[0]) if values and values[0] else None

    def desktop(self, window_id: int) -> int:
        values = self._property(self._window(window_id), "_NET_WM_DESKTOP")
        return int(values[0]) if values else self.current_desktop()

    def _monitors(self) -> list[Rect]:
        try:
            from Xlib.ext import randr
            response = randr.get_monitors(self.root, True)
            monitors = []
            for monitor in response.monitors:
                width, height = int(monitor.width_in_pixels), int(monitor.height_in_pixels)
                if width > 0 and height > 0:
                    monitors.append((int(monitor.x), int(monitor.y), width, height))
            return monitors
        except (AttributeError, KeyError, TypeError, error.XError):
            return []

    def monitor_geometry(self, window_id: int | None = None) -> Rect:
        """Return a full monitor rectangle, including panel and dock space.

        An explicit window selects the monitor containing most of its frame.
        Otherwise prefer the active X11 window, then the pointer, then the
        first monitor. This only reads geometry; it never moves or focuses.
        """
        monitors = self._monitors()
        screen = self.display.screen()
        if not monitors:
            # Validate an explicit ID even when RandR is unavailable.
            if window_id is not None:
                self.rectangle(window_id)
            return (0, 0, int(screen.width_in_pixels), int(screen.height_in_pixels))
        explicit = window_id is not None
        candidate = window_id if explicit else self.active_window()
        if candidate is not None:
            try:
                x, y, width, height = self.rectangle(candidate)
                def overlap(monitor):
                    mx, my, mw, mh = monitor
                    return (max(0, min(x + width, mx + mw) - max(x, mx)) *
                            max(0, min(y + height, my + mh) - max(y, my)))
                best = max(monitors, key=overlap)
                if overlap(best):
                    return best
            except WindowUnavailableError:
                if explicit:
                    raise
        try:
            pointer = self.root.query_pointer()
            px, py = pointer.root_x, pointer.root_y
            return next((m for m in monitors if m[0] <= px < m[0] + m[2]
                         and m[1] <= py < m[1] + m[3]), monitors[0])
        except error.XError:
            return monitors[0]

    def workarea(self) -> Rect:
        """Current workspace's usable area, clipped to the active monitor.

        The monitor containing the active X11 window is preferred. Otherwise
        the pointer monitor is used, then the first monitor. Wayland-only
        foreground windows do not need to be enumerated or controlled.
        """
        screen = self.display.screen()
        desktop = self.current_desktop()
        values = self._property(self.root, "_NET_WORKAREA")
        usable = tuple(int(v) for v in values[desktop * 4:desktop * 4 + 4])
        if len(usable) != 4 or usable[2] <= 0 or usable[3] <= 0:
            usable = (0, 0, screen.width_in_pixels, screen.height_in_pixels)
        monitors = self._monitors()
        if not monitors:
            return usable
        point = None
        active = self._property(self.root, "_NET_ACTIVE_WINDOW")
        if active and active[0]:
            try:
                x, y, width, height = self.rectangle(int(active[0]))
                point = (x + width // 2, y + height // 2)
            except WindowUnavailableError:
                pass
        if point is None:
            try:
                pointer = self.root.query_pointer()
                point = (pointer.root_x, pointer.root_y)
            except error.XError:
                point = (usable[0], usable[1])
        monitor = next((r for r in monitors if r[0] <= point[0] < r[0] + r[2]
                        and r[1] <= point[1] < r[1] + r[3]), monitors[0])
        x, y = max(usable[0], monitor[0]), max(usable[1], monitor[1])
        right = min(usable[0] + usable[2], monitor[0] + monitor[2])
        bottom = min(usable[1] + usable[3], monitor[1] + monitor[3])
        return (x, y, right - x, bottom - y) if right > x and bottom > y else monitor

    def find_by_pid(self, pid: int, timeout: float = 8.0) -> int:
        """Find this process's managed top-level window without touching others."""
        if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
            raise ValueError("Expected a positive process ID.")
        if not math.isfinite(timeout) or timeout < 0:
            raise ValueError("Timeout must be finite and nonnegative.")
        deadline = time.monotonic() + timeout
        while True:
            for window_id in self._property(self.root, "_NET_CLIENT_LIST"):
                window = self._window(int(window_id))
                if self._property(window, "_NET_WM_PID") == [pid]:
                    return int(window_id)
            if time.monotonic() >= deadline:
                raise WindowUnavailableError(f"No managed terminal window appeared for process {pid}.")
            time.sleep(min(0.04, max(0.0, deadline - time.monotonic())))

    def list_by_pids(self, pids: Iterable[int]) -> dict[int, int]:
        wanted = set(pids)
        result = {}
        for window_id in self._property(self.root, "_NET_CLIENT_LIST"):
            value = self._property(self._window(int(window_id)), "_NET_WM_PID")
            if value and int(value[0]) in wanted:
                result[int(value[0])] = int(window_id)
        return result

    def decorations(self, window_id: int) -> tuple[int, int, int, int]:
        """Return left, right, top, bottom frame extents (zero for borderless)."""
        values = self._property(self._window(window_id), "_NET_FRAME_EXTENTS")
        return tuple(int(v) for v in values[:4]) if len(values) >= 4 else (0, 0, 0, 0)

    def rectangle(self, window_id: int) -> Rect:
        window = self._window(window_id)
        try:
            geometry = window.get_geometry()
            origin = self.root.translate_coords(window, 0, 0)
            left, right, top, bottom = self.decorations(window_id)
            return (int(origin.x) - left, int(origin.y) - top,
                    int(geometry.width) + left + right, int(geometry.height) + top + bottom)
        except (error.BadWindow, error.BadDrawable) as exc:
            raise WindowUnavailableError(f"Terminal window {window_id} is no longer available.") from exc

    def _move(self, window_id: int, rectangle: Rect):
        x, y, width, height = rectangle
        left, right, top, bottom = self.decorations(window_id)
        if width <= left + right or height <= top + bottom:
            raise ValueError("The requested window cannot contain its decorations.")
        self._send(self._window(window_id), "_NET_MOVERESIZE_WINDOW", [
            X.NorthWestGravity | (15 << 8) | (2 << 12), x, y,
            width - left - right, height - top - bottom,
        ])

    def move(self, window_id: int, rectangle: Sequence[int]):
        self._move(window_id, _rect(rectangle))
        self.display.flush()

    def move_to_desktop(self, window_id: int, desktop: int):
        if isinstance(desktop, bool) or not isinstance(desktop, int) or desktop < 0:
            raise ValueError("Desktop is a zero-based nonnegative index.")
        count = self._property(self.root, "_NET_NUMBER_OF_DESKTOPS")
        if count and desktop >= int(count[0]):
            raise ValueError("The requested desktop does not exist.")
        self._send(self._window(window_id), "_NET_WM_DESKTOP", [desktop, 2, 0, 0, 0])
        self.display.flush()

    def focus(self, window_id: int):
        self._send(self._window(window_id), "_NET_ACTIVE_WINDOW", [2, X.CurrentTime, 0, 0, 0])
        self.display.flush()

    def is_fullscreen(self, window_id: int) -> bool:
        """Read the window manager's fullscreen state for this window."""
        return self._atom("_NET_WM_STATE_FULLSCREEN") in self._property(
            self._window(window_id), "_NET_WM_STATE")

    def fullscreen(self, window_id: int, enabled: bool | None = None) -> bool:
        """Request fullscreen and return its observed state after a bounded wait.

        Omit ``enabled`` to toggle. The window manager owns both the fullscreen
        rectangle and restoration of the prior rectangle. No focus, workspace,
        maximization, or other window state is changed here. If the window
        manager declines the request, the returned state remains unchanged.
        """
        if enabled is not None and not isinstance(enabled, bool):
            raise ValueError("Fullscreen mode must be True, False, or None to toggle.")
        # Detect a closed explicit window rather than silently waiting on it.
        self.rectangle(window_id)
        before = self.is_fullscreen(window_id)
        target = not before if enabled is None else enabled
        if before == target:
            return before
        self._send(self._window(window_id), "_NET_WM_STATE", [
            1 if target else 0, self._atom("_NET_WM_STATE_FULLSCREEN"), 0, 2, 0,
        ])
        self.display.sync()
        deadline = time.monotonic() + 0.5
        while True:
            actual = self.is_fullscreen(window_id)
            if actual == target or time.monotonic() >= deadline:
                return actual
            time.sleep(0.025)

    def is_above(self, window_id: int) -> bool:
        """Read whether the window manager keeps this window above others."""
        return self._atom("_NET_WM_STATE_ABOVE") in self._property(
            self._window(window_id), "_NET_WM_STATE")

    def set_above(self, window_id: int, enabled: bool) -> bool:
        """Set only this window's above state and return the observed result.

        Geometry, fullscreen, desktop and focus stay with the caller. The
        window manager may decline the request; a bounded wait reports its
        actual state rather than assuming the pop-out was pinned.
        """
        if not isinstance(enabled, bool):
            raise ValueError("Always-on-top mode must be True or False.")
        self.rectangle(window_id)
        before = self.is_above(window_id)
        if before == enabled:
            return before
        self._send(self._window(window_id), "_NET_WM_STATE", [
            1 if enabled else 0, self._atom("_NET_WM_STATE_ABOVE"), 0, 2, 0,
        ])
        self.display.sync()
        deadline = time.monotonic() + 0.5
        while True:
            actual = self.is_above(window_id)
            if actual == enabled or time.monotonic() >= deadline:
                return actual
            time.sleep(0.025)

    def _interactive_geometry(self, window_id: int, direction: int):
        # EWMH keyboard operations leave pointer coordinates/button unused.
        # The WM owns arrow-key motion and Enter/Escape completion. This
        # connection never acquires a pointer/keyboard grab or injects keys.
        # https://specifications.freedesktop.org/wm/latest/ar01s04.html
        self.rectangle(window_id)
        self._send(self._window(window_id), "_NET_WM_MOVERESIZE",
                   [0, 0, direction, 0, 2])
        self.display.flush()

    def interactive_move(self, window_id: int):
        """Request the WM's keyboard move for an explicit borderless window.

        The caller chooses focus and exits fullscreen when needed. No geometry
        or fullscreen state is changed here unless the user completes the WM
        interaction. Enter accepts and Escape cancels on supporting desktops.
        """
        self._interactive_geometry(window_id, 10)

    def interactive_resize(self, window_id: int):
        """Request the WM's keyboard resize without changing decorations."""
        self._interactive_geometry(window_id, 9)

    def arrange(self, rectangles: Mapping[int, Sequence[int]], duration: float = 0.22) -> dict[int, Rect]:
        """Ease only the supplied windows toward targets; return observed frames.

        The window manager remains authoritative. A caller can compare returned
        frames with its requested layout rather than assume placement succeeded.
        """
        if not math.isfinite(duration) or not 0 <= duration <= 2:
            raise ValueError("Transition duration must be between zero and two seconds.")
        targets = {window_id: _rect(rectangle) for window_id, rectangle in rectangles.items()}
        if not targets:
            return {}
        starts = {window_id: self.rectangle(window_id) for window_id in targets}
        if duration > 0:
            started = time.monotonic()
            steps = max(1, math.ceil(duration * 30))
            for step in range(1, steps):
                t = step / steps
                eased = t * t * (3 - 2 * t)
                for window_id, target in targets.items():
                    self._move(window_id, tuple(round(a + (b - a) * eased)
                                               for a, b in zip(starts[window_id], target)))
                self.display.flush()
                remaining = started + duration * step / steps - time.monotonic()
                if remaining > 0:
                    time.sleep(remaining)
        for window_id, target in targets.items():
            self._move(window_id, target)
        self.display.sync()
        deadline = time.monotonic() + 0.5
        while True:
            actual = {window_id: self.rectangle(window_id) for window_id in targets}
            matched = all(all(abs(a - b) <= 2 for a, b in zip(actual[window_id], target))
                          for window_id, target in targets.items())
            if matched or time.monotonic() >= deadline:
                return actual
            time.sleep(0.025)

    def snapshot(self, window_id: int, path: str | Path) -> Path:
        """Capture this window's client image only; no resize or visual edits."""
        from PIL import Image
        window = self._window(window_id)
        try:
            geometry = window.get_geometry()
            pixels = window.get_image(0, 0, geometry.width, geometry.height, X.ZPixmap, 0xFFFFFFFF)
        except error.BadWindow as exc:
            raise WindowUnavailableError(f"Terminal window {window_id} is no longer available.") from exc
        if pixels is None or pixels.depth not in (24, 32):
            raise RuntimeError("This display does not provide a supported 24/32-bit window capture.")
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.frombytes("RGB", (geometry.width, geometry.height), pixels.data, "raw", "BGRX").save(path)
        return path

    def close(self):
        if not self._closed:
            self.display.close()
            self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()
