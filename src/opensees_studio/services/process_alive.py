"""Whether a process id still names a running process. Pure Python: no Qt."""

from __future__ import annotations

import os
import sys


def process_alive(pid: int) -> bool:
    """True while ``pid`` is a running process (one we may not signal counts too).

    Used to tell the autosave of another open window from that of a window
    that crashed. A reused id reads as alive, which only delays an offer to
    recover; it never deletes anything.
    """
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if sys.platform == "win32":
        return _windows_alive(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


if sys.platform == "win32":  # pragma: no cover - Windows only

    def _windows_alive(pid: int) -> bool:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        query_limited_information = 0x1000
        still_active = 259
        access_denied = 5
        handle = kernel32.OpenProcess(query_limited_information, False, pid)
        if not handle:
            return ctypes.get_last_error() == access_denied
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == still_active
        finally:
            kernel32.CloseHandle(handle)
