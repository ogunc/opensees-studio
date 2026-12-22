"""Where the panels and toolbars of the main window stand, and how they are remembered.

The ribbon has the first row of the window to itself and the View toolbar the row
under it. ``QMainWindow`` puts two toolbars of one area side by side unless a break
separates them, and a saved state carries the breaks of the build that wrote it, so
:func:`place_ribbon` runs after every restore too (inside :func:`restore`, whose order matters).
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable

from PySide6.QtCore import QByteArray, QSettings, Qt
from PySide6.QtWidgets import QDockWidget, QMainWindow, QToolBar

#: Bumped when the set of panels or toolbars (or where they stand) changes, so a layout
#: saved by an older build is ignored instead of restored half-way.
#: 2: the Restraints toolbar; 3: the Selection toolbar; 4: the ribbon on its own row.
LAYOUT_VERSION = 4

STATE_KEY = "window/state"
VERSION_KEY = "window/layoutVersion"
GEOMETRY_KEY = "window/geometry"

_TOP = Qt.ToolBarArea.TopToolBarArea


def place_ribbon(window: QMainWindow, ribbon: QToolBar, below: QToolBar) -> None:
    """``ribbon`` alone on its row, with ``below`` (the View toolbar) on the next one."""
    hidden = ribbon.isHidden()
    if below.isFloating() or window.toolBarArea(below) != _TOP:
        window.addToolBar(_TOP, ribbon)  # the user moved the View toolbar elsewhere
        window.insertToolBarBreak(ribbon)
    else:
        window.insertToolBar(below, ribbon)
        window.insertToolBarBreak(ribbon)
        window.insertToolBarBreak(below)
    ribbon.setHidden(hidden)  # inserting a toolbar shows it


def restore(window: QMainWindow, default: QByteArray, place: Callable[[], None]) -> None:
    """The geometry and the panel layout of the last session, the toolbars put by ``place``.

    A layout of another version, one Qt cannot read, or one that hides every panel
    leaves the window as built. A window with no panel at all is not something a
    user can work in (View > Panels is the only way back), and macOS crashed
    showing one (slice 24).

    The order matters. A state restored into a hidden window that is to be maximised
    is kept by Qt a second time and applied again in the first layout pass, and
    inserting a toolbar (``place``) after that frees the items the copy points to: the
    start crashed (``0xC0000005`` in the first ``show``) whenever the freed memory had
    been used again. So the layout is settled while the window is a normal one, the
    geometry comes next, and the settled layout is restored last.
    """
    settings = QSettings()
    state = settings.value(STATE_KEY)
    if state is not None and str(settings.value(VERSION_KEY, "")) == str(LAYOUT_VERSION):
        restored = False
        with contextlib.suppress(Exception):
            restored = window.restoreState(state, LAYOUT_VERSION)
        if not restored or not _shows_a_panel(window):
            # Whatever Qt applied before it gave up is taken back.
            window.restoreState(default, LAYOUT_VERSION)
    place()
    settled = window.saveState(LAYOUT_VERSION)
    geometry = settings.value(GEOMETRY_KEY)
    if geometry is not None:
        # Qt brings a window saved past the screen, or on a monitor that is gone, inside
        # the available area of a present one.
        with contextlib.suppress(Exception):  # a corrupt stored value
            window.restoreGeometry(geometry)
    if window.isMaximized() or window.isFullScreen():
        window.restoreState(settled, LAYOUT_VERSION)


def _shows_a_panel(window: QMainWindow) -> bool:
    """At least one of the window's own panels is not hidden (the window may not be shown yet)."""
    docks = [d for d in window.findChildren(QDockWidget) if d.parent() is window]
    return not docks or any(not dock.isHidden() for dock in docks)


def save(window: QMainWindow) -> None:
    settings = QSettings()
    settings.setValue(GEOMETRY_KEY, window.saveGeometry())
    settings.setValue(STATE_KEY, window.saveState(LAYOUT_VERSION))
    settings.setValue(VERSION_KEY, LAYOUT_VERSION)
