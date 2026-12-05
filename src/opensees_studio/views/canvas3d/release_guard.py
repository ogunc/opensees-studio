"""A canvas finalizes its render window when the window that holds it closes.

A render window that is destroyed without being finalized takes the drawing of
the canvas on screen with it: once the old one is collected, the canvas that is
up draws nothing but its clear colour (no model, no gradient, no corner label)
until it is made again. The main window and the view windows release their
canvas they make in ``closeEvent`` (they say so with ``RELEASES_CANVAS``, and the
guard leaves those canvases alone); :class:`ReleaseWhenWindowCloses` does it for
any other window a canvas is put in, so a closed window never leaves an
unfinalized one behind.
"""

from __future__ import annotations

from typing import Any

import shiboken6
from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import QWidget


class ReleaseWhenWindowCloses(QObject):
    """Calls ``canvas.release()`` when the top-level window holding ``canvas`` closes.

    A window closes by a Close event it accepts, then a Hide: the release comes with
    that Hide, while the widget and its OpenGL context still exist. A close the window
    ignores is forgotten once the event loop turns, so a later hide does not release.
    """

    def __init__(self, canvas: Any) -> None:
        super().__init__()
        self._canvas = canvas
        self._window: QWidget | None = None
        self._closing = False
        self.setParent(canvas)
        if not getattr(canvas.window(), "RELEASES_CANVAS", False):
            canvas.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if not hasattr(self, "_closing"):  # an event while the guard is being made
            return False
        kind = event.type()
        if kind == QEvent.Type.Show and watched is self._canvas:
            self._watch(self._canvas_window())
        if watched is self._window:
            if kind == QEvent.Type.Close:
                self._closing = True
                QTimer.singleShot(0, self, self._forget_close)
            elif kind == QEvent.Type.Hide and self._closing:
                self._closing = False
                self._canvas.release()
        return False

    def _watch(self, window: QWidget) -> None:
        if window is self._window:
            return
        old = self._window
        if old is not None and old is not self._canvas and shiboken6.isValid(old):
            old.removeEventFilter(self)
        self._window = window
        if window is not self._canvas and not getattr(window, "RELEASES_CANVAS", False):
            window.installEventFilter(self)

    def _canvas_window(self) -> QWidget:
        return self._canvas.window()  # type: ignore[no-any-return]

    def _forget_close(self) -> None:
        self._closing = False
