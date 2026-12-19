"""Reduce public events for one chat. No CLI access, timers or window controls."""

from collections import OrderedDict
import math


_MAX_SEEN = 512
_SUMMARIES = {
    "start": "Work started",
    "read": "Reviewed project information",
    "search": "Searched for information",
    "edit": "Edited files",
    "check": "Checked the work",
    "command": "Ran a command",
    "tool": "Used a tool",
    "delegate": "Asked a helper to take a task",
    "helper_done": "A helper finished a task",
    "message": "Sent a message to another agent",
    "reply": "Received a reply",
    "wait": "Waiting for a response",
    "attention": "Needs attention",
    "warning": "A step reported a problem",
    "resume": "Work resumed",
    "complete": "This turn finished",
    "unknown": "Status unavailable",
    "update": "Progress update",
}
_STATES = {
    "start": "working",
    "resume": "working",
    "wait": "waiting",
    "attention": "attention",
    "complete": "complete",
    "unknown": "unknown",
}
_ACTIVITY = {"read", "search", "edit", "check", "command", "tool"}
_PROGRESS = {
    "update",
    "delegate",
    "helper_done",
    "message",
    "reply",
    "wait",
    "attention",
    "warning",
}


class ViewModel:
    """Apply one ordered stream, deduplicating the most recent 512 event IDs."""

    def __init__(self):
        self._seen = OrderedDict()
        self._time = 0
        self._view = dict(
            state="unknown", activity=False, progress=False, summary=_SUMMARIES["unknown"]
        )

    def apply(self, event):
        """Accept id, kind and relative seconds. Only fixed labels reach the view.

        Producers must reserve 'message' for a confirmed directed send. A reply
        by itself cannot identify which outstanding request it resolves.
        """
        ident = event.get("id")
        if type(ident) not in (str, int) or ident == "":
            raise ValueError("Expected a nonempty event ID")
        view = self._view
        if ident in self._seen:
            return view.copy()
        stamp = event.get("time")
        if (
            type(stamp) not in (float, int)
            or stamp < self._time
            or (isinstance(stamp, float) and not math.isfinite(stamp))
        ):
            raise ValueError("Expected nondecreasing, finite relative seconds")
        kind = event.get("kind")
        if not isinstance(kind, str) or (kind != "collapse" and kind not in _SUMMARIES):
            raise ValueError("Unknown event kind")
        self._seen[ident] = None
        if len(self._seen) > _MAX_SEEN:
            self._seen.popitem(last=False)
        self._time = stamp

        if kind == "collapse":
            if view["state"] == "complete":
                view.update(activity=False, progress=False)
            return view.copy()

        if kind == "start":
            view.update(activity=False, progress=False)
        elif kind in _PROGRESS:
            view.update(activity=True, progress=True)
        elif kind in _ACTIVITY:
            view["activity"] = True

        # Tool events and helper replies alone cannot resolve a lifecycle state.
        if kind in _STATES:
            view["state"] = _STATES[kind]
        view["summary"] = _SUMMARIES[kind]
        return view.copy()


def from_public_feed(record, *, event_id=None, time):
    """Map one public_feed event. The caller supplies a relative clock and optional ID.

    The feed distinguishes lifecycle records and tool items through ID prefixes.
    Only a main-turn lifecycle record can establish that the turn finished.
    A public assistant update does not identify another agent as its recipient.
    """
    source = record.get("id")
    category = record.get("category")
    if not isinstance(source, str):
        source = ""
    if not isinstance(category, str):
        category = "unknown"
    if category == "attention" or record.get("status") in ("failed", "cancelled"):
        kind = "warning" if source.startswith("item:") else "attention"
    elif category == "working" and source.startswith("lifecycle:task_started:"):
        kind = "start"
    elif category == "working" and source.startswith("item:"):
        kind = "command"
    elif category == "complete" and source.startswith("lifecycle:task_complete:"):
        kind = "complete"
    elif category == "delegating":
        # A finished helper has not necessarily sent a reply to this chat.
        kind = {"started": "delegate", "completed": "helper_done", "finished": "helper_done"}.get(
            source.rpartition(":")[2], "update"
        )
    else:
        kind = {
            "reading": "read",
            "searching": "search",
            "viewing": "check",
            "editing": "edit",
            "tool": "tool",
            "update": "update",
        }.get(category, "unknown")
    return dict(id=source if event_id is None else event_id, kind=kind, time=time)
