"""Allow the Focus helper on this workspace's private socket only."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def is_cmd_allowed(pcmd, window, from_socket, extra_data=None):
    if not from_socket or pcmd.get("cmd") != "kitten":
        return False
    p = pcmd.get("payload") or {}
    args = p.get("args") or []
    if not isinstance(p.get("kitten"), str) or p.get("match"):
        return False
    layer = Path(p["kitten"]).parent
    if p["kitten"] != str(layer / "background.py"):
        return False
    if layer != ROOT:
        if (
            sys.platform != "darwin"
            or layer.parent != ROOT
            or not layer.name.isascii()
            or not layer.name.isdecimal()
            or layer.is_symlink()
        ):
            return False
        helper = layer / "background.py"
        if helper.is_symlink() or not helper.is_file():
            return False
        if args == ["close"]:
            return True
        if len(args) == 6 and args[0] == "open" and args[1] in ("activity", "progress"):
            args = ["place", *args[2:]]
    if args in ([str(layer / "layer.png")], [str(layer / "layer.rgba")]):
        return True
    if sys.platform == "darwin":
        if args in (["inspect"], ["focus"]):
            return True
        if len(args) == 5 and args[0] == "place":
            try:
                x, y, w, h = map(int, args[1:])
                return (
                    abs(x) < 32768
                    and abs(y) < 32768
                    and 0 < w < 16384
                    and 0 < h < 16384
                )
            except (ValueError, TypeError):
                return False
    return False
