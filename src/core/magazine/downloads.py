from __future__ import annotations

import ctypes
from pathlib import Path
import sys

from src.core.magazine.models import EditionConfig

_IS_WINDOWS = sys.platform == "win32"


def downloads_dir(edition: EditionConfig) -> Path:
    if edition.downloads_dir is not None:
        return edition.downloads_dir.expanduser().resolve()
    if _IS_WINDOWS:
        class Guid(ctypes.Structure):
            _fields_ = [
                ("data1", ctypes.c_ulong),
                ("data2", ctypes.c_ushort),
                ("data3", ctypes.c_ushort),
                ("data4", ctypes.c_ubyte * 8),
            ]

        folder = Guid(
            0x374DE290,
            0x123F,
            0x4565,
            (ctypes.c_ubyte * 8)(
                0x91,
                0x64,
                0x39,
                0xC4,
                0x92,
                0x5E,
                0x46,
                0x7B,
            ),
        )
        pointer = ctypes.c_wchar_p()
        try:
            windll = getattr(ctypes, "windll")
            result = windll.shell32.SHGetKnownFolderPath(
                ctypes.byref(folder),
                0,
                None,
                ctypes.byref(pointer),
            )
            if result == 0 and pointer.value:
                resolved = Path(pointer.value)
                windll.ole32.CoTaskMemFree(pointer)
                return resolved
        except (AttributeError, OSError):
            pass
    return (Path.home() / "Downloads").resolve()
