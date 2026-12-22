#!/usr/bin/python3 -B
"""Native Agent Canvas workspace. The director owns the only interactive shell."""

import argparse
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import socket
import struct
from collections import deque
from contextlib import ExitStack
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from companion import demo_frames, open_source
from layout import layout, interpolate_rect
from preferences import (
    LIGHTS,
    STYLES,
    OPTIONS,
    DEFAULT,
    COMMON,
    Preferences,
    config_file,
)
from surface import clock_state, draw, paint, click
from lesson_stream import LessonStream
from portable import python_command

VIEWS = ("activity", "progress")
SHORTCUTS = "gnodmflbhe1234swyukjz"
PREFIX = b"\x1bP@kitty-cmd"
END = b"\x1b\\"


def request(path, message):
    with socket.socket(
        socket.AF_UNIX,
        socket.SOCK_STREAM if sys.platform == "darwin" else socket.SOCK_SEQPACKET,
    ) as s:
        s.settimeout(20 if sys.platform == "darwin" else 4)
        s.connect(str(path))
        s.sendall(message.encode())
        if sys.platform == "darwin":
            s.shutdown(socket.SHUT_WR)
            with s.makefile("rb") as stream:
                return json.loads(stream.read(1048576))
        return json.loads(s.recv(131072))


def pane(mode):
    import termios
    import tty
    from panels import PanelView

    panel = PanelView() if mode == "progress" else None
    address = os.environ["CANVAS_VIEW_SOCKET"]
    # A one-shot request belongs only to this controller's private directory.
    gallery_request = Path(address).with_name("open-gallery")
    start_gallery = panel is not None and gallery_request.is_file()
    if start_gallery:
        panel.panel = "Guide"
        panel.guide = "grid"
    old = termios.tcgetattr(0)
    previous = []
    snap = None
    tick = 0.0
    try:
        tty.setcbreak(0)
        os.write(1, b"\033[?1049h\033[?25l\033[?7l\033[?1000h\033[?1006h")
        while True:
            quiet = previous and (
                snap["still"] or snap["paused"] or clock_state(snap) != "working"
            )
            ready = select.select([0], [], [], 0.2 if quiet else 0.075)[0]
            key = ""
            if ready:
                char = os.read(0, 128)
                if not char:
                    break
                if len(char) == 1:
                    key = char.decode("ascii", "ignore").lower()
                elif previous:
                    key = click(mode, snap, *os.get_terminal_size(1), char)
            if panel:
                key = panel.route(key, snap, *os.get_terminal_size(1))
            now = time.monotonic()
            if not previous or now >= tick or key:
                snap = request(address, mode + ":" + key)
                if not snap or key == "q":
                    break
                tick = now + (0.14 if mode != "main" else 0.26)
            if panel:
                snap = panel.present(snap)
            size = os.get_terminal_size(1)
            phase = snap["phase"]
            if not snap["still"] and not snap["paused"]:
                phase += max(0.0, now - snap["sampleTime"]) * snap["speed"]
            rows = draw(mode, snap, *size, phase)
            paint(rows, previous)
            if start_gallery and not snap["history"] and not snap["settings"]:
                if snap["lower"] == "Guide" and snap["guide"] == "grid":
                    gallery_request.unlink(missing_ok=True)
                start_gallery = False
            previous = rows
    except (BrokenPipeError, ConnectionError, FileNotFoundError, KeyboardInterrupt):
        pass
    finally:
        os.write(1, b"\033[?1000l\033[?1006l\033[0m\033[?7h\033[?25h\033[?1049l")
        termios.tcsetattr(0, termios.TCSADRAIN, old)


class Session:
    def __init__(self, source, args, prefs=None, *, clock=time.monotonic):
        self.source = source
        self.clock = clock
        self.epoch = clock()
        self.example = demo_frames()
        self.lessons = LessonStream()
        self.demo = args.demo
        self.prefs = prefs or Preferences()
        for key, value in self.prefs.common.items():
            setattr(self, key, value)
        self.style = args.style or self.style
        self.packed = bool(args.pack)
        if self.packed:
            self.prefs.looks[self.style]["background"] = "Pack"
        self.load_look()
        if args.still:
            self.still = True
        if args.hold:
            self.layout = "Keep open"
        self.watch = args.watch
        self.panel = None
        self.history = False
        self.review = None
        self.phase = 0.0
        self.border_position = 0.0
        self.border_rate = None
        self.travel = 0.0
        self.travel_rate = 0.0
        self.last = self.epoch
        self.paused = self.settings = False
        self.page = self.index = 0
        self.due = self.epoch + 3
        self.prose = True
        self.stopped_at = None
        self.manual = {}
        self.poll_at = 0
        self.observed = None
        self.pulses = deque(maxlen=3)
        self.live = dict(source="Director", health="unlinked", frames=[], prose=False)
        self.data = {}

    @property
    def hold(self):
        return self.layout == "Keep open"

    def load_look(self):
        for key, value in self.prefs.looks[self.style].items():
            setattr(self, key, value)

    def choose(self, name, value):
        choices = COMMON.get(name) or OPTIONS.get(name)
        if not choices or value not in choices or (value == "Pack" and not self.packed):
            return
        setattr(self, name, value)
        if name in COMMON:
            self.prefs.common[name] = value
        else:
            self.prefs.looks[self.style][name] = value
        if name == "layout":
            self.review = None
            self.manual.clear()
        if name == "style":
            self.load_look()
        self.prefs.save()

    def update(self, now):
        import shell_art

        step = (
            0.0 if self.paused or self.still else max(0.0, now - self.last) * self.speed
        )
        self.phase += step
        self.last = now
        if not self.paused:
            if self.demo:
                if now >= self.due and self.index < len(self.example) - 2:
                    self.index += 1
                    self.due = now + 3.5
                frames = self.example[: self.index + 1]
                info = dict(
                    source="Demo",
                    health="connected",
                    frames=frames,
                    prose=True,
                    peers=[f for f in frames if f["peer"]][-1:],
                )
            else:
                if now >= self.poll_at:
                    self.live = self.source.snapshot()
                    self.poll_at = now + 0.85
                info = self.live
            self.info = info
        info = self.info
        frame = (info["frames"] or [{}])[-1]
        # Integrate the distance already travelled. Changing energy or task
        # state changes future motion without teleporting a crest mid-curve.
        state = "idle" if info["health"] == "unlinked" else clock_state(info)
        rate, _ = shell_art._motion(1.0, False, state, self.energy)
        self.border_position += step * (self.border_rate or rate)
        self.border_rate = rate
        # Only confirmed work advances the stripe. The ambient rails keep
        # their own clock while waiting, idle, disconnected or finished.
        self.travel += step * self.travel_rate
        self.travel_rate = rate if state == "working" else 0.0
        key = (self.demo, info.get("revision"), frame.get("seq"))
        if key != self.observed:
            if (
                self.observed
                and self.observed[:2] == key[:2]
                and not self.still
                and self.react
            ):
                kind = frame.get("kind")
                if state != "working" or kind in ("start", "unknown"):
                    self.pulses.clear()
                elif kind and kind != "collapse":
                    tool = kind in {
                        "command",
                        "read",
                        "search",
                        "tool",
                        "edit",
                        "check",
                    }
                    self.pulses.append(("activity" if tool else "progress", self.phase))
            else:
                self.pulses.clear()
            if (
                frame.get("kind") == "start"
                or not frame
                or self.observed
                and key[1] != self.observed[1]
                or self.observed
                and any(
                    f.get("kind") == "start" and f["seq"] > (self.observed[2] or 0)
                    for f in info["frames"]
                )
            ):
                self.manual.clear()
                self.review = None
            self.observed = key
            self.stopped_at = now if frame.get("state") == "complete" else None
        fold = (
            self.delay
            and self.stopped_at is not None
            and info["health"] == "connected"
            and (frame.get("kind") == "collapse" or now - self.stopped_at >= self.delay)
        )
        if not self.paused:
            self.folded = bool(fold)
        can_text = bool(info.get("prose"))
        self.data = dict(
            info,
            style=self.style,
            epoch=self.epoch,
            still=self.still,
            mono=self.mono,
            settings=self.settings,
            page=self.page,
            paused=self.paused,
            demo=self.demo,
            layout=self.layout,
            inner=self.inner,
            palette=self.palette,
            packed=self.packed,
            phase=self.phase,
            sampleTime=now,
            borderPhase=self.border_position / rate,
            travel=self.travel,
            velocity=self.travel_rate,
            watch=self.watch,
            problem=self.prefs.problem,
            learn=self.insight != "Status",
            insight=self.insight,
            details=self.insight == "Details",
            history=self.history,
            review=self.review,
            wordmark=self.wordmark,
            detail=self.detail,
            edge=self.edge,
            light=self.light,
            placement=self.placement,
            outer=self.outer,
            energy=self.energy,
            arrangement=self.arrangement,
            react=self.react,
            pixelRails=True,
            background=self.background,
            speed=self.speed,
            strength=self.strength,
            delay=self.delay,
            fps=self.fps,
            hold=self.hold,
            can_text=can_text,
            prose=can_text and self.prose,
        )
        if not self.data["prose"]:
            self.data["frames"] = [dict(event, public="") for event in info["frames"]]
            self.data["lastUpdate"] = None
            self.data["peers"] = [
                dict(event, public="") for event in info.get("peers", [])
            ]
        # One held lesson drives both diagrams, independent of pane polling.
        self.data = self.lessons.present(self.data, now)
        return self.data

    def wanted(self):
        frame = (self.data["frames"] or [{}])[-1]
        return [
            name
            for name in VIEWS
            if (name == "activity" and self.review is not None)
            or (name == "progress" and self.settings)
            or self.manual.get(
                name,
                self.hold
                or (
                    self.layout == "Auto" and not self.folded and frame.get(name, False)
                ),
            )
        ]

    def review_action(self, seq):
        frames = self.data["frames"] + self.data.get("peers", [])
        match = next((f for f in frames if f.get("seq") == seq), None)
        if match:
            self.history = False
            self.settings = False
            self.review = {
                k: match[k]
                for k in (
                    "kind",
                    "state",
                    "time",
                    "seq",
                    "toolName",
                    "callDetail",
                    "peer",
                    "durationMs",
                    "exitCode",
                    "outcome",
                )
                if k in match
            }

    def key(self, sender, key):
        if key.startswith("set/"):
            _, name, idx = key.split("/", 2) if key.count("/") == 2 else ("", "", "")
            options = COMMON.get(name) or OPTIONS.get(name)
            if options and idx.isdecimal() and int(idx) < len(options):
                self.choose(name, options[int(idx)])
        elif key.startswith("review/") and key[7:].isdecimal():
            self.review_action(int(key[7:]))
        elif key == "x":
            self.review = None
        elif key in ("y", ".", ","):
            names = OPTIONS["detail"]
            step = -1 if key == "," else 1
            self.choose("detail", names[(names.index(self.detail) + step) % len(names)])
        elif key == "w":
            names = OPTIONS["wordmark"]
            self.choose(
                "wordmark", names[(names.index(self.wordmark) + 1) % len(names)]
            )
        elif key in ("u", "k", "j", "z"):
            preference = {"u": "energy", "k": "arrangement", "j": "edge", "z": "light"}[
                key
            ]
            values = OPTIONS[preference]
            self.choose(
                preference,
                values[(values.index(getattr(self, preference)) + 1) % len(values)],
            )
        elif key == "reset":
            self.prefs.looks[self.style] = dict(DEFAULT, light=LIGHTS[self.style])
            self.load_look()
            self.prefs.save()
        elif key in ("1", "2", "3", "4"):
            self.choose("style", STYLES[int(key) - 1])
        elif key == "g":
            self.choose("style", STYLES[(STYLES.index(self.style) + 1) % len(STYLES)])
        elif key in ("o", "s"):
            self.panel = "studio" if key == "s" else "settings"
        elif key == "?":
            self.settings = not self.settings
            self.page = 0
        elif key in ("[", "]"):
            if self.settings:
                self.page = (self.page + (1 if key == "]" else -1)) % 120
            elif self.data["frames"]:
                ids = [f["seq"] for f in self.data["frames"]]
                now = self.review["seq"] if self.review else ids[-1] + 1
                seek = (
                    [n for n in ids if n < now]
                    if key == "["
                    else [n for n in ids if n > now]
                )
                if seek:
                    self.review_action(seek[-1] if key == "[" else seek[0])
                elif key == "]":
                    self.review = None
        elif key == "m":
            self.choose("still", not self.still)
        elif key == "c":
            self.choose("mono", not self.mono)
        elif key == "h":
            self.history = not self.history
            self.settings = False
            self.manual["progress"] = True
        elif key == "l":
            modes = COMMON["insight"]
            self.choose("insight", modes[(modes.index(self.insight) + 1) % len(modes)])
        elif key == "e":
            self.choose("outer", not self.outer)
        elif key == "b":
            names = ["Flow", "Still", "Plain"] + (["Pack"] if self.packed else [])
            self.choose(
                "background", names[(names.index(self.background) + 1) % len(names)]
            )
        elif key in ("+", "=", "-"):
            self.choose(
                "speed",
                min(2.0, max(0.25, self.speed + (-0.25 if key == "-" else 0.25))),
            )
        elif key == "i":
            self.choose(
                "strength", {1.0: 1.5, 1.5: 2.0, 2.0: 0.5, 0.5: 1.0}[self.strength]
            )
        elif key == "v":
            self.prose = not self.prose
        elif key == "f":
            self.choose("layout", "Auto" if self.hold else "Keep open")
        elif key == "t":
            choices = COMMON["delay"]
            self.choose(
                "delay", choices[(choices.index(self.delay) + 1) % len(choices)]
            )
        elif key == " ":
            self.paused = not self.paused
            self.due = self.clock() + 3
        elif key == "d":
            self.review = None
            self.demo = not self.demo
            self.paused = False
            self.settings = False
            self.index = 0
            self.due = self.clock() + 3
            self.manual.clear()
            self.poll_at = 0
        elif key == "r":
            self.review = None
            self.demo = True
            self.paused = False
            self.index = 0
            self.due = self.clock() + 3
        elif key in ("a", "p", "q"):
            view = sender if key == "q" else ("activity" if key == "a" else "progress")
            self.manual[view] = view not in self.wanted() if key != "q" else False
            if view == "activity":
                self.review = None
            if view == "progress":
                self.settings = False
        elif key == "n":
            show = len(self.wanted()) < 2
            self.review = None
            self.settings = False
            self.manual = {name: show for name in VIEWS}


def stripe_visible(view):
    return (
        view["light"] != "Off"
        and not view["still"]
        and not view["paused"]
        and clock_state(view) == "working"
    )


def travel_clock(view, phase):
    return view["travel"] + (phase - view["phase"]) * view["velocity"]


def border_clock(view, phase):
    import shell_art

    state = "idle" if view["health"] == "unlinked" else clock_state(view)
    return shell_art._motion(
        view["borderPhase"] + phase - view["phase"],
        view["still"],
        state,
        view["energy"],
    )[0]


def phi_active(view):
    inner = view["style"] if view["inner"] == "Match" else view["inner"]
    return inner == "phi" and view["background"] in ("Flow", "Still")


def render_shell(rect, view, targets, phase, pack=None, role="main"):
    import edge_glyphs
    import chase

    passive = role != "main"
    import shell_art
    import dynamics
    from PIL import Image

    width, height = rect[2:]
    scale = min(
        1, (850 if passive else 1360) / width, (560 if passive else 920) / height
    )
    if sys.platform == "darwin":
        scale = min(1, 8192 / max(width, height), (16777216 / (width * height)) ** 0.5)
    width, height = max(160, round(width * scale)), max(110, round(height * scale))
    state = clock_state(view)
    if view["health"] == "unlinked":
        state = "idle"
    border_time = view["borderPhase"] + (phase - view["phase"])
    style, mono = view["style"], view["mono"]
    static = view["still"]
    palette = None if view["palette"] == "Signal" else view["palette"]
    inner = style if view["inner"] == "Match" else view["inner"]

    def base_frame(border_time):
        image = shell_art.render(
            style,
            width,
            height,
            border_time,
            state,
            static,
            mono,
            targets,
            palette=palette,
            energy=view["energy"],
        )
        if view["background"] == "Pack" and pack:
            image = shell_art.composite_field(
                image, pack.frame(phase, static), mono=mono
            )
        elif view["background"] in ("Flow", "Still") and not phi_active(view):
            image = shell_art.field(
                image,
                inner,
                border_time,
                state,
                static or view["background"] == "Still",
                mono,
                view["strength"],
                palette=palette,
                energy=view["energy"],
                in_place=True,
            )
        if view["outer"]:
            image = shell_art.draw_outer(
                image,
                style,
                border_time,
                state,
                static,
                mono,
                targets,
                palette=palette,
                energy=view["energy"],
                in_place=True,
            )
        return image

    if (
        sys.platform == "darwin"
        and view.get("macPlayback")
        and not static
        and view["background"] != "Pack"
    ):
        import mac_views

        key = (
            width,
            height,
            style,
            state,
            mono,
            tuple(targets),
            palette,
            inner,
            view["energy"],
            view["strength"],
            view["outer"],
            view["background"],
        )
        image = mac_views.backing(key, border_time, base_frame)
    else:
        image = base_frame(border_time)
    if passive:
        image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if phi_active(view):
        import phi_scene

        # Phi uses a y-up field with its own phase per pane. Mirror only the
        # rails above, so the spirals keep their handedness on the right.
        t = 0 if view["background"] == "Still" else border_clock(view, phase)
        colors = shell_art._colors(style, state, palette, mono)
        phi_scene.paint(image, t, role, colors, view["strength"])
    if not passive:
        dynamics.react(image, view, targets, phase, state, palette)
    if view["wordmark"] != "Off" and (not passive or view["placement"] == "All"):
        image = dynamics.arrangement(
            image,
            view["arrangement"],
            view["wordmark"],
            phase,
            state=state,
            still=static,
            mono=mono,
            strength=view["strength"],
            palette=palette,
            detail=view["detail"],
        )
    clock = border_clock(view, phase)
    if view["edge"] != "Smooth":
        detail = view["detail"] if view["edge"] == "Match veRn" else view["edge"]
        edge_glyphs.apply(image, detail, clock, mono)
    if stripe_visible(view) and not view.get("gpuRails"):
        chase.draw(
            image,
            style,
            travel_clock(view, phase),
            state,
            rail_phase=clock,
            mode=view["light"],
            energy=view["energy"],
            role=role,
            routes=view.get("routes", ()),
            targets=targets,
            mono=mono,
            palette=palette,
            still=static,
        )
    return image


def seed_frame(folder, *args, **kwargs):
    if args[1].get("gpuRails"):
        # The native window already has the correct clear color.
        return
    render_shell(*args, **kwargs).save(folder / "layer.png", compress_level=1)


def prepare_pixels(*args):
    if args[1].get("gpuRails"):
        return (2, 2), bytes((3, 8, 17, 255)) * 4
    image = render_shell(*args)
    # Pillow RGB stores a fourth padding byte internally. Color tables,
    # masked pastes and glyphs may leave it zero. Force opaque alpha here.
    return image.size, image.convert("RGBA").tobytes()


def present(location, prepared, present_at):
    """A blocked presentation cannot delay an adjacent pane sharing the pixels."""
    (width, height), rgba = prepared.result()
    if (
        sys.platform == "darwin"
        and (location / "window.json").exists()
        and not (location / "fallback").exists()
    ):
        from mac_views import write_frame

        path = write_frame(location, width, height, rgba)
        if present_at > time.monotonic():
            time.sleep(max(0, present_at - time.monotonic()))
        try:
            deliver(location, path)
            return time.monotonic()
        except RuntimeError:
            (location / "fallback").touch()
    if not (location / "fallback").exists():
        path = location / "layer.rgba"
        pending = location / "new.rgba"
        fd = os.open(
            pending, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600
        )
        with os.fdopen(fd, "wb") as stream:
            stream.write(struct.pack("<II", width, height))
            stream.write(rgba)
        pending.replace(path)
        remaining = present_at - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)
        try:
            deliver(location, path)
            return time.monotonic()
        except RuntimeError:
            (location / "fallback").touch()
    from PIL import Image

    tmp = location / "new.png"
    Image.frombytes("RGBA", (width, height), rgba).convert("RGB").save(
        tmp, compress_level=1
    )
    tmp.replace(location / "layer.png")
    deliver(location, location / "layer.png")
    return time.monotonic()


def deliver(folder, path):
    body = {
        "cmd": "kitten",
        "version": [0, 50, 0],
        "payload": {"kitten": str(folder / "background.py"), "args": [str(path)]},
    }
    if sys.platform == "darwin" and folder.name.isdecimal():
        folder = folder.parent
    until = time.monotonic() + 0.6
    while not (folder / "kitty.sock").exists() and time.monotonic() < until:
        time.sleep(0.025)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(2.5)
        s.connect(str(folder / "kitty.sock"))
        s.sendall(PREFIX + json.dumps(body).encode() + END)
        s.shutdown(socket.SHUT_WR)
        data = b""
        while END not in data and len(data) < 8192:
            part = s.recv(4096)
            if not part:
                break
            data += part
    if not data:
        raise ConnectionError("Window closed during presentation")
    reply = json.loads(data.split(PREFIX)[-1].split(END)[0])
    if not reply.get("ok") or reply.get("data") is False:
        raise RuntimeError(
            "Kitty rejected background: " + str(reply.get("error", ""))[:160]
        )


def delivery_summary(samples, now):
    """Acknowledged Kitty frame cadence, independent of monitor refresh."""
    if len(samples) < 5 or now - samples[-1] > 2:
        return "Waiting for frames"
    times = list(samples)[-121:]
    gaps = sorted(1000 * (b - a) for a, b in zip(times, times[1:]))
    duration = times[-1] - times[0]
    if duration <= 0:
        return "Waiting for frames"
    return f"Main view   {len(gaps) / duration:.1f} fps   ·   95% of gaps within {gaps[int(0.95 * len(gaps))]:.0f} ms"


def frame_deadline(now, deadline, interval, busy):
    """Allow a small overrun without dropping the entire following frame."""
    if now < deadline:
        return deadline
    if busy and now - deadline < 0.24 * interval:
        return deadline
    return deadline + interval if now - deadline < interval * 0.55 else now + interval


def view_inactive(data, phase, name):
    import chase

    return data["placement"] != "All" and (
        not stripe_visible(data)
        or chase.visiting(travel_clock(data, phase), data.get("routes", ())) != name
    )


def frame_rect(rect, side=False):
    """Kitty window geometry is in points, its image surface is in pixels."""
    if sys.platform != "darwin":
        return rect
    from mac_views import backing_scale

    x, y, w, h = rect
    quality = os.environ.get("FOCUS_QUALITY", "balanced")
    # Cap only the animated image. Terminal content uses native cells.
    if quality in ("retina", "metal"):
        scale = backing_scale
    elif quality == "1x":
        scale = 1
    else:
        scale = min(1, (340 if side else 560) / max(w, h))
    return x, y, round(w * scale), round(h * scale)


def geometry(area, views):
    return layout(area, ["main", *views], gap=12)


def move(manager, processes, current, target, still):
    steps = 1 if still else 9
    for step in range(1, steps + 1):
        for name, rect in target.items():
            if name in processes and current.get(name) != rect:
                dest = interpolate_rect(current.get(name, rect), rect, step / steps)
                manager.place(processes[name], dest)
        if step < steps:
            time.sleep(0.016)


def serve(args, folder, server):
    from kitty_views import open_view, open_shell, OwnedWindows
    from windows import WindowManager

    if sys.platform == "darwin":
        import mac_views

        # AppKit can re-register the old chooser PID when NSScreen loads.
        from AppKit import NSApplication, NSApplicationActivationPolicyAccessory

        NSApplication.sharedApplication().setActivationPolicy_(
            NSApplicationActivationPolicyAccessory
        )
        area = mac_views.workarea()
        OwnedWindows = mac_views.manager(OwnedWindows)
    else:
        with WindowManager() as wm:
            area = wm.workarea()
    import chase
    from pack import LocalPack

    pack = LocalPack(args.pack) if args.pack else None
    auto = None
    if args.program and not (args.codex or args.claude or args.director or args.demo):
        from auto_source import AutoSource, supports, local_program

        if supports(args.program):
            args.program = local_program(args.program)
            auto = AutoSource(args.program, args.public_updates)
    source = auto or open_source(args)
    session = Session(source, args, Preferences(config_file(), bool(pack)))
    metal = (
        sys.platform == "darwin"
        and os.environ.get("FOCUS_QUALITY") == "metal"
        and (HERE.parents[1] / "mac/Rails.dylib").is_file()
    )
    last_rails = None
    data = session.update(time.monotonic())
    socket_path = folder / "events.sock"
    server.bind(str(socket_path))
    server.listen(10)
    if getattr(args, "gallery", False):
        (folder / "open-gallery").touch()
        session.manual["progress"] = True
    env = {"CANVAS_VIEW_SOCKET": str(socket_path)}
    for src, dst in [
        ("background_kitten.py", "background.py"),
        ("kitty_auth.py", "auth.py"),
    ]:
        shutil.copyfile(HERE / src, folder / dst)
    if sys.platform == "darwin":
        # The helper launches only the two fixed local view commands.
        with (folder / "background.py").open("a") as f:
            f.write(
                f"\nPANE_COMMAND = {[sys.executable, '-B', str(HERE / 'native.py'), '--pane']!r}\n"
            )
    shutil.copyfile(HERE / "key.py", folder / "key.py")
    key_python = python_command()
    keys = {
        f"ctrl+shift+{k}": [key_python, "-B", str(folder / "key.py"), k]
        for k in SHORTCUTS
    }
    keys["ctrl+shift+space"] = [key_python, "-B", str(folder / "key.py"), "pause"]
    names = session.wanted()
    if area[2] < 690 or area[3] < 415:
        raise RuntimeError("Agent Canvas needs at least 690 by 415 pixels")
    places = geometry(area, names)
    program = args.program or [
        "/bin/bash",
        "--rcfile",
        str(HERE / "shellrc.bash"),
        "-i",
    ]
    env["CANVAS_NOTE"] = (
        "Simulated updates · D switches source"
        if args.demo
        else "Read-only updates from " + data["source"]
        if data["health"] == "connected"
        else "Local shell · N opens the views · D plays a demo"
    )
    data["routes"] = tuple(names)
    data["gpuRails"] = metal
    main_box = places["main"]
    initial_targets = tuple(
        (places[n][1] + places[n][3] * 0.5 - main_box[1]) / main_box[3] for n in names
    )
    seed_frame(folder, frame_rect(main_box), data, initial_targets, 0, pack=pack)
    manager = OwnedWindows()
    layers = {"main": folder}
    os.chdir(args.cwd or Path.home())
    if args.watch:
        main = open_view("main", places["main"], env=env, layer=folder, solid=metal)
    else:
        main = open_shell(
            program,
            places["main"],
            env=env,
            listen_path=folder / "kitty.sock",
            image_path=None if metal else folder / "layer.png",
            bindings=keys,
        )
    if sys.platform == "darwin":
        manager.host = main
    if auto:
        auto.attach(main)
    controls = None
    processes = {"main": main}
    try:
        manager.place(main, places["main"])
        # Each finished worker wakes the scheduler. Slow acknowledgements
        # cannot force other windows to wait or miss a complete frame slot.
        with ExitStack() as stack:
            notify, wake = (stack.enter_context(sock) for sock in socket.socketpair())
            gl = None
            if sys.platform.startswith("linux"):
                import linux_gl
                import mac_rails

                gl = linux_gl.start(stack)
            pool = stack.enter_context(ThreadPoolExecutor(max_workers=3))
            senders = stack.enter_context(ThreadPoolExecutor(max_workers=3))

            def finished(_job):
                notify.send(b".")

            jobs = {}
            retired = []
            next_frame = {name: 0.0 for name in ("main", *VIEWS)}
            last_frame = {}
            receipts = {}
            failed = set()
            generation = 0
            cadence = {name: deque(maxlen=241) for name in ("main", *VIEWS)}
            interval = 1 / session.fps
            check_desktop = 0
            check_stack = 0
            visible = True
            while main.poll() is None and not (
                sys.platform == "darwin" and (folder / "closed").exists()
            ):
                now = time.monotonic()
                for name in VIEWS:
                    if name in processes and processes[name].poll() is not None:
                        del processes[name]
                        retired.append((layers.pop(name), jobs.get(name)))
                        session.key(name, "q")
                data = session.update(now)
                if session.panel:
                    if controls is not None and controls.poll() is None:
                        controls.terminate()
                        controls.wait(timeout=2)
                    controls = subprocess.Popen(
                        [
                            python_command(sys.executable),
                            "-B",
                            str(
                                HERE
                                / (
                                    "mac_ui.py"
                                    if sys.platform == "darwin"
                                    else "controls.py"
                                )
                            ),
                            str(socket_path),
                            session.panel,
                        ]
                    )
                    session.panel = None
                wanted = session.wanted()
                if ["main", *wanted] != list(places) or any(
                    n not in processes for n in wanted
                ):
                    for name in VIEWS:
                        if name in processes and name not in wanted:
                            manager.close(processes.pop(name))
                            retired.append((layers.pop(name), jobs.get(name)))
                    target = geometry(area, wanted)
                    move(manager, processes, places, target, session.still)
                    places = target
                    for name in wanted:
                        if name not in processes:
                            generation += 1
                            layer = folder / str(generation)
                            layer.mkdir(mode=0o700)
                            layers[name] = layer
                            for src in ("auth.py", "background.py"):
                                shutil.copyfile(folder / src, layer / src)
                            seed_frame(
                                layer,
                                frame_rect(places[name], True),
                                dict(data, routes=tuple(wanted), gpuRails=metal),
                                (0.5,),
                                session.phase,
                                pack,
                                name,
                            )
                            if sys.platform == "darwin":
                                proc = manager.open_pane(name, layer, places[name])
                            else:
                                proc = open_view(
                                    name, places[name], env=env, layer=layer
                                )
                            processes[name] = proc
                            manager.place(proc, places[name])
                            manager.restore_director(main, proc)
                for location, pending in list(retired):
                    if pending is None or pending.done():
                        if sys.platform == "darwin":
                            mac_views.release(location)
                        shutil.rmtree(location, ignore_errors=True)
                        retired.remove((location, pending))
                for name, job in list(jobs.items()):
                    if job.done():
                        del jobs[name]
                        location = receipts.pop(name)
                        if layers.get(name) != location:
                            last_frame.pop(name, None)
                            failed.discard(name)
                            continue
                        try:
                            stamp = job.result()
                            samples = cadence[name]
                            if samples and stamp - samples[-1] > 2:
                                samples.clear()
                            samples.append(stamp)
                            if name in failed:
                                print(
                                    name,
                                    "delivery recovered",
                                    file=sys.stderr,
                                    flush=True,
                                )
                                failed.discard(name)
                        except Exception as exc:
                            if gl and isinstance(exc, linux_gl.RenderError):
                                print("OpenGL stopped, using CPU artwork:", exc, file=sys.stderr)
                                gl = None
                                last_frame.clear()
                                continue
                            if name not in processes or main.poll() is not None:
                                continue
                            if sys.platform.startswith("linux") and isinstance(exc, ConnectionError):
                                # Kitty can close its control socket just before
                                # its process exits. Keep real disconnects visible.
                                try:
                                    processes[name].wait(timeout=0.1)
                                except subprocess.TimeoutExpired:
                                    pass
                                else:
                                    continue
                            if (
                                isinstance(exc, ConnectionError)
                                and not (location / "kitty.sock").exists()
                            ):
                                continue
                            if name not in failed:
                                print(
                                    name, "artwork:", exc, file=sys.stderr, flush=True
                                )
                            failed.add(name)
                            last_frame.pop(name, None)
                signature = (
                    session.style,
                    session.mono,
                    session.still,
                    session.paused,
                    session.outer,
                    session.background,
                    session.strength,
                    session.inner,
                    session.wordmark,
                    session.detail,
                    session.placement,
                    session.energy,
                    session.light,
                    session.edge,
                    session.react,
                    session.arrangement,
                    session.palette,
                    clock_state(data),
                    tuple(wanted),
                    data["health"],
                )
                if now >= check_stack:
                    manager.sync_stack(processes)
                    check_stack = now + 0.04
                rail_key = (
                    signature,
                    session.speed,
                    generation,
                    session.pulses[-1] if session.pulses else None,
                )
                if metal and (now >= check_desktop or last_rails != rail_key):
                    import mac_rails

                    last_rails = rail_key
                    mac_rails.publish(
                        folder, data, places, session, stripe_visible(data)
                    )
                    check_desktop = now
                if now >= check_desktop:
                    was_visible = visible
                    visible = manager.visible(main)
                    check_desktop = now + (0.75 if visible else 0.18)
                    if visible and not was_visible:
                        for samples in cadence.values():
                            samples.clear()
                if metal and (folder / "rails-error").exists():
                    metal = False
                    os.environ["FOCUS_QUALITY"] = "balanced"
                    print(
                        "Metal stopped, using Balanced:",
                        (folder / "rails-error").read_text(),
                        file=sys.stderr,
                    )
                animated = visible and not (session.still or session.paused)
                now = time.monotonic()
                accelerated = (
                    metal
                    and (folder / "rails-active").exists()
                    and data["edge"] == "Smooth"
                    and data["background"] != "Pack"
                )
                use_gl = gl and data["edge"] == "Smooth" and data["background"] != "Pack"
                interval = 1 / (60 if use_gl else session.fps)
                if accelerated:
                    # Both center and border are now native. Only clear a previous
                    # CPU background once when switching back from fallback.
                    signature = ("metal",)
                pending = []
                for name in places:
                    if name in jobs or not visible:
                        continue
                    if accelerated and name not in last_frame:
                        last_frame[name] = signature
                    changed = last_frame.get(name) != signature
                    if name in failed and now < next_frame[name]:
                        continue
                    if changed or (
                        animated and not accelerated and now >= next_frame[name]
                    ):
                        pending.append(name)
                if pending:
                    rect = places["main"]
                    targets = tuple(
                        (places[n][1] + places[n][3] * 0.5 - rect[1]) / rect[3]
                        for n in wanted
                    )
                    data.update(
                        routes=tuple(wanted),
                        pulses=() if accelerated else tuple(session.pulses),
                        macPlayback=sys.platform == "darwin" and not accelerated,
                        gpuRails=accelerated,
                    )
                    if use_gl:
                        uniforms = mac_rails.parameters(data, places, session, stripe_visible(data))
                while pending:
                    name = pending.pop(0)
                    place = places[name]
                    side = name != "main"
                    # All panes use the same clock. One in-flight frame per
                    # socket, and no queue of out-of-date positions.
                    limit = 0.32 if name in failed else interval
                    if (
                        sys.platform == "darwin"
                        and name not in failed
                        and side
                        and view_inactive(data, phase=session.phase, name=name)
                    ):
                        limit = max(limit, 0.14)
                    due = frame_deadline(now, next_frame[name], limit, False)
                    if signature != last_frame.get(name):
                        due = now + limit
                    present_at = (
                        due - (0.64 if sys.platform == "darwin" else 0.42) * limit
                        if animated and not accelerated and name not in failed
                        else now
                    )
                    phase = (
                        session.phase + (present_at - session.last) * session.speed
                        if animated
                        else session.phase
                    )
                    # Share only identical artwork. During a visit the light
                    # belongs to one side, which needs its own painted frame.
                    distinct = (
                        side
                        and stripe_visible(data)
                        and chase.visiting(travel_clock(data, phase), tuple(wanted))
                        is not None
                    )
                    twins = [
                        n
                        for n in pending
                        if side
                        and not use_gl
                        and not distinct
                        and not phi_active(data)
                        and frame_rect(places[n], True)[2:]
                        == frame_rect(place, True)[2:]
                    ]
                    for n in twins:
                        pending.remove(n)
                    if use_gl:
                        renderer_pool, renderer = gl
                        pane_uniforms = uniforms[("main", *VIEWS).index(name)]
                        params = linux_gl.timed_parameters(
                            pane_uniforms, linux_gl.frame_size(place), present_at - data["sampleTime"]
                        )
                        prepared = renderer_pool.submit(renderer.render, params)
                    else:
                        prepared = pool.submit(
                            prepare_pixels,
                            frame_rect(place, side),
                            data,
                            (0.5,) if side else targets,
                            phase,
                            pack,
                            name,
                        )
                    for pane_name in (name, *twins):
                        future = senders.submit(
                            present, layers[pane_name], prepared, present_at
                        )
                        future.add_done_callback(finished)
                        receipts[pane_name] = layers[pane_name]
                        jobs[pane_name] = future
                        last_frame[pane_name] = signature
                        next_frame[pane_name] = due
                timeout = 0.05
                if animated and not accelerated:
                    timeout = min(
                        [timeout]
                        + [
                            max(0.001, next_frame[n] - time.monotonic())
                            for n in places
                            if n not in jobs
                        ]
                    )
                ready = select.select([server, wake], [], [], timeout)[0]
                if wake in ready:
                    wake.recv(4096)
                if server in ready:
                    client, _ = server.accept()
                    with client:
                        client.settimeout(0.25)
                        try:
                            sender, _, key = (
                                (
                                    client.makefile("rb").read(50)
                                    if sys.platform == "darwin"
                                    else client.recv(50)
                                )
                                .decode("ascii", "ignore")
                                .partition(":")
                            )
                            if sender not in processes:
                                continue
                            if key == "cadence":
                                client.sendall(
                                    json.dumps(
                                        {
                                            name: list(stamps)
                                            for name, stamps in cadence.items()
                                        }
                                    ).encode()
                                )
                                continue
                            if key:
                                session.key(sender, key)
                            current = time.monotonic()
                            result = session.update(current)
                            if sender == "main":
                                result["metal"] = accelerated
                                result["openGL"] = bool(use_gl)
                                result["performance"] = (
                                    (
                                        mac_rails.performance(folder)
                                        if accelerated
                                        else delivery_summary(cadence["main"], current)
                                    )
                                    if animated
                                    else "Motion paused"
                                )
                            client.sendall(
                                json.dumps(result, ensure_ascii=False).encode()
                            )
                        except OSError:
                            pass
    finally:
        if controls is not None and controls.poll() is None:
            controls.terminate()
        if sys.platform == "darwin":
            mac_views.cleanup()
            manager.shutdown()
            manager.detach(main)
        else:
            manager.detach(main)
            manager.shutdown()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--codex", metavar="SESSION")
    options.add_argument("--claude", metavar="JSONL")
    options.add_argument("--director", action="store_true")
    options.add_argument("--demo", action="store_true")
    options.add_argument("--pane", choices=("main", *VIEWS), help=argparse.SUPPRESS)
    parser.add_argument("--public-updates", action="store_true")
    parser.add_argument(
        "--hold", action="store_true", help="Keep both companion views open"
    )
    parser.add_argument(
        "--gallery",
        action="store_true",
        help="Open the Guide icon grid in the lower window",
    )
    parser.add_argument("--still", action="store_true")
    parser.add_argument("--style", choices=STYLES)
    parser.add_argument("--pack", type=Path, help="Local optional image pack manifest")
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Use a read-only event timeline on the left",
    )
    parser.add_argument("--cwd", type=Path, help="Project folder to open")
    parser.add_argument("--program", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.pane:
        return pane(args.pane)
    if args.program and args.watch:
        parser.error("--watch cannot run a program")
    if args.claude:
        args.claude = str(Path(args.claude).expanduser().absolute())
    if args.cwd:
        args.cwd = args.cwd.expanduser().resolve(strict=True)
    runtime = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
    if len(os.fsencode(runtime)) > 65:
        runtime = "/tmp"
    if sys.platform == "darwin":
        runtime = "/private/tmp"
    with (
        tempfile.TemporaryDirectory(prefix="acv-", dir=runtime) as work,
        socket.socket(
            socket.AF_UNIX,
            socket.SOCK_STREAM if sys.platform == "darwin" else socket.SOCK_SEQPACKET,
        ) as server,
    ):
        serve(args, Path(work), server)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
