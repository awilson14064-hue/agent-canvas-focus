"""Select wrappers from this release and isolate its runtime from host programs."""

import os
from pathlib import Path
import shutil
import sys


_BIN = Path(__file__).resolve().parents[2] / "runtime" / "bin"
_PREFIX = "AGENT_CANVAS_SAVED_"
_SAVED = (
    "LD_LIBRARY_PATH",
    "PATH",
    "PYTHONHOME",
    "PYTHONPATH",
    "PYTHONNOUSERSITE",
    "GI_TYPELIB_PATH",
    "GDK_BACKEND",
    "GTK_IM_MODULE",
    "GSETTINGS_SCHEMA_DIR",
    "GDK_PIXBUF_MODULE_FILE",
    "FONTCONFIG_FILE",
    "GIO_EXTRA_MODULES",
    "GTK_PATH",
    "XDG_DATA_DIRS",
    "GIO_MODULE_DIR",
)


def host_env():
    """Return the host environment for Kitty or a CLI, leaving Python's intact."""
    env = os.environ.copy()
    for key in _SAVED:
        saved = env.pop(_PREFIX + key, None)
        if saved == "0":
            env.pop(key, None)
        elif saved and saved.startswith("1"):
            env[key] = saved[1:]
    return env


def python_command(fallback="/usr/bin/python3"):
    """The wrapper must run again when Kitty opens a Python pane or hotkey."""
    if sys.platform == "darwin":
        return sys.executable
    path = _BIN / "python"
    return str(path) if path.is_file() else fallback


def kitty_command():
    if sys.platform == "darwin":
        private = (
            Path.home()
            / "Library/Application Support/Agent Canvas Focus/Terminal.noindex/Agent Canvas Focus.app/Contents/MacOS/kitty"
        )
        if private.is_file():
            return private
        for base in (Path.home() / "Applications", Path("/Applications")):
            kitty = base / "kitty.app/Contents/MacOS/kitty"
            if kitty.is_file():
                return kitty
    path = _BIN / "kitty"
    if path.is_file():
        return path
    local = Path.home() / ".local/kitty.app/bin/kitty"
    if local.is_file():
        return local
    return Path(shutil.which("kitty", path=host_env().get("PATH", os.defpath)) or local)
