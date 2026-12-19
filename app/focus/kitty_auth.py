"""Authorize only an exact fixed artwork helper on its own private socket."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent


def is_cmd_allowed(pcmd, window, from_socket, extra_data=None):
    if not from_socket or pcmd.get("cmd") != "kitten":
        return False
    p = pcmd.get("payload") or {}
    return (
        p.get("kitten") == str(ROOT / "background.py")
        and p.get("args") in ([str(ROOT / "layer.png")], [str(ROOT / "layer.rgba")])
        and not p.get("match")
    )
