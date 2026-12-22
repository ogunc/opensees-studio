"""A maximised start from a saved layout: no crash, and the window is on the screen (slice 28).

Qt keeps a second copy of a state restored into a hidden, maximised window and applies
it in the first layout pass. Placing the ribbon after the restore freed the toolbar
items that copy points to, and a start crashed whenever the memory had been used again:
17 starts in 20 with a layout saved by a window that had grown past its screen. The
geometries are built from the test's own screen, so they mean the same on every
platform and at every scale.
"""

from __future__ import annotations

import struct
import sys
from collections.abc import Iterator

import pytest
from PySide6.QtCore import QByteArray, QRect, QSettings, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDockWidget, QLabel, QMainWindow, QToolBar

from opensees_studio.views import window_layout

pytestmark = pytest.mark.gui

MAXIMISED = Qt.WindowState.WindowMaximized


@pytest.fixture(autouse=True)
def _no_layout_left_behind() -> Iterator[None]:
    """The settings are the session's: the next window of another test must not open from these."""
    yield
    for key in (window_layout.GEOMETRY_KEY, window_layout.STATE_KEY, window_layout.VERSION_KEY):
        QSettings().remove(key)


def _blob(frame: QRect, normal: QRect, *, maximized: bool) -> QByteArray:
    """What ``QWidget.saveGeometry`` writes (format 3), field by field."""

    def edges(rect: QRect) -> bytes:
        return struct.pack(">iiii", rect.left(), rect.top(), rect.right(), rect.bottom())

    screen = QGuiApplication.primaryScreen().geometry().width()
    return QByteArray(
        struct.pack(">IHH", 0x1D9D0CB, 3, 0)
        + edges(frame)
        + edges(normal)
        + struct.pack(">iBBi", 0, 2 if maximized else 0, 0, screen)
        + edges(frame)
    )


def _window() -> tuple[QMainWindow, QToolBar, QToolBar]:
    window = QMainWindow()
    window.setCentralWidget(QLabel("model"))
    bars = []
    for name in ("view", "ribbon"):
        bar = QToolBar(name, window)
        bar.setObjectName(name)
        bar.addWidget(QLabel(name))
        window.addToolBar(Qt.ToolBarArea.TopToolBarArea, bar)
        bars.append(bar)
    for name, area in (
        ("consoleDock", Qt.DockWidgetArea.BottomDockWidgetArea),
        ("explorerDock", Qt.DockWidgetArea.LeftDockWidgetArea),
    ):
        dock = QDockWidget(name, window)
        dock.setObjectName(name)
        dock.setWidget(QLabel(name))
        window.addDockWidget(area, dock)
    view, ribbon = bars
    window_layout.place_ribbon(window, ribbon, view)
    return window, ribbon, view


def _start(geometry: QByteArray) -> QMainWindow:
    """A window built and restored the way the application starts, not yet shown."""
    window, ribbon, view = _window()
    default = window.saveState(window_layout.LAYOUT_VERSION)
    settings = QSettings()
    settings.setValue(window_layout.GEOMETRY_KEY, geometry)
    settings.setValue(window_layout.STATE_KEY, default)
    settings.setValue(window_layout.VERSION_KEY, window_layout.LAYOUT_VERSION)
    window_layout.restore(window, default, lambda: window_layout.place_ribbon(window, ribbon, view))
    return window


def _overgrown() -> QByteArray:
    """Written by a maximised window taller than its screen that never had a normal size."""
    screen = QGuiApplication.primaryScreen().geometry()
    return _blob(
        screen.adjusted(0, -7, 0, screen.height() // 3), QRect(0, 0, -1, -1), maximized=True
    )


def test_no_toolbar_is_moved_after_the_restored_state_qt_keeps(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Qt's copy points to the toolbar items there are when a maximised window is restored:
    from that restore on nothing may insert a toolbar, or the first layout reads freed memory."""
    kept: list[str] = []

    class Watched(QMainWindow):
        def restoreState(self, *args) -> bool:  # type: ignore[no-untyped-def]
            if self.windowState() & MAXIMISED:
                kept.append("restored")
            return super().restoreState(*args)

        def insertToolBar(self, *args) -> None:  # type: ignore[no-untyped-def]
            if kept:
                kept.append("moved")
            super().insertToolBar(*args)

    monkeypatch.setattr(sys.modules[__name__], "QMainWindow", Watched)
    window = _start(_overgrown())
    qtbot.addWidget(window)
    assert window.isMaximized()
    assert kept == ["restored"]


@pytest.mark.parametrize("case", ["overgrown", "second monitor", "larger monitor"])
def test_the_window_opens_inside_a_present_screen(case: str, qtbot) -> None:  # type: ignore[no-untyped-def]
    available = QGuiApplication.primaryScreen().availableGeometry()
    if case == "overgrown":
        geometry = _overgrown()
    elif case == "second monitor":
        right = max(s.geometry().right() for s in QGuiApplication.screens())
        normal = QRect(right + 400, 100, 500, 400)
        geometry = _blob(normal.adjusted(-8, -31, 8, 8), normal, maximized=False)
    else:
        normal = QRect(0, 30, available.width() * 2, available.height() * 2)
        geometry = _blob(normal.adjusted(-8, -31, 8, 8), normal, maximized=False)

    window = _start(geometry)
    qtbot.addWidget(window)

    assert window.isMaximized() == (case == "overgrown")
    assert window.geometry().isValid()
    assert available.contains(window.geometry()), (window.geometry(), available)
