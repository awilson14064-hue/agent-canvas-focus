"""Short local call labels. Never inspect command strings, prompts or tool output."""

import json
import re
from urllib.parse import urlsplit

_PRIVATE = re.compile(
    r"secret|password|passwd|token|credential|private|cookie|bearer|auth|"
    r"api[-_]?key|session|\.env|[a-z0-9]{24,}",
    re.IGNORECASE,
)
_FILE = re.compile(
    r"[a-z0-9_][a-z0-9_.-]{0,43}\.(?:py|js|jsx|ts|tsx|rs|go|java|swift|m|mm|h|"
    r"cpp|c|cs|rb|sh|ps1|css|html|md|rst|toml|yaml|yml|json|xml|metal|vert|frag|"
    r"svg|png|jpe?g|webp|sql|vue|svelte|kt|dart|php|lua|txt)",
    re.IGNORECASE | re.ASCII,
)


def filename(value):
    if not isinstance(value, str) or len(value) > 2048 or not value.isprintable():
        return ""
    leaf = value.replace("\\", "/").rsplit("/", 1)[-1]
    return leaf if _FILE.fullmatch(leaf) and not _PRIVATE.search(leaf) else ""


def page(value):
    if not isinstance(value, str) or len(value) > 4096 or not value.isprintable():
        return ""
    try:
        url = urlsplit(value)
        host = url.hostname or ""
    except ValueError:
        return ""
    if (
        url.scheme not in ("http", "https")
        or url.username is not None
        or not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,16}", host)
        or _PRIVATE.search(host)
        or len(host) > 55
    ):
        return ""
    # Keep a short human-readable page slug. Drop query, fragment and IDs.
    leaf = url.path.rstrip("/").rsplit("/", 1)[-1]
    if (
        re.fullmatch(r"[A-Za-z][A-Za-z_.-]{1,31}", leaf)
        and not _PRIVATE.search(leaf)
        and len(host) + len(leaf) <= 63
    ):
        return host + ("/" if url.path.count("/") == 1 else "/…/") + leaf
    return host


def detail(frame):
    """Validate again before a label enters the timeline or terminal."""
    value = frame.get("callDetail")
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_. /…·#+-]{1,92}", value):
        return value
    return ""


def arguments(value):
    if isinstance(value, str) and len(value) <= 16384:
        try:
            value = json.loads(value)
        except (ValueError, RecursionError):
            return {}
    return value if isinstance(value, dict) else {}


def target(label, args):
    if label == "Web fetch":
        return page(args.get("url"))
    if label in ("Read", "Edit", "View image", "Search"):
        return filename(args.get("file_path") or args.get("path"))
    return ""


def codex(item, label, operation):
    kind = item.get("type")
    if kind == "McpToolCall":
        tool = item.get("tool")
        nested = tool if isinstance(tool, dict) else {}
        args = arguments(item.get("arguments", nested.get("arguments")))
        if operation in ("get_issue", "fetch_issue", "fetch_pr", "get_pull_request"):
            repo = args.get("repo_full_name") or args.get("repository_full_name")
            number = args.get("issue_number") or args.get("pr_number")
            if (
                isinstance(repo, str)
                and re.fullmatch(r"[\w.-]{1,39}/[\w.-]{1,40}", repo, re.ASCII)
                and not _PRIVATE.search(repo)
                and type(number) is int
                and 0 < number < 10**9
            ):
                noun = (
                    "PR" if operation in ("fetch_pr", "get_pull_request") else "Issue"
                )
                return f"{noun} · {repo.split('/')[1]} #{number}"
            return ""
        if label == "Tool call":
            return ""
        value = target(label, args)
        return f"{operation} · {value}" if value else operation
    if kind == "ImageView":
        return filename(item.get("path"))
    if kind == "FileChange":
        changes = item.get("changes")
        if isinstance(changes, dict) and changes:
            name = filename(next(iter(changes)))
            if name:
                return name + (f" +{len(changes) - 1}" if len(changes) > 1 else "")
    if kind == "CommandExecution":
        parts = item.get("parsed_cmd")
        if isinstance(parts, list):
            for part in parts:
                if not isinstance(part, dict) or part.get("type") not in (
                    "read",
                    "search",
                ):
                    continue
                if (part["type"], label) not in (
                    ("read", "Read"),
                    ("search", "Search"),
                ):
                    continue
                name = filename(part.get("path") or part.get("name"))
                if name:
                    return name
        argv = item.get("argv", item.get("command"))
        if isinstance(argv, list) and len(argv) >= 2:
            if label == "Git" and argv[1] in (
                "status",
                "diff",
                "log",
                "show",
                "branch",
                "fetch",
            ):
                return "git " + argv[1]
            if (
                label in ("Read", "Test")
                and isinstance(argv[0], str)
                and argv[0].rsplit("/", 1)[-1]
                in ("cat", "head", "tail", "pytest", "py.test")
            ):
                return filename(argv[-1])
    return ""
