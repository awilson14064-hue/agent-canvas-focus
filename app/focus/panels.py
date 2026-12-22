"""Native lower-pane extensions. Register reviewed source modules here.

render(put, snapshot, width, height, phase) draws in terminal cells.
hits(snapshot, width, height) maps body (column, row) to a recorded sequence.
Neither receives a PTY, raw provider messages, commands, or file names.
"""

if __package__:
    from . import action_diagram, call_lesson, native_content as art, step_map, tool_gallery
else:
    import action_diagram, call_lesson, native_content as art, step_map, tool_gallery

_FIELDS = ("kind", "state", "time", "seq", "toolName", "peer", "durationMs", "exitCode", "outcome")


def snapshot(data):
    def safe(event):
        if event is None:
            return None
        return {k: event[k] for k in _FIELDS if k in event}

    return dict(
        frames=[safe(f) for f in data.get("frames", ())[-32:]],
        review=safe(data.get("review")),
        lesson=safe(data.get("lesson")),
        health=data.get("health", "connected"),
        demo=bool(data.get("demo")),
    )


def focus(snap):
    if snap.get("review"):
        return snap["review"], "Selected"
    frames = snap["frames"]
    if not frames or snap["health"] != "connected":
        return None, ""
    if snap.get("lesson"):
        lesson = snap["lesson"]
        return next(
            (f for f in reversed(frames) if f.get("seq") == lesson.get("seq")), lesson
        ), "Learn"
    latest = frames[-1]
    if latest.get("kind") in ("complete", "collapse"):
        for event in reversed(frames):
            if event.get("kind") in ("start", "unknown"):
                break
            if event.get("kind") in art._OPERATIONS or event.get("kind") in (
                "warning",
                "reply",
                "message",
                "helper_done",
                "delegate",
            ):
                return event, "Last action"
    return latest, "Latest"


def earlier_reference(data, event, lesson):
    """Name matches are evidence of a repeated label, not of identical paths."""
    if not lesson or not lesson.filename or type(event.get("seq")) is not int:
        return ""
    for prior in reversed(data.get("frames", ())):
        if prior.get("kind") in ("start", "unknown"):
            break
        if type(prior.get("seq")) is not int or prior["seq"] >= event["seq"]:
            continue
        name = art._inspected(prior)[0]
        other = call_lesson.explain(name, prior)
        if other and other.filename == lesson.filename:
            stamp = art._clock(prior, data.get("demo")).strip()
            return f"Same filename  ·  {name} at {stamp}"
    return ""


def inside(put, snap, w, h, phase):
    event, label = focus(snap)

    def center(y, text, role):
        put(max(0, (w - len(text)) // 2), y, art._fit(text, w), role)

    if not event:
        center(
            h // 2,
            {"unavailable": "Source unavailable", "unlinked": "No chat linked"}.get(
                snap["health"], "Waiting for the first action"
            ),
            "dim",
        )
        return
    name = art._inspected(event)[0]
    stamp = art._clock(event, snap["demo"]).strip()
    heading = label + "  ·  " + name
    put(0, 0, art._fit(heading, w), "peer")
    if len(heading) + len(stamp) + 2 <= w:
        put(w - len(stamp), 0, stamp, "dim")
    if h < 2:
        return
    # Show a conceptual flow, distinct from the recorded facts underneath.
    detail = call_lesson.display(name, event)
    top = 2 if h >= 9 or (detail and h >= 5) else 1
    if detail and top == 2:
        put(0, 1, art.target_lines(detail, w, 1)[0], "accent")
    bottom = 2 if h >= 8 else 1 if h >= 6 else 0
    action_diagram.diagram(
        lambda x, y, s, c: put(x, y + top, s, c), event, w, h - top - bottom, phase
    )
    if not bottom:
        return
    elapsed, code, result = art._evidence(event)
    facts = [v for v in (elapsed, "exit " + code if code else "", result) if v]
    lesson = call_lesson.explain(name, event)
    earlier = earlier_reference(snap, event, lesson)
    caption = "   ·   ".join(facts) or art._route(event) or earlier
    if not caption:
        caption = lesson.meaning if lesson else "How it works"
    elif bottom == 2 and earlier and caption != earlier:
        center(h - 2, earlier, "dim")
    center(h - 1, caption, "warn" if event.get("outcome") == "failed" else "ink")


# Add a module here to make a contributor panel appear in the native tab bar.
PANELS = {
    "Inside": (inside, None),
    "Map": (step_map.render, step_map.hits),
}
TABS = (*PANELS, "Guide", "Summary", "History")


def active(data):
    return "History" if data.get("history") else data.get("lower", "Inside")


def tabs(data, width):
    # Show a sliding subset on narrow terminals. Tab always reaches every view.
    selected = active(data)
    i = TABS.index(selected)
    labels = [("● " if label == selected else "  ") + label for label in TABS]
    start = 0
    while start < i and sum(len(s) + 1 for s in labels[start : i + 1]) - 1 > width:
        start += 1
    x = 0
    for index in range(start, len(labels)):
        text = labels[index]
        if x + len(text) > width:
            break
        yield x, text, "panel/" + TABS[index]
        x += len(text) + 1


def guide_call(data, name):
    """A selection wins, including when it has no target. Never borrow an older target."""
    if data.get("review"):
        event = data["review"]
        if art._inspected(event)[0] == name:
            return event, "Selected"
    if data.get("health") != "connected":
        return None, ""
    lesson = data.get("lesson")
    if lesson and art._inspected(lesson)[0] == name:
        return lesson, "Learn"
    for event in reversed(data.get("frames", ())):
        if event.get("kind") in ("start", "unknown"):
            break
        if art._inspected(event)[0] == name:
            return event, "Latest"
    return None, ""


def draw(put, data, w, h, phase):
    if w <= 0 or h <= 0:
        return
    panel = active(data)
    if panel == "Guide":
        index = data.get("gallery", 0)
        mode = data.get("guide", "card")
        if mode == "grid":
            tool_gallery.grid(put, index, w, h, phase)
            return
        name = tool_gallery.NAMES[index]
        event, label = guide_call(data, name)
        detail = call_lesson.display(name, event or {})
        if detail:
            if data.get("demo"):
                label = "Replay example"
            label += "  ·  " + art._clock(event, data.get("demo")).strip()
            if event.get("kind") == "warning":
                label += "  ·  Warning"
        if mode == "flow":
            title = (label if detail else "Example") + "  ·  " + name
            if detail and h >= 3:
                lines = art.target_lines(detail, w, 2 if h >= 7 else 1)
                h -= len(lines)
                for row, line in enumerate(lines):
                    put(0, h + row, line, "accent")
            put(0, 0, art._fit(title, w), "peer")
            action_diagram.diagram(
                lambda x, y, s, c: put(x, y + 1, s, c),
                event if detail else tool_gallery.event_for(index),
                w,
                h - 1,
                phase,
            )
        else:
            lesson = call_lesson.explain(name, event or {})
            meaning = lesson.meaning if lesson else ""
            tool_gallery.gallery(put, index, w, h, phase, label, detail, meaning)
        return
    if not data.get("frames") or data["frames"][-1].get("state") != "working":
        phase = 0
    # Keep call targets out of third-party panel snapshots.
    if panel == "Inside":
        inside(put, data, w, h, phase)
    else:
        PANELS[panel][0](put, snapshot(data), w, h, phase)


def hit(data, w, h, x, y):
    panel = active(data)
    if panel == "Guide":
        mode = data.get("guide", "card")
        if not (0 <= x < w and 0 <= y < h):
            return ""
        if mode == "flow":
            return "guide/card"
        hits = tool_gallery.grid_hits if mode == "grid" else tool_gallery.gallery_hits
        index = hits(w, h, data.get("gallery", 0)).get((x, y))
        if index is None and mode == "card":
            return "guide/flow"
        return "tool/" + str(index) if index is not None else ""
    if panel in PANELS and PANELS[panel][1]:
        snap = snapshot(data)
        seq = PANELS[panel][1](snap, w, h).get((x, y))
        if type(seq) is int and any(f.get("seq") == seq for f in snap["frames"]):
            return f"review/{seq}"
    return ""


class PanelView:
    """Only presentation choices are local. Every review uses the shared session."""

    def __init__(self):
        self.panel = "Inside"
        self.index = 0
        self.review = None
        self.guide = "card"

    def present(self, snap):
        selected = (snap.get("review") or {}).get("seq")
        if selected != self.review and selected is not None:
            name = art._inspected(snap["review"])[0]
            if self.panel == "Guide" and name in tool_gallery.NAMES:
                self.index = tool_gallery.NAMES.index(name)
                self.guide = "card"
            else:
                self.panel = "Inside"
        self.review = selected
        return dict(snap, lower=self.panel, gallery=self.index, guide=self.guide)

    def route(self, key, snap, columns=51, rows=17):
        if not key or not snap or snap.get("settings"):
            return key
        if key == "\t":
            key = "panel/" + TABS[(TABS.index(active(snap)) + 1) % len(TABS)]
        if key.startswith("panel/"):
            panel = key[6:]
            if panel not in TABS:
                return ""
            if panel == "Guide" and active(snap) != "Guide":
                event, _ = focus(snapshot(snap))
                name = art._inspected(event)[0] if event else None
                if name in tool_gallery.NAMES:
                    self.index = tool_gallery.NAMES.index(name)
                    self.guide = "card"
                else:
                    self.guide = "grid"
            if panel != "History":
                self.panel = panel
            return "h" if (panel == "History") != bool(snap.get("history")) else ""
        if active(snap) == "Guide":
            if key == "/":
                key = "guide/" + ("card" if self.guide == "grid" else "grid")
            if key in ("\r", "\n"):
                key = "guide/" + ("flow" if self.guide == "card" else "card")
            if key in ("guide/grid", "guide/flow", "guide/card"):
                self.guide = key[6:]
                return ""
            if key.startswith("tool/") and key[5:].isdecimal():
                self.index = int(key[5:]) % tool_gallery.COUNT
                self.guide = "card"
                return ""
            if key in ("[", "]"):
                direction = 1 if key == "]" else -1
                if self.guide == "grid":
                    step = max(
                        1, tool_gallery.page_step(columns - (6 if columns > 44 else 4), rows - 7)
                    )
                    pages = (tool_gallery.COUNT + step - 1) // step
                    self.index = ((self.index // step + direction) % pages) * step
                else:
                    self.index = (self.index + direction) % tool_gallery.COUNT
                return ""
        if self.panel != "Guide" and (key.startswith("review/") or key == "x"):
            self.panel = "Inside"
        return key
