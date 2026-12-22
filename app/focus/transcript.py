"""Open an observed transcript without following its final symlink."""

import os
import stat


def open_readonly(path):
    if os.name != "nt":
        return os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)

    import msvcrt

    import pywintypes
    import win32file as win

    # Inspect the opened object, avoiding a check-then-open race. Sharing delete
    # keeps rotation possible while the provider is writing its next record.
    try:
        handle = win.CreateFile(
            str(path),
            win.GENERIC_READ,
            win.FILE_SHARE_READ | win.FILE_SHARE_WRITE | win.FILE_SHARE_DELETE,
            None,
            win.OPEN_EXISTING,
            win.FILE_FLAG_OPEN_REPARSE_POINT,
            None,
        )
        try:
            if win.GetFileType(handle) != win.FILE_TYPE_DISK:
                raise OSError("Expected a disk file")
            flags = win.GetFileInformationByHandle(handle)[0]
            if flags & (stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_DIRECTORY):
                raise OSError("Expected a regular file")
            fd = msvcrt.open_osfhandle(int(handle), os.O_RDONLY | os.O_BINARY)
            handle.Detach()
            return fd
        except Exception:
            handle.Close()
            raise
    except pywintypes.error as exc:
        raise OSError("Transcript unavailable") from exc
