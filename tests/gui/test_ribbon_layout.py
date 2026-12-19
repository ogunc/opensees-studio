"""The ribbon keeps its place: full width on the first row, at every display scale.

The scale factor is fixed when the QApplication is built, so each scale runs the
window in a process of its own (``ribbon_layout_probe.py``), which sets its factor
itself whatever the machine's display scaling is.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QDockWidget, QToolBar

from opensees_studio.views import window_layout
from opensees_studio.views.main_window import MainWindow

pytestmark = pytest.mark.gui

PROBE = Path(__file__).with_name("ribbon_layout_probe.py")
WIDTHS = (900, 1270)
TOP = Qt.ToolBarArea.TopToolBarArea


@pytest.fixture(scope="module", params=[1.0, 1.25, 1.5], ids=["100", "125", "150"])
def probe(request, tmp_path_factory):  # type: ignore[no-untyped-def]
    scale = request.param
    env = dict(os.environ)
    for name in ("QT_SCREEN_SCALE_FACTORS", "QT_DEVICE_PIXEL_RATIO"):
        env.pop(name, None)
    env.update(
        QT_ENABLE_HIGHDPI_SCALING="0",  # not the display's factor...
        QT_SCALE_FACTOR=str(scale),  # ...but this one
        QT_FONT_DPI="96",
    )
    settings = tmp_path_factory.mktemp("settings")
    run = subprocess.run(
        [sys.executable, str(PROBE), str(settings), *map(str, WIDTHS)],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
        check=False,
    )
    lines = [line for line in run.stdout.splitlines() if line.startswith("{")]
    assert len(lines) == 1, run.stdout + run.stderr
    data = json.loads(lines[0])
    assert data["scale"] == pytest.approx(scale)
    return data


@pytest.mark.parametrize("width", WIDTHS)
def test_the_tabs_start_at_the_left_edge_of_a_full_width_ribbon(probe, width) -> None:
    shot = probe["shots"][str(width)]
    assert shot["window"] >= width  # the window the shot claims, whatever the screen
    x, y, w, _height = shot["bar"]
    assert (x, y, w) == (0, 0, shot["window"])
    assert shot["first_tab"] <= shot["quick_end"] + 10  # right after the quick access buttons
    assert shot["view_top"] >= shot["bar"][3]  # the View toolbar is on the next row


@pytest.mark.parametrize("width", WIDTHS)
def test_groups_neither_overlap_nor_clip(probe, width) -> None:
    shot = probe["shots"][str(width)]
    assert len(shot["pages"]) >= 12
    for page in shot["pages"]:
        right = 0
        for group in page["groups"]:
            x, y, w, h = group["rect"]
            assert x >= right, page["id"]
            right = x + w
            assert w >= group["hint"][0] and h >= group["hint"][1], (page["id"], group)
            assert y + h <= page["viewport"][1], (page["id"], group)
            assert not group["cut"], (page["id"], group["cut"])
        # What does not fit the window is reached with the scroll bar, not cut.
        assert right <= page["viewport"][0] + page["scroll"], page["id"]


def test_home_fits_a_wide_window_without_scrolling(probe) -> None:
    if probe["font"] > 1.0:
        pytest.skip("this machine's interface font is wider than Segoe UI 9 pt")
    home = next(p for p in probe["shots"][str(WIDTHS[-1])]["pages"] if p["id"] == "home")
    assert home["scroll"] == 0


# ── saved state ───────────────────────────────────────────────────
def _open(qtbot) -> MainWindow:  # type: ignore[no-untyped-def]
    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(1250, 760)
    window.show()
    qtbot.waitExposed(window)
    return window


def _bars(window: MainWindow) -> tuple[QToolBar, QToolBar]:
    ribbon = window.findChild(QToolBar, "ribbonToolbar")
    view = window.findChild(QToolBar, "viewToolbar")
    assert ribbon is not None and view is not None
    return ribbon, view


def _ribbon_has_its_row(window: MainWindow) -> bool:
    window.layout().activate()
    ribbon, view = _bars(window)
    return (
        (ribbon.x(), ribbon.y()) == (0, 0)
        and ribbon.width() == window.width()
        and view.y() >= ribbon.height()
    )


def _side_by_side(window: MainWindow) -> None:
    """The layout of the builds before version 4: View, then the ribbon, on one row."""
    ribbon, view = _bars(window)
    for bar in (view, ribbon):
        window.removeToolBarBreak(bar)
        window.removeToolBar(bar)
    for bar in (view, ribbon):
        window.addToolBar(TOP, bar)
        bar.show()
    assert not _ribbon_has_its_row(window)


@pytest.mark.parametrize("version", [3, window_layout.LAYOUT_VERSION])
def test_a_saved_squeezed_ribbon_gets_its_row_back(qtbot, version) -> None:
    window = _open(qtbot)
    _side_by_side(window)
    state = window.saveState(version)
    window.close()
    settings = QSettings()
    settings.setValue(window_layout.STATE_KEY, state)
    if version == 3:  # an older build wrote no version key
        settings.remove(window_layout.VERSION_KEY)

    again = _open(qtbot)
    try:
        assert _ribbon_has_its_row(again)
    finally:
        again.close()


def test_a_corrupt_state_leaves_the_window_as_built(qtbot) -> None:
    window = _open(qtbot)
    state = window.saveState(window_layout.LAYOUT_VERSION)
    window.close()
    settings = QSettings()
    settings.setValue(window_layout.STATE_KEY, state[: state.size() // 2])
    settings.setValue(window_layout.VERSION_KEY, window_layout.LAYOUT_VERSION)

    again = _open(qtbot)
    try:
        assert _ribbon_has_its_row(again)
        console = next(d for d in again._layout_docks if d.objectName() == "consoleDock")
        assert console.isVisible()
    finally:
        again.close()


def test_reset_layout_and_the_classic_menus_leave_no_gap(qtbot) -> None:
    window = _open(qtbot)
    try:
        _side_by_side(window)
        window._act_reset_layout.trigger()
        assert _ribbon_has_its_row(window)
        window._act_use_ribbon.setChecked(False)
        window.layout().activate()
        _ribbon, view = _bars(window)
        assert view.y() <= window.menuBar().height()
        window._act_use_ribbon.setChecked(True)
        assert _ribbon_has_its_row(window)
    finally:
        window._act_use_ribbon.setChecked(True)
        window.close()


def _hide_every_panel(window: MainWindow) -> list[QDockWidget]:
    docks = [d for d in window.findChildren(QDockWidget) if d.parent() is window]
    for dock in docks:
        dock.hide()
    assert docks and not any(d.isVisible() for d in docks)
    return docks


def test_a_layout_with_every_panel_hidden_is_repaired(qtbot) -> None:
    """Every panel hidden, the layout saved on closing, a new window built and shown from it.

    macOS crashed in ``MainWindow.show()`` after such a layout had been saved (slice 24,
    the GUI suite, three runs in a row); Linux and Windows did not. Whatever a platform
    does with it, the window does not start without a single panel: it restores the
    layout as built instead, so the user is never left with an empty frame either.
    """
    window = _open(qtbot)
    _hide_every_panel(window)
    window.close()  # saves the layout, as a user quitting does
    state = QSettings().value(window_layout.STATE_KEY)
    assert state is not None

    again = _open(qtbot)
    try:
        assert _ribbon_has_its_row(again)
        visible = {d.objectName() for d in again._layout_docks if d.isVisible()}
        assert {"modelExplorerDock", "propertiesDock", "consoleDock"} <= visible, visible
    finally:
        again.close()
