"""The small corner label naming the case or load pattern on screen (View → Show Case Label)."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtGui import QFontMetricsF
from PySide6.QtWidgets import QApplication

from opensees_studio.core import (
    LinearTimeSeries,
    Node,
    PlainLoadPattern,
    Project,
)
from opensees_studio.core.loads import NodalLoad
from opensees_studio.services.results import StaticResults
from opensees_studio.views.canvas3d.corner_overlay import (
    MARGIN,
    PADDING_Y,
    Run,
    case_label_enabled,
    elide_line,
    remember_case_label,
)
from opensees_studio.views.canvas3d.style import RenderStyle

pytestmark = pytest.mark.gui


def _project(size: float, *patterns: str) -> Project:
    return Project(
        ndm=3,
        ndf=6,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0)),
            Node(id=2, coords=(size, 0.0, size)),
            Node(id=3, coords=(0.0, size, 0.0)),
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=k,
                name=name,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=2, forces=(0.0, 0.0, -1.0, 0.0, 0.0, 0.0))],
            )
            for k, name in enumerate(patterns, start=1)
        ],
    )


@pytest.fixture
def canvas(qtbot, no_old_windows):  # type: ignore[no-untyped-def]
    from opensees_studio.views.canvas3d import ModelCanvas

    remember_case_label(True)
    widget = ModelCanvas()
    qtbot.addWidget(widget)
    widget.resize(900, 600)
    with qtbot.waitExposed(widget):
        widget.show()
    yield widget
    widget.close()


def _drawn_height(canvas) -> int:  # type: ignore[no-untyped-def]
    """Rows of pixels the label changes, from screenshots with and without it.

    A camera change resizes the screen-sized markers 120 ms later
    (``_screen_scale_timer``). On a slow runner that update fired between the two
    screenshots and changed far more than the label (174 or 124 rows instead of 28
    on macOS), whether it was pending before the measurement or started during
    it. It is done first, and held while the two screenshots are taken.
    """
    timer = canvas._screen_scale_timer
    for _ in range(5):
        if not timer.isActive():
            break
        timer.stop()
        canvas._refresh_screen_sizes()
    timer.blockSignals(True)
    try:
        canvas.set_case_label_visible(True)
        canvas.render()
        with_label = np.asarray(canvas.screenshot(return_img=True), dtype=int)
        canvas.set_case_label_visible(False)
        canvas.render()
        without = np.asarray(canvas.screenshot(return_img=True), dtype=int)
    finally:
        timer.blockSignals(False)
    canvas.set_case_label_visible(True)
    rows = np.flatnonzero(np.abs(with_label - without).sum(axis=2).max(axis=1) > 0)
    return int(rows.max() - rows.min() + 1) if rows.size else 0


def test_the_label_keeps_its_height_at_any_zoom_and_model_size(canvas) -> None:  # type: ignore[no-untyped-def]
    heights = []
    for size in (1.0, 500.0):
        canvas._renderer.render(_project(size, "DEAD", "LIVE"))
        canvas.set_result_label("Case: DEAD")
        canvas.reset_camera()
        for factor in (1.0, 4.0):
            canvas.camera.Zoom(factor)
            heights.append(_drawn_height(canvas))
    dpr = canvas.devicePixelRatioF()
    line = QFontMetricsF(QApplication.font()).height()
    expected = int(np.ceil((line + 2 * PADDING_Y) * dpr))
    assert heights[0] > 0
    assert heights == [heights[0]] * 4
    assert abs(heights[0] - expected) <= 6  # anti-aliasing smears the edge
    assert heights[0] < 0.1 * canvas.height() * dpr


def test_it_stays_in_the_top_left_corner(canvas) -> None:  # type: ignore[no-untyped-def]
    canvas._renderer.render(_project(5.0, "DEAD", "LIVE"))
    canvas.set_result_label("Case: DEAD")
    width, height = canvas._case_label.size
    dpr = canvas.devicePixelRatioF()
    assert MARGIN * dpr + height < canvas.height() * dpr / 4
    assert MARGIN * dpr + width < canvas.width() * dpr / 2


def test_it_offers_the_patterns_drawn_and_names_the_case_above_them(canvas) -> None:  # type: ignore[no-untyped-def]
    key = canvas._pattern_key
    canvas._renderer.render(_project(5.0, "DEAD", "LIVE"))
    assert [e.name for e in key.entries] == ["DEAD", "LIVE"]
    assert key.isVisible() and not canvas._case_label.visible

    canvas.set_view_settings(canvas.view_settings.with_changes(load_pattern_id=2))
    assert [e.name for e in key.entries] == ["LIVE"]

    canvas.set_result_label("Case: 1.2D + 1.6L")
    assert canvas._case_label.shown == ["Case: 1.2D + 1.6L"]
    assert key.isVisible()  # the loads still drawn keep their key, under the name

    canvas.set_result_label(None)
    assert key.isVisible() and not canvas._case_label.visible

    canvas.set_view_settings(canvas.view_settings.with_changes(show_loads=False))
    assert not canvas._case_label.visible and not key.isVisible()


def test_a_long_name_is_elided_on_one_line(canvas) -> None:  # type: ignore[no-untyped-def]
    canvas._renderer.render(_project(5.0, "DEAD"))
    canvas.set_result_label("Case: " + "a very long combination name " * 12)
    shown = canvas._case_label.shown
    assert len(shown) == 1 and shown[0].endswith("…")
    assert canvas._case_label.size[0] < canvas.width() * canvas.devicePixelRatioF() / 2


def test_eliding_keeps_the_runs_that_fit(qtbot) -> None:  # type: ignore[no-untyped-def]
    metrics = QFontMetricsF(QApplication.font())
    line = [Run("DEAD ", "#ff0000"), Run("LIVE ", "#00ff00"), Run("WIND", "#0000ff")]
    width = metrics.horizontalAdvance("DEAD LIVE …") + 1.0
    cut = elide_line(line, metrics, width)
    assert [run.color for run in cut[:2]] == ["#ff0000", "#00ff00"]
    assert cut[-1].text.endswith("…")
    assert elide_line(line, metrics, 1e4) == line


def test_a_dark_canvas_takes_light_text_on_dark_paper(canvas) -> None:  # type: ignore[no-untyped-def]
    canvas._renderer.render(_project(5.0, "DEAD", "LIVE"))
    canvas.set_result_label("Case: DEAD")
    light = canvas._case_label._actor
    canvas.apply_style(RenderStyle(background_top="#1b2027", background_bottom="#0f1216"))
    assert canvas._case_label.visible and canvas._case_label._actor is not light


def test_the_toggle_hides_it_and_is_remembered(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    remember_case_label(True)
    window = MainWindow()
    qtbot.addWidget(window)
    window._vm.new_project()
    window.results_view.on_finished(
        StaticResults(
            case_id=1,
            case_name="DEAD",
            n_steps=1,
            node_disp={1: np.zeros((1, 6))},
            element_forces={1: np.zeros((1, 12))},
        )
    )
    label = window._main_canvas._case_label
    action = window.action("view.case_label")
    try:
        assert action.isChecked() and label.visible

        action.trigger()
        assert not label.visible
        assert not case_label_enabled()

        # The choice is kept: a new window starts without it, and can bring it back.
        second = MainWindow()
        qtbot.addWidget(second)
        assert not second.action("view.case_label").isChecked()
        second._main_canvas.set_result_label("Case: DEAD")
        assert not second._main_canvas._case_label.visible
        second.action("view.case_label").trigger()
        assert second._main_canvas._case_label.visible and case_label_enabled()
    finally:
        remember_case_label(True)
