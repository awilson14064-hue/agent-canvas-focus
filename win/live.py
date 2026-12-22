"""Identify a launched CLI by process identity and its own session evidence."""

import ctypes as C
import msvcrt
import os
import sqlite3
import uuid
from ctypes import wintypes as W
from pathlib import Path

import psutil
import pywintypes
import win32api
import win32con
import win32file
from auto_source import indexed_root, local_program
from claude_source import ClaudeSource
from companion import Timeline
from source import CodexSource

from public_feed import UUID

FILE_READ_ATTRIBUTES = 0x80


class Handle(C.Structure):
    _fields_ = [
        ("value", W.HANDLE),
        ("references", C.c_size_t),
        ("pointers", C.c_size_t),
        ("access", W.ULONG),
        ("type_index", W.ULONG),
        ("attributes", W.ULONG),
        ("reserved", W.ULONG),
    ]


def _handles(process):
    # ProcessHandleInformation (51) is scoped to one process. Never enumerate
    # system handles. Unsupported queries leave the observer unlinked.
    query = C.WinDLL("ntdll").NtQueryInformationProcess
    query.argtypes = (W.HANDLE, W.ULONG, W.LPVOID, W.ULONG, C.POINTER(W.ULONG))
    query.restype = W.LONG
    size = W.ULONG(65536)
    for _ in range(3):
        if not 0 < size.value <= 8 << 20:
            break
        buf = C.create_string_buffer(size.value)
        status = query(int(process), 51, buf, len(buf), C.byref(size))
        if status == 0:
            count = C.c_size_t.from_buffer(buf).value
            return (Handle * count).from_buffer(buf, 2 * C.sizeof(C.c_size_t))
        if status & 0xFFFFFFFF not in (0xC0000004, 0xC0000023):
            break
    raise OSError("Cannot verify open writers")


def _writers(owner, root):
    current = win32api.GetCurrentProcess()
    with Path(__file__).open("rb") as sample:
        fd = msvcrt.get_osfhandle(sample.fileno())
        file_type = next(h.type_index for h in _handles(current) if h.value == fd)
    flags = win32con.PROCESS_QUERY_INFORMATION | win32con.PROCESS_DUP_HANDLE
    process = win32api.OpenProcess(flags, False, owner.pid)
    try:
        if not owner.is_running():
            return
        for entry in _handles(process):
            if entry.type_index != file_type or not entry.access & 6:  # write or append data
                continue
            try:
                # Request file attributes only. The original handle stays untouched.
                handle = win32api.DuplicateHandle(
                    process, entry.value, current, FILE_READ_ATTRIBUTES, False, 0
                )
                try:
                    if win32file.GetFileType(handle) != win32file.FILE_TYPE_DISK:
                        continue
                    name = win32file.GetFinalPathNameByHandle(handle, 0)
                finally:
                    handle.Close()
            except pywintypes.error:
                continue
            path = Path(name.removeprefix("\\\\?\\"))
            if (
                path.is_relative_to(root)
                and path.suffix == ".jsonl"
                and path.name.startswith("rollout-")
                and UUID.fullmatch(path.stem[-36:])
            ):
                yield path
    finally:
        process.Close()


def _codex(owner, home):
    writers = set()
    chain = []
    for _ in range(5):
        chain.append(owner)
        writers.update(_writers(owner, home / "sessions"))
        children = [
            p
            for p in owner.children()
            if p.exe() == owner.exe() and p.cmdline()[1:2] == ["app-server"]
        ]
        if not children:
            break
        if len(children) != 1:
            return None
        owner = children[0]
    else:
        return None
    ident = indexed_root(home, writers)
    if ident and all(p.is_running() for p in chain):
        return ident


class Live:
    """One direct executable, no terminal scraping or inherited session IDs."""

    def __init__(self, argv, public=False):
        self.argv = list(argv)
        self.owner = self.bound = None
        self.public = False
        self.revision = 0
        name = Path(argv[0]).name.lower()
        if name == "codex.exe":
            self.name = "Codex"
            self.argv = local_program(self.argv)
            self.public = public
            self.home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve()
        elif name == "claude.exe" and len(argv) == 1:
            self.name = "Claude Code"
            self.home = Path(
                os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"
            ).resolve()
            self.ident = str(uuid.uuid4())
            self.argv.extend(["--session-id", self.ident])
        else:
            self.name = "Shell"
        self.timeline = Timeline(None, self.name)

    def attach(self, owner):
        if owner.ppid() == os.getpid() and Path(owner.exe()) == Path(self.argv[0]):
            self.owner = owner

    def _resolve(self):
        if not self.owner or not self.owner.is_running():
            return None
        if self.name == "Codex" and "--no-daemon" in self.argv:
            return _codex(self.owner, self.home)
        if self.name == "Claude Code":
            # The freshly generated UUID is private to this one launch.
            hits = list((self.home / "projects").glob(f"*/{self.ident}.jsonl"))
            if len(hits) == 1 and hits[0].resolve() == hits[0] and self.owner.is_running():
                return hits[0]

    def snapshot(self):
        try:
            selected = self._resolve()
        except (OSError, ValueError, StopIteration, sqlite3.Error, pywintypes.error, psutil.Error):
            selected = None
        if selected != self.bound:
            self.bound = selected
            self.revision += 1
            source = None
            if selected:
                source = (
                    CodexSource(selected, self.home)
                    if self.name == "Codex"
                    else ClaudeSource(selected)
                )
            self.timeline = Timeline(source, self.name, self.public)
        return dict(self.timeline.snapshot(), revision=self.revision)
