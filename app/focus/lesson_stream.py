"""Pane-local pacing and click targets for the illustrated Learn view."""

if __package__:
    from .native_content import _BY_KIND, _OPERATIONS, _explicit_tool, call_detail
else:
    from native_content import _BY_KIND, _OPERATIONS, _explicit_tool, call_detail


_HOLD = 1.6
_SHORT = {
    "List files": "Files",
    "View image": "Image",
    "Tool call": "Tool",
    "Web search": "Web find",
    "Web fetch": "Fetch",
}


def _operation(frame):
    seq = frame.get("seq")
    kind = frame.get("kind")
    if type(seq) is not int or seq < 0 or not isinstance(kind, str) or kind not in _OPERATIONS:
        return None
    return _explicit_tool(frame) or _BY_KIND.get(kind, "Check")


class LessonStream:
    """Hold one illustration. The original timeline and lifecycle always stay live."""

    def __init__(self):
        self._held = None
        self._source = None
        self._until = 0

    def present(self, snapshot, now):
        # The pane can paint repeatedly from its previous result between polls.
        if "lesson" in snapshot:
            snapshot = snapshot.copy()
            del snapshot["lesson"]
        frames = snapshot.get("frames") or ()
        latest = frames[-1] if frames else {}
        if (
            snapshot.get("insight", "Learn") != "Learn"
            or not snapshot.get("learn", True)
            or snapshot.get("details")
            or snapshot.get("demo")
            or snapshot.get("paused")
            or snapshot.get("review") is not None
            or snapshot.get("health", "connected") != "connected"
            or latest.get("state") != "working"
            or not (_operation(latest) or latest.get("kind") == "update")
        ):
            self._held = None
            return snapshot

        source = snapshot.get("source"), snapshot.get("revision"), snapshot.get("epoch")
        if source != self._source:
            self._held = None
            self._source = source

        if self._held:
            seq = self._held["seq"]
            # A single poll can contain a new turn or an interruption followed
            # immediately by a tool. Never span that boundary with an old icon.
            for event in reversed(frames):
                if event.get("seq") == seq:
                    break
                if (
                    type(event.get("seq")) is not int
                    or event["seq"] < seq
                    or event.get("state") != "working"
                    or not (_operation(event) or event.get("kind") == "update")
                ):
                    self._held = None
                    break
            if self._held:
                if latest.get("seq") == seq:
                    return snapshot
                if now < self._until:
                    return dict(snapshot, lesson=self._held)
                # Skip intervening bursts. A trailing commentary line can arrive
                # in the same poll as the newest tool, so look past it once.
                latest = next(
                    (f for f in reversed(frames) if _operation(f) and f["seq"] > seq), latest
                )

        if not _operation(latest):
            self._held = None
            return snapshot
        self._held = {key: latest[key] for key in ("seq", "kind", "state", "time", "callDetail") if key in latest}
        name = _explicit_tool(latest)
        if name:
            self._held["toolName"] = name
        self._until = now + _HOLD
        if latest is not frames[-1]:
            return dict(snapshot, lesson=self._held)
        return snapshot


def trail(snapshot, width):
    """Center up to three groups. Leave three cells between labels for ' → '."""
    frames = snapshot.get("frames") or ()
    if width <= 0 or not frames or snapshot.get("health", "connected") != "connected":
        return []
    focus = snapshot.get("review") or snapshot.get("lesson") or frames[-1]
    selected = focus.get("seq")
    groups = []
    previous = None
    for event in reversed(frames):
        if event.get("kind") in ("start", "unknown"):
            break
        name = _operation(event)
        key = (name, call_detail(event))
        if name:
            if key != previous:
                if len(groups) == 3:
                    break
                groups.append([name, 0, event["seq"], False])
            groups[-1][1] += 1
            groups[-1][3] |= event["seq"] == selected
        previous = key

    groups.reverse()
    for compact in (False, True):
        items = []
        for name, count, seq, active in groups:
            label = _SHORT.get(name, name) if compact else name
            if count > 1:
                label += f" ×{count}"
            items.append((label, f"review/{seq}", active))
        total = sum(len(item[0]) for item in items) + 3 * (len(items) - 1)
        if total <= width:
            break
    while items and total > width:
        total -= len(items.pop(0)[0]) + 3
    x = (width - total) // 2
    result = []
    for label, key, active in items:
        result.append((x, label, key, active))
        x += len(label) + 3
    return result
