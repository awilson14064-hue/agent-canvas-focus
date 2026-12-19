"""Persist presentation choices only. No source identifiers or event text."""

import json
import os
from pathlib import Path
import tempfile

DETAILS = (
    "Smooth",
    "ASCII",
    "Letters",
    "Edges",
    "Shade",
    "Half blocks",
    "Quadrants",
    "Sextants",
    "Braille",
    "Octants",
    "Sharp 32",
    "Fine",
    "Fine Sharp",
)
STYLES = ("relay", "orbit", "thread", "phi")
LIGHTS = {"relay": "Circuit", "orbit": "Comet", "thread": "Ripple", "phi": "Comet"}
LAYOUTS = ("Auto", "Keep open", "Focus")
OPTIONS = {
    "background": ("Flow", "Still", "Plain", "Pack"),
    "inner": ("Match", *STYLES),
    "palette": ("Signal", "tide", "ember", "iris"),
    "speed": (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0),
    "strength": (0.5, 1.0, 1.5, 2.0),
    "outer": (True, False),
    "wordmark": ("Beam", "Halo", "Matrix", "Turn", "Checkers", "Tide", "Tilt", "Off"),
    "energy": ("Ambient", "Balanced", "Busy"),
    "react": (True, False),
    "arrangement": ("Single", "Tiles", "Drift"),
    "detail": DETAILS,
    "edge": (*DETAILS, "Match veRn"),
    "light": ("Circuit", "Comet", "Ripple", "Off"),
    "placement": ("Main", "All"),
    "mono": (False, True),
}
DEFAULT = {name: choices[0] for name, choices in OPTIONS.items()}
DEFAULT.update(speed=1.0, strength=1.0, energy="Balanced")
COMMON = {
    "style": STYLES,
    "layout": LAYOUTS,
    "insight": ("Status", "Learn", "Details"),
    "still": (False, True),
    "delay": (12, 4, 30, 0),
    "fps": (24, 15, 30),
}


def valid(value, choices):
    return type(value) is type(choices[0]) and value in choices


def config_file():
    base = os.environ.get("AGENT_CANVAS_SETTINGS")
    if base:
        return Path(base).expanduser().absolute()
    root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return root / "agent-canvas" / "focus.json"


class Preferences:
    def __init__(self, path=None, packed=False):
        self.path = path
        self.looks = {name: dict(DEFAULT, light=LIGHTS[name]) for name in STYLES}
        self.common = {key: values[0] for key, values in COMMON.items()}
        self.common["insight"] = "Learn"
        self.packed = packed
        self.problem = ""
        if not path or not path.is_file():
            return
        try:
            if path.stat().st_size > 16384:
                raise ValueError
            desc = json.loads(path.read_text())
            if not isinstance(desc, dict) or desc.get("version") != 1:
                raise ValueError
            if desc.get("learn") is False:
                self.common["insight"] = "Status"
            for key, choices in COMMON.items():
                if valid(desc.get(key), choices):
                    self.common[key] = desc[key]
            for name, look in self.looks.items():
                data = desc.get("looks", {}).get(name, {})
                for key, choices in OPTIONS.items():
                    if valid(data.get(key), choices):
                        if data[key] != "Pack" or packed:
                            look[key] = data[key]
        except (OSError, ValueError, AttributeError, RecursionError):
            self.problem = "Could not read saved settings. Using built-in choices."

    def save(self):
        if not self.path:
            return
        pending = None
        try:
            self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", dir=self.path.parent, delete=False) as out:
                pending = Path(out.name)
                json.dump(dict(version=1, looks=self.looks, **self.common), out, indent=2)
                out.write("\n")
            pending.replace(self.path)
            self.problem = ""
        except OSError:
            self.problem = "Changes apply now. Could not save settings."
            if pending:
                pending.unlink(missing_ok=True)
