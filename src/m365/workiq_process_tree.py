"""Own a direct WorkIQ process tree even after the root exits."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import signal
import subprocess
import sys
from typing import Any


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ("process_time", ctypes.c_longlong), ("job_time", ctypes.c_longlong),
        ("flags", wintypes.DWORD), ("minimum", ctypes.c_size_t), ("maximum", ctypes.c_size_t),
        ("active", wintypes.DWORD), ("affinity", ctypes.c_size_t),
        ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD),
    ]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [("basic", _BasicLimits), ("io", ctypes.c_ulonglong * 6),
                ("memory", ctypes.c_size_t * 4)]


def _windows_api(dll: Any, name: str, result: Any, *args: Any) -> Any:
    function = getattr(dll, name)
    function.restype, function.argtypes = result, args
    return function


class WorkIQProcessTree:
    def __init__(self) -> None:
        self.pid: int | None = None
        self.handle = None
        if sys.platform != "win32":
            return
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self._close = _windows_api(kernel, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
        self._assign = _windows_api(kernel, "AssignProcessToJobObject", wintypes.BOOL, wintypes.HANDLE, wintypes.HANDLE)
        self._resume = _windows_api(ctypes.WinDLL("ntdll"), "NtResumeProcess", wintypes.LONG, wintypes.HANDLE)
        create = _windows_api(kernel, "CreateJobObjectW", wintypes.HANDLE, ctypes.c_void_p, wintypes.LPCWSTR)
        configure = _windows_api(kernel, "SetInformationJobObject", wintypes.BOOL, wintypes.HANDLE,
                                 ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
        self.handle = create(None, None)
        if not self.handle:
            raise ctypes.WinError()
        limits = _ExtendedLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not configure(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            error = ctypes.WinError()
            self.stop()
            raise error

    def launch_options(self) -> dict[str, Any]:
        # Assign the suspended root before any descendant can escape the job.
        return {"creationflags": 0x0004} if self.handle else {"start_new_session": True}

    def attach(self, process: subprocess.Popen[bytes]) -> None:
        self.pid = process.pid
        if self.handle:
            process_handle = int(getattr(process, "_handle"))
            if not self._assign(self.handle, process_handle) or self._resume(process_handle) != 0:
                process.kill()
                raise OSError("Could not start WorkIQ inside its process job")

    def stop(self) -> None:
        if self.handle:
            self._close(self.handle)
            self.handle = None
        elif sys.platform != "win32" and self.pid is not None:
            try:
                getattr(os, "killpg")(self.pid, getattr(signal, "SIGKILL"))
            except ProcessLookupError:
                pass
        self.pid = None
