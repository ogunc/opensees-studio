"""A closed window finalizes its render window at once, not at Qt's deferred delete.

Left to the deferred delete, the old render window was torn down while the next
window was rendering, and that render died with a segmentation fault (the Linux
GUI job: test_failure_box_opens_in_front_of_the_run_dialog, then
test_real_opensees_crash_shows_its_own_message_in_front, in
tests/gui/test_child_process_runner.py, crashed every time).
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from opensees_studio.views.main_window import MainWindow
from opensees_studio.views.view_window import ViewWindow

pytestmark = pytest.mark.gui

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "cantilever.osmodel"


def _shown_window(qtbot) -> MainWindow:  # type: ignore[no-untyped-def]
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    assert window.files.open_project(EXAMPLE)
    window._main_canvas.render()
    return window


def test_closing_the_main_window_finalizes_its_canvas(qtbot) -> None:  # type: ignore[no-untyped-def]
    window = _shown_window(qtbot)
    canvas = window._main_canvas
    window.close()
    assert canvas._closed
    canvas.render()  # a closed canvas no longer renders, and does not crash


def test_closing_a_view_window_finalizes_its_canvas(qtbot) -> None:  # type: ignore[no-untyped-def]
    window = _shown_window(qtbot)
    window._on_new_view_window()
    view = window._view_windows[-1]
    assert isinstance(view, ViewWindow)
    canvas = view.canvas
    view.close()
    assert canvas._closed
    assert not window._main_canvas._closed
    window._main_canvas.render()
