"""Explain a call using only the bounded labels already visible in the timeline."""

import re
from typing import NamedTuple

if __package__:
    from . import call_context
else:
    import call_context


class Lesson(NamedTuple):
    meaning: str
    nodes: tuple
    filename: str = ""


# Each entry describes the material the tool operates on, never its contents.
_FORMATS = {
    "py": "Python",
    "js": "JavaScript",
    "jsx": "JavaScript",
    "ts": "TypeScript",
    "tsx": "TypeScript",
    "swift": "Swift",
    "rs": "Rust",
    "sh": "Shell",
    "ps1": "PowerShell",
    "go": "Go",
    "java": "Java",
    "c": "C",
    "cpp": "C++",
    "m": "Objective-C",
    "metal": "Metal",
    "vert": "Vertex shader",
    "frag": "Pixel shader",
    "css": "CSS",
    "html": "HTML",
}
_GIT = {
    "status": (
        "Shows which files have pending changes.",
        "Workspace",
        "Status",
        "File states",
    ),
    "diff": ("Compares versions line by line.", "Versions", "Compare", "Differences"),
    "log": ("Lists commits in project history.", "History", "List", "Commits"),
    "show": ("Inspects a Git object such as a commit.", "Object", "Inspect", "Details"),
    "branch": ("Lists or manages branches.", "Repository", "Branch", "Branches"),
    "fetch": (
        "Downloads updates from a remote repository.",
        "Remote",
        "Fetch",
        "Local refs",
    ),
}
_TARGETS = {"Read", "Edit", "List files", "View image", "Web fetch", "Git", "Test"}


def display(name, event):
    """A bare operation label is not evidence of a destination."""
    detail = call_context.detail(event)
    if name in _TARGETS and event.get("toolName") == name:
        if not detail:
            return "Target unavailable"
        if detail.isidentifier():
            return detail + " · Target unavailable"
    return detail


def explain(name, event):
    return _lesson(name, call_context.detail(event))


def _lesson(name, detail):
    if not detail:
        return None
    target = detail.split(" · ")[-1]
    if name == "Git" and detail.startswith("git ") and detail[4:] in _GIT:
        meaning, source, verb, result = _GIT[detail[4:]]
        return Lesson(meaning, (("book", source), ("git", verb), ("diff", result)))
    if name == "Web fetch":
        host, _, path = target.partition("/")
        if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,16}", host):
            return None
        leaf = path.split("/")[-1] or "Page"
        find = detail.startswith("find_in_page · ")
        return Lesson(
            f"Looks for text on {host}." if find else f"Requests a page from {host}.",
            (
                ("web", host),
                ("lens", "Find") if find else ("fetch", "Fetch"),
                ("browser", leaf),
            ),
        )
    if name == "Tool call" and detail.startswith(("Issue · ", "PR · ")):
        repo, _, number = target.rpartition(" #")
        if repo and number.isdecimal():
            pr = detail.startswith("PR")
            return Lesson(
                "Looks up a proposed code change."
                if pr
                else "Looks up a project issue.",
                (
                    ("folder", repo),
                    ("git" if pr else "bubble", "PR" if pr else "Issue"),
                    ("page", "#" + number),
                ),
            )
    if name not in ("Read", "Search", "Edit", "Test", "View image"):
        return None
    span = ""
    if name == "Read":
        match = re.fullmatch(r"(.+) (L[0-9]{1,7}-[0-9]{1,7})", target)
        if match:
            target, span = match.groups()
    leaf, _, more = target.partition(" +")
    if not call_context.filename(leaf):
        return None
    ext = leaf.rsplit(".", 1)[-1].lower()
    glyph, kind = "page", "Text"
    if ext in _FORMATS:
        glyph, kind = "code", _FORMATS[ext]
    elif ext in ("json", "yaml", "yml", "toml", "xml"):
        glyph, kind = "settings", ext.upper()
    elif ext in ("md", "rst"):
        glyph, kind = "book", "Markdown" if ext == "md" else "reST"
    elif ext in ("png", "jpg", "jpeg", "webp", "svg"):
        glyph, kind = "picture", ext.upper()
    first = (glyph, leaf)
    if name == "Test":
        return Lesson(
            "Runs checks defined in this test file.",
            (first, ("flask", "Run tests"), ("checks", "Result")),
            leaf,
        )
    if name == "View image":
        return Lesson(
            f"Inspects the {kind} image visually.",
            (first, ("eye", "View"), ("pixels", "Pixels")),
            leaf,
        )
    if name == "Search":
        return Lesson(
            f"Looks for matching text in this {kind} file.",
            (first, ("lens", "Search"), ("matches", "Matches")),
            leaf,
        )
    if name == "Edit":
        count = int(more) + 1 if more.isdecimal() and len(more) < 7 else 1
        return Lesson(
            f"Edits {count} files. The first is shown here."
            if count > 1
            else f"Changes the contents of this {kind} file.",
            (
                first,
                ("pencil", "Edit"),
                ("diff", f"{count} files" if count > 1 else "Changes"),
            ),
            leaf,
        )
    if span:
        return Lesson(
            f"Requests lines {span[1:]} from this {kind} file.",
            (first, ("book", "Open"), ("matches", span)), leaf,
        )
    if glyph == "code":
        meaning = f"Reads {kind} source without running it."
    elif glyph == "settings":
        meaning = f"Reads the structure of a {kind} file."
    elif glyph == "book":
        meaning = f"Reads the document’s {kind} source."
    else:
        meaning = f"Opens this {kind} file for inspection."
    return Lesson(meaning, (first, ("book", "Open"), ("text", kind)), leaf)
