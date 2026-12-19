"""Darwin process evidence for explicitly launched Focus CLI sessions."""

import ctypes
import os
from pathlib import Path
import psutil

lib = ctypes.CDLL("/usr/lib/libproc.dylib")
# macOS libproc.h, sys/proc_info.h
lib.proc_listchildpids.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
lib.proc_pidfdinfo.argtypes = [ctypes.c_int] * 3 + [ctypes.c_void_p, ctypes.c_int]
PROC_PIDFDVNODEPATHINFO = 2


def identity(pid, parent):
    try:
        p = psutil.Process(pid)
        if (
            p.uids().effective != os.getuid()
            or p.ppid() != parent
            or p.status() == psutil.STATUS_ZOMBIE
            or not p.is_running()
        ):
            raise ValueError("Process no longer owned")
        return pid, p.create_time()
    except psutil.Error as exc:
        raise ValueError("Process unavailable") from exc


def children(pid, provider, server, names):
    # Read children of the pinned process only. Never enumerate unrelated apps.
    ids = (ctypes.c_int * 256)()
    count = lib.proc_listchildpids(pid, ids, ctypes.sizeof(ids))
    if count < 0 or count >= len(ids):
        raise ValueError("Incomplete process list")
    found = []
    for child in ids[:count]:
        if child <= 0:
            continue
        try:
            ident = identity(child, pid)
            p = psutil.Process(child)
            if names.get(Path(p.exe()).name) != provider:
                continue
            if server and p.cmdline()[1:2] != ["app-server"]:
                continue
            if identity(child, pid) == ident:
                found.append(ident)
        except (psutil.NoSuchProcess, ValueError):
            continue
        except psutil.Error as exc:
            raise ValueError("Process unavailable") from exc
    return found


def writers(pid, root):
    try:
        files = psutil.Process(pid).open_files()
    except psutil.Error as exc:
        raise ValueError("Cannot verify writer") from exc
    for entry in files:
        path = Path(entry.path)
        if path.suffix != ".jsonl" or not path.is_relative_to(root) or path.resolve() != path:
            continue
        info = ctypes.create_string_buffer(1200)
        size = lib.proc_pidfdinfo(pid, entry.fd, PROC_PIDFDVNODEPATHINFO, info, len(info))
        # proc_fileinfo.fi_openflags uses kernel FWRITE (0x02).
        if size > 0 and ctypes.c_uint.from_buffer(info).value & 2:
            try:
                current = psutil.Process(pid).open_files()
            except psutil.Error as exc:
                raise ValueError("Writer unavailable") from exc
            if any(f.fd == entry.fd and f.path == entry.path for f in current):
                yield path


def cwd(pid):
    try:
        return Path(psutil.Process(pid).cwd())
    except psutil.Error as exc:
        raise ValueError("Process unavailable") from exc
