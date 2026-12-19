"""Local binding to a directly launched native director and its CLI.

Never choose by recency, workspace, terminal title, inherited thread variables,
or a machine-wide process scan. Unknown and ambiguous evidence stays unlinked.
"""

from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys
import subprocess

if __package__:
    from .companion import Timeline
    from .source import CodexSource
    from .claude_source import ClaudeSource
    from .portable import host_env
else:
    from companion import Timeline
    from source import CodexSource
    from claude_source import ClaudeSource
    from portable import host_env
from agent_activity import process_started
from public_feed import UUID


_PROC = Path("/proc")
_MAC = sys.platform == "darwin"
if _MAC:
    if __package__:
        from . import mac_source
    else:
        import mac_source
_CLI = {"codex": "Codex", "claude": "Claude Code", "claude.exe": "Claude Code"}


def supports(program):
    return isinstance(program, (list, tuple)) and bool(program) and Path(program[0]).name in _CLI


def local_program(program):
    """Prefer a writer owned by this Codex TUI. Leave remote servers alone."""
    if not program or Path(program[0]).name not in ("codex", "codex.exe"):
        return program
    if any(arg.split("=", 1)[0] in ("--no-daemon", "--remote", "--cloud") for arg in program[1:]):
        return program
    try:
        help_text = subprocess.run(
            [program[0], "--help"],
            env=host_env(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=3,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return program
    if re.search(rb"(?m)^\s*--no-daemon(?:\s|$)", help_text):
        return [program[0], "--no-daemon", *program[1:]]
    return program


def _explicit(program):
    """Only UUID operands of unambiguous CLI selectors are eligible."""
    args = list(program[1:])
    if Path(program[0]).name == "codex":
        if args[:1] == ["--no-daemon"]:
            args = args[1:]
        if args[:1] == ["exec"]:
            args = args[1:]
        if len(args) >= 2 and args[0] == "resume" and UUID.fullmatch(args[1]):
            return args[1]
    elif args and "--fork-session" not in args:
        name, equals, value = args[0].partition("=")
        if name in ("--session-id", "--resume", "-r"):
            value = value if equals else args[1] if len(args) > 1 else ""
            if UUID.fullmatch(value):
                return value
    return None


def _identity(pid, parent):
    """Check ownership and parent before inspecting a child's metadata."""
    if _MAC:
        return mac_source.identity(pid, parent)
    folder = _PROC / str(pid)
    fields = (folder / "stat").read_text().rsplit(")", 1)[1].split()
    if folder.stat().st_uid != os.getuid() or fields[0] == "Z" or int(fields[1]) != parent:
        raise ValueError("Process no longer owned")
    return pid, int(fields[19])


def _children(pid, provider, server=False):
    if _MAC:
        return mac_source.children(pid, provider, server, _CLI)
    # Linux records child links under the particular thread that spawned them.
    # A user's commands, other Kitty windows, and helper jobs are never followed.
    folder = _PROC / str(pid)
    found = set()
    for task in (folder / "task").iterdir():
        try:
            found.update(int(n) for n in (task / "children").read_text().split())
        except FileNotFoundError:
            continue
    matches = []
    for child in found:
        sub = _PROC / str(child)
        try:
            ident = _identity(child, pid)
            if _CLI.get((sub / "exe").readlink().name) != provider:
                continue
            if server:
                # Only follow Codex's own "codex app-server" subprocesses.
                with (sub / "cmdline").open("rb") as stream:
                    if stream.read(4096).split(b"\0", 2)[1:2] != [b"app-server"]:
                        continue
            matches.append(ident)
        except FileNotFoundError:
            continue
    return matches


def _writers(pid, root):
    """Return only writable, still-open JSONL paths below the provider root."""
    if _MAC:
        yield from mac_source.writers(pid, root)
        return
    folder = _PROC / str(pid)
    for fd in (folder / "fd").iterdir():
        try:
            path = fd.readlink()
            if path.suffix != ".jsonl" or not path.is_relative_to(root):
                continue
            flags = next(
                line
                for line in (folder / "fdinfo" / fd.name).read_text().splitlines()
                if line.startswith("flags:")
            )
            if int(flags.split()[1], 8) & os.O_ACCMODE and fd.samefile(path):
                yield path
        except (FileNotFoundError, StopIteration):
            continue


def _codex(pid, home, explicit):
    # A single app-server may own a director and many helper writers at once.
    writers = set()
    for _ in range(5):
        writers.update(
            path
            for path in _writers(pid, home / "sessions")
            if path.name.startswith("rollout-") and UUID.fullmatch(path.stem[-36:])
        )
        children = _children(pid, "Codex", server=True)
        if not children:
            break
        if len(children) != 1:
            return None
        pid = children[0][0]
    else:
        return None
    return indexed_root(home, writers, explicit)


def indexed_root(home, writers, explicit=None):
    """Match this terminal's writer evidence to exactly one root thread."""
    if not writers and not explicit:
        return None
    databases = list(home.glob("state_*.sqlite"))
    if not databases:
        return None
    db = max(databases, key=lambda path: path.stat().st_mtime)
    roots = set()
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=0.1)) as conn:
        # Query the index for just the UUIDs supplied by this owned process.
        candidates = {path.stem[-36:]: path for path in writers} or {explicit: None}
        for ident, path in candidates.items():
            row = conn.execute(
                """select rollout_path from threads where id=?
                and (agent_path is null or agent_path in ('', '/root'))
                and not exists (select 1 from thread_spawn_edges where child_thread_id=threads.id)
                """,
                (ident,),
            ).fetchone()
            if row:
                indexed = Path(row[0])
                if os.name == "nt":
                    indexed = Path(str(indexed).removeprefix("\\\\?\\"))
                if (
                    indexed.is_relative_to(home / "sessions")
                    and indexed.stem.endswith(ident)
                    and (path is None or indexed == path)
                ):
                    roots.add(ident)
    return next(iter(roots)) if len(roots) == 1 else None


def _claude(pid, home, explicit):
    projects = home / "projects"
    writers = {
        path
        for path in _writers(pid, projects)
        if path.parent.parent == projects and UUID.fullmatch(path.stem)
    }
    if writers:
        return next(iter(writers)) if len(writers) == 1 else None
    # Claude may close the transcript between writes. Only its exact PID
    # marker, created during this process lifetime, can fill in the UUID.
    marker = home / "sessions" / f"{pid}.json"
    ident = explicit
    if marker.exists():
        info = marker.lstat()
        if (
            info.st_uid != os.getuid()
            or not stat.S_ISREG(info.st_mode)
            or info.st_mtime < process_started(pid) - 1
            or info.st_size > 16384
        ):
            return None
        fields = json.loads(marker.read_bytes())
        if fields.get("pid") != pid:
            return None
        ident = fields.get("sessionId")
    if not isinstance(ident, str) or not UUID.fullmatch(ident):
        return None
    cwd = mac_source.cwd(pid) if _MAC else (_PROC / str(pid) / "cwd").readlink()
    slug = re.sub(r"[^a-zA-Z0-9]", "-", str(cwd))
    path = projects / slug / (ident + ".jsonl")
    return path if path.is_file() and not path.is_symlink() else None


class AutoSource:
    """A Timeline-like object. Call attach once with open_shell's Popen."""

    def __init__(self, program, allow_text=False):
        if not supports(program):
            raise ValueError("Expected a direct Codex or Claude launch")
        self.name = _CLI[Path(program[0]).name]
        self.explicit = _explicit(program)
        self.allow_text = allow_text
        self._process = self._owner = self._primary = self._bound = None
        self._current = Timeline(None, self.name)
        self._revision = 0
        if self.name == "Codex":
            self.home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve()
        else:
            self.home = Path(
                os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"
            ).resolve()

    def attach(self, proc):
        if self._process is not None:
            raise ValueError("Already attached to a director")
        if proc.poll() is None:
            try:
                self._owner = _identity(proc.pid, os.getpid())
                self._process = proc
            except (OSError, ValueError, IndexError):
                pass

    def _binding(self):
        proc = self._process
        if (
            proc is None
            or proc.poll() is not None
            or _identity(proc.pid, os.getpid()) != self._owner
        ):
            return None
        matches = _children(proc.pid, self.name)
        if len(matches) != 1:
            return None
        child = matches[0]
        # A second terminal launched from the same Kitty must never inherit
        # the first terminal's binding, even after the original CLI exits.
        if self._primary is None:
            self._primary = child
        elif self._primary != child:
            return None
        resolve = _codex if self.name == "Codex" else _claude
        selected = resolve(child[0], self.home, self.explicit)
        if (
            selected
            and _identity(child[0], proc.pid) == child
            and proc.poll() is None
            and _identity(proc.pid, os.getpid()) == self._owner
        ):
            return child, selected
        return None

    def snapshot(self):
        try:
            identity = self._binding()
        except (OSError, ValueError, IndexError, AttributeError, TypeError, sqlite3.Error):
            identity = None
        if identity != self._bound:
            self._bound = identity
            self._revision += 1
            source = None
            if identity:
                source = (
                    CodexSource(identity[1], self.home)
                    if self.name == "Codex"
                    else ClaudeSource(identity[1])
                )
            self._current = Timeline(source, self.name, self.allow_text and self.name == "Codex")
        return dict(self._current.snapshot(), revision=self._revision)
