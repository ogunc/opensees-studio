"""The application icon: the PNGs of ``data/branding`` as one ``QIcon``.

The files come from ``docs/branding/LOGO.jpeg`` through ``tools/make_icons.py``.
Import only Qt from here: ``app.run`` uses it before the heavy imports.
"""

from __future__ import annotations

import contextlib
import sys
from pathlib import Path

from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon

BRANDING = Path(__file__).resolve().parents[1] / "data" / "branding"

SIZES = (16, 24, 32, 48, 64, 128, 256, 512)

#: What Windows groups taskbar buttons by; without one of our own it shows Python's icon.
APP_USER_MODEL_ID = "OpenSeesStudio.OpenSeesStudio"

#: The .desktop file (Linux), so a Wayland compositor finds the icon.
DESKTOP_FILE = "opensees-studio"


def application_icon() -> QIcon:
    icon = QIcon()
    for size in SIZES:
        path = BRANDING / f"icon_{size}.png"
        if path.is_file():
            icon.addFile(str(path), QSize(size, size))
    return icon


def claim_taskbar_identity() -> None:
    """Windows: our own taskbar group. Call it before the first window."""
    if sys.platform != "win32":
        return
    import ctypes

    with contextlib.suppress(AttributeError, OSError):  # only the icon is at stake
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
