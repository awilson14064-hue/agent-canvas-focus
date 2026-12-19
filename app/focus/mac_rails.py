"""Send appearance and clocks only. No terminal or session text enters Metal."""

import json
import time
from itertools import pairwise

import shell_art
from preferences import DETAILS, OPTIONS, STYLES
from surface import clock_state


def parameters(view, places, session, lit):
    """Return the same ordered shader uniforms for Metal and OpenGL."""
    state = "idle" if view["health"] == "unlinked" else clock_state(view)
    palette = view["palette"]
    a, b = shell_art._colors(
        view["style"], state, None if palette == "Signal" else palette, view["mono"]
    )
    rate, gain = shell_art._motion(1, False, state, view["energy"])
    main = places["main"]
    routes = [n for n in places if n != "main"]
    ports = [(places[n][1] + places[n][3] * 0.5 - main[1]) / main[3] for n in routes]
    enabled = view["edge"] == "Smooth" and view["background"] != "Pack"
    speed = 0 if view["paused"] or view["still"] else view["speed"]
    args = []
    for role in ("main", "activity", "progress"):
        params = [
            int(enabled),
            0,
            session.border_position,
            rate * speed,
            session.travel,
            view["velocity"] * speed,
            ("main", "activity", "progress").index(role),
            STYLES.index(view["style"]),
            gain,
            *a,
            *b,
            int(view["outer"]),
            ("Off", "Circuit", "Comet", "Ripple").index(view["light"])
            if lit or (view["paused"] and state == "working")
            else 0,
            len(routes),
            routes.index(role) if role in routes else 0,
            0,
            0,
            32 if view["watch"] else 36,
            int(view["mono"]),
            *ports,
        ]
        params += [0] * (25 - len(params))
        inner = view["style"] if view["inner"] == "Match" else view["inner"]
        wordmark = (
            view["wordmark"] if role == "main" or view["placement"] == "All" else "Off"
        )
        params.extend(
            [
                STYLES.index(inner),
                0,
                view["strength"],
                OPTIONS["wordmark"].index(wordmark),
                OPTIONS["arrangement"].index(view["arrangement"]),
                0 if view["still"] else view["phase"],
                DETAILS.index(view["detail"]),
                OPTIONS["background"].index(view["background"]),
                speed,
                session.pulses[-1][1] if session.pulses and view["react"] else -100,
                int(bool(session.pulses and session.pulses[-1][0] == "progress")),
            ]
        )
        if view["still"]:
            params[2] = params[4] = params[16] = 0
        args.append(params)
    return args


def publish(folder, view, places, session, lit):
    args = parameters(view, places, session, lit)
    tmp = folder / "rails.tmp"
    tmp.write_text(json.dumps([view["sampleTime"], args]))
    tmp.replace(folder / "rails.json")


def performance(folder):
    """Read only presentation timestamps from the Metal surface of each pane."""
    entries = []
    for layer in (folder, *folder.glob("[0-9]*")):
        try:
            times = json.loads((layer / "presented.json").read_text())
            if len(times) < 2 or time.monotonic() - times[-1] > 10:
                continue
            gaps = sorted(1000 * (b - a) for a, b in pairwise(times))
            if times[-1] <= times[0]:
                continue
            entries.append(
                (len(gaps) / (times[-1] - times[0]), gaps[int(0.95 * len(gaps))])
            )
        except (ValueError, OSError, TypeError):
            continue
    if not entries:
        return "Retina Metal   ·   Measuring presentations…"
    return f"Retina Metal   ·   {min(f for f, g in entries):.1f} fps minimum   ·   95% within {max(g for f, g in entries):.1f} ms"
