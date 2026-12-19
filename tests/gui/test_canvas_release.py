"""A canvas whose window closes is finalized then, not when it is collected.

A render window destroyed without being finalized took the drawing of the canvas
on screen with it: once the closed window was collected, the other canvas drew
only its clear colour, without the model, the gradient or the corner label.
"""

from __future__ import annotations

import gc

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QMainWindow

from opensees_studio.views.canvas3d.corner_overlay import remember_case_label
from tests.gui.test_case_label import _project

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _nothing_left_behind(qapp):  # type: ignore[no-untyped-def]
    """Every window and canvas of a test here is gone before the next test starts."""
    yield
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()
    qapp.processEvents()


def _shown(qtbot, in_window: bool):  # type: ignore[no-untyped-def]
    from opensees_studio.views.canvas3d import ModelCanvas

    canvas = ModelCanvas()
    holder = canvas
    if in_window:
        holder = QMainWindow()
        holder.setCentralWidget(canvas)
    holder.resize(900, 600)
    with qtbot.waitExposed(holder):
        holder.show()
    canvas._renderer.render(_project(5.0, "DEAD", "LIVE"))
    canvas.set_result_label("Case: DEAD")
    canvas.reset_camera()
    canvas.render()
    return canvas, holder


def _drawn(canvas) -> tuple[int, int]:  # type: ignore[no-untyped-def]
    """(colours on screen, pixels the corner label changes)."""
    canvas.render()
    shot = np.asarray(canvas.screenshot(return_img=True), dtype=int)
    canvas.set_case_label_visible(False)
    canvas.render()
    without = np.asarray(canvas.screenshot(return_img=True), dtype=int)
    canvas.set_case_label_visible(True)
    colours = len({tuple(p) for p in shot.reshape(-1, shot.shape[-1])[::7]})
    return colours, int((np.abs(shot - without).sum(axis=2) > 0).sum())


def test_closing_the_window_of_a_canvas_does_not_blank_the_next_one(  # type: ignore[no-untyped-def]
    qtbot, no_old_windows
) -> None:
    remember_case_label(True)
    old, window = _shown(qtbot, in_window=True)
    window.close()  # any window holding a canvas, not only the main and view windows
    assert old._closed
    canvas, _holder = _shown(qtbot, in_window=False)
    qtbot.addWidget(canvas)
    before = _drawn(canvas)
    del old, window
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()
    after = _drawn(canvas)
    assert before[0] > 10 and before[1] > 0
    assert after == before
    canvas.close()


def test_a_close_the_window_ignores_keeps_the_canvas(qtbot) -> None:  # type: ignore[no-untyped-def]
    class Stubborn(QMainWindow):
        def closeEvent(self, event: QCloseEvent) -> None:
            event.ignore()

    from opensees_studio.views.canvas3d import ModelCanvas

    canvas = ModelCanvas()
    window = Stubborn()
    window.setCentralWidget(canvas)
    window.resize(400, 300)
    with qtbot.waitExposed(window):
        window.show()
    window.close()
    qtbot.wait(10)  # the ignored close is forgotten when the event loop turns
    assert not canvas._closed and window.isVisible()
    window.hide()
    assert not canvas._closed
    canvas.close()
    window.setCentralWidget(QMainWindow())  # the canvas goes with Qt's deferred delete
    window.deleteLater()
