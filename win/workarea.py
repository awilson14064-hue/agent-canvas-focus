"""Keep the entire group inside the primary monitor, even with auto-hide."""

import ctypes as C
import math
from ctypes import wintypes as W

import pywintypes
import win32api
import win32gui
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication


class AppBarData(C.Structure):
    _fields_ = [
        ("cbSize", W.DWORD),
        ("hWnd", W.HWND),
        ("uCallbackMessage", W.UINT),
        ("uEdge", W.UINT),
        ("rc", W.RECT),
        ("lParam", W.LPARAM),
    ]


def taskbar():
    # ABM_GETTASKBARPOS returns physical pixels and edge 0/1/2/3 (L/T/R/B).
    query = C.WinDLL("shell32").SHAppBarMessage
    query.argtypes = W.DWORD, C.POINTER(AppBarData)
    query.restype = C.c_size_t
    bar = AppBarData(C.sizeof(AppBarData))
    if query(5, C.byref(bar)):
        r = bar.rc
        return bar.uEdge, (r.left, r.top, r.right, r.bottom)
    hwnd = win32gui.FindWindow("Shell_TrayWnd", None)
    if hwnd:
        rect = win32gui.GetWindowRect(hwnd)
        x, y, right, bottom = rect
        screen = win32api.GetMonitorInfo(win32api.MonitorFromPoint((0, 0)))["Monitor"]
        horizontal = right - x > bottom - y
        if horizontal:
            return (1 if y + bottom < screen[1] + screen[3] else 3), rect
        return (0 if x + right < screen[0] + screen[2] else 2), rect


def inset_taskbar(screen, available, scale, bar):
    if not bar:
        return available
    edge, (left, top, right, bottom) = bar
    thickness = (right - left) if edge in (0, 2) else (bottom - top)
    if edge not in range(4) or thickness <= 0:
        return available
    # A hidden bar can sit just outside the desktop. Reserve its full
    # thickness, not the two-pixel strip that happens to be visible.
    inset = math.ceil(thickness / scale)
    if inset < 6:
        inset = 48
    margins = [0, 0, 0, 0]
    margins[edge] = inset if edge < 2 else -inset
    # When auto-hide is off, Windows already excludes the taskbar. Intersect
    # the two rectangles to avoid deducting it a second time.
    return available.intersected(screen.adjusted(*margins))


def workarea():
    screen = QApplication.primaryScreen()
    try:
        bar = taskbar()
    except (OSError, pywintypes.error):
        bar = None
    return inset_taskbar(
        screen.geometry(), screen.availableGeometry(), screen.devicePixelRatio(), bar
    )


def constrain(area, bounds):
    width = min(bounds.width(), area.width())
    height = min(bounds.height(), area.height())
    x = max(bounds.x(), min(area.x(), bounds.x() + bounds.width() - width))
    y = max(bounds.y(), min(area.y(), bounds.y() + bounds.height() - height))
    return QRect(x, y, width, height)
