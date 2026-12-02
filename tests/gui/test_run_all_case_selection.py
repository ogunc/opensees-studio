"""Analyze → Run All Cases: every solved case stays selectable, with its own values."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
pytest.importorskip("openseespy.opensees")

from PySide6.QtWidgets import QApplication, QLabel

from opensees_studio.child_cli import IN_PROCESS_ENV
from opensees_studio.services.results import (
    ModalResults,
    ResponseSpectrumResults,
    StaticResults,
    TransientResults,
)
from opensees_studio.views.docks import (
    DeformedShapeView,
    ForceDiagramView,
    ModeShapeAnimator,
    ResponseSpectrumView,
    TimeHistoryView,
)
from opensees_studio.views.main_window import MainWindow

pytestmark = pytest.mark.gui

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
NAME = "rc_space_frame_3storey"


def _open(qtbot: Any, folder: Path) -> MainWindow:
    (folder / "data").mkdir(parents=True)
    shutil.copy(EXAMPLES / f"{NAME}.osmodel", folder)
    shutil.copy(EXAMPLES / "data" / "RC_space_frame_3storey_motion.txt", folder / "data")
    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(1200, 800)
    assert window.files.open_project(folder / f"{NAME}.osmodel")
    return window


def _run_all(qtbot: Any, window: MainWindow) -> None:
    with qtbot.waitSignal(window._runner.finished, timeout=240_000):
        window.analysis.run_all()
    qtbot.waitUntil(lambda: not window._runner.is_running, timeout=10_000)


def _pick(window: MainWindow, case_id: int) -> Any:
    """Choose a case as the user does, in the Case list."""
    combo = window.results_view.case_combo
    index = combo.findData(case_id)
    assert index >= 0, f"case {case_id} is not listed"
    combo.setCurrentIndex(index)
    assert combo.currentData() == window.results.latest.case_id == case_id
    return window.results.latest


def _case(window: MainWindow, kind: type) -> int:
    solved = window.results.solved(window._vm.project)
    return next(cid for cid, r in solved.items() if isinstance(r, kind))


def _empty_line(window: MainWindow) -> str:
    """The line that replaces a view, or nothing while the view is there."""
    dock = window.display.dock
    assert dock is not None
    widget = dock.widget()
    return (
        widget.text() if isinstance(widget, QLabel) and widget.objectName() == "emptyView" else ""
    )


def _table(window: MainWindow) -> list[list[Any]]:
    """The first table the Results panel shows."""
    panel = window.results_view.panel
    for tab in range(panel._tabs.count()):
        panel._tabs.setCurrentIndex(tab)
        if panel.tables():
            return [list(row) for row in panel.tables()[0].rows]
    return []


def _same_table(left: list[list[Any]], right: list[list[Any]]) -> None:
    assert len(left) == len(right) > 0
    for a, b in zip(left, right, strict=True):
        for x, y in zip(a, b, strict=True):
            if isinstance(x, str):
                assert x == y
            else:
                assert float(x) == pytest.approx(float(y), rel=1e-9, abs=1e-12)


def _same_values(left: Any, right: Any, node_ids: list[int]) -> None:
    """Two results of one case hold the same numbers."""
    assert type(left) is type(right) and left.case_id == right.case_id
    if isinstance(left, TransientResults):
        assert left.n_steps == right.n_steps
        for nid in node_ids:
            np.testing.assert_allclose(
                left.node_disp_history(nid), right.node_disp_history(nid), rtol=1e-9, atol=1e-12
            )
        return
    if isinstance(left, ModalResults):
        np.testing.assert_allclose(left.eigenvalues, right.eigenvalues, rtol=1e-9)
        for mode, shape in left.mode_shapes.items():
            for nid, vector in shape.items():
                np.testing.assert_allclose(vector, right.mode_shapes[mode][nid], atol=1e-7)
        return
    disp = "combined_disp" if isinstance(left, ResponseSpectrumResults) else "node_disp"
    for name in (disp, "node_reaction", "element_forces"):
        mine, other = getattr(left, name), getattr(right, name)
        assert set(mine) == set(other)
        for key, values in mine.items():
            np.testing.assert_allclose(values, other[key], rtol=1e-7, atol=1e-7)


@pytest.fixture(autouse=True)
def _child_process_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(IN_PROCESS_ENV, raising=False)
    monkeypatch.delenv("OPENSEES_STUDIO_CLI_HARD_EXIT_AFTER", raising=False)


def test_every_case_is_listed_and_shows_the_values_of_running_it_alone(qtbot, tmp_path) -> None:  # type: ignore[no-untyped-def]
    window = _open(qtbot, tmp_path / "all")
    _run_all(qtbot, window)
    cases = list(window._vm.project.analyses)
    combo = window.results_view.case_combo
    assert [combo.itemData(i) for i in range(combo.count())] == sorted(c.id for c in cases)
    kinds = {type(r) for r in window.results.solved(window._vm.project).values()}
    assert kinds == {StaticResults, ModalResults, ResponseSpectrumResults, TransientResults}
    # The last case solved is on screen, and the list says so.
    assert combo.currentData() == window.results.latest.case_id

    alone = _open(qtbot, tmp_path / "alone")
    node_ids = [n.id for n in window._vm.project.nodes]
    for case in cases:
        chosen = _pick(window, case.id)
        case_alone = next(c for c in alone._vm.project.analyses if c.id == case.id)
        with qtbot.waitSignal(alone._runner.finished, timeout=240_000) as blocker:
            alone._runner.run(alone._vm.project, case_alone, project_path=alone._vm.path)
        qtbot.waitUntil(lambda: not alone._runner.is_running, timeout=10_000)
        _same_values(chosen, blocker.args[0], node_ids)
        # ... and so does what the Results panel shows for it.
        if not isinstance(chosen, TransientResults):
            _same_table(_table(window), _table(alone))
        assert case.name in window._main_canvas.case_label_text


def test_the_commands_and_the_open_view_follow_the_case(qtbot, tmp_path) -> None:  # type: ignore[no-untyped-def]
    window = _open(qtbot, tmp_path / "all")
    _run_all(qtbot, window)
    display, project = window.display, window._vm.project
    static = [
        cid for cid, r in window.results.solved(project).items() if isinstance(r, StaticResults)
    ]
    modal, spectrum, transient = (
        _case(window, kind) for kind in (ModalResults, ResponseSpectrumResults, TransientResults)
    )

    # Modal: the mode shapes open, the static views do not.
    _pick(window, modal)
    assert window._act_show_mode_shape.isEnabled()
    assert not window._act_show_deformed.isEnabled()
    display.show_mode_shape()
    assert isinstance(display.dock.widget(), ModeShapeAnimator)
    assert "Mode Shape 1" in window._main_canvas.case_label_text

    # A view that does not support the case says so in one line and draws nothing.
    _pick(window, static[0])
    assert _empty_line(window).startswith("Mode Shape Animator shows modal cases, not ")
    assert "Mode Shape" not in window._main_canvas.case_label_text
    assert window._main_canvas._renderer.mode.value == "model"
    assert window.results_view.reactions_panel.rows > 0
    _pick(window, modal)
    assert isinstance(display.dock.widget(), ModeShapeAnimator) and not _empty_line(window)
    assert window._main_canvas._renderer.mode.value == "modal"
    assert window.results_view.reactions_panel.rows == 0

    # Force diagram: another static case is drawn in the same view.
    _pick(window, static[0])
    display.show_force_diagram()
    view = display.dock.widget()
    assert isinstance(view, ForceDiagramView) and window._diagram_renderer.is_drawn
    component = view.current_component()
    first = window.results.diagram_data(project, component).abs_max
    _pick(window, static[-1])
    assert display.dock.widget() is view and view.current_component() is component
    assert window.results.diagram_data(project, component).abs_max != pytest.approx(first)
    # A transient is drawn at its time step; a response spectrum has no step to draw.
    _pick(window, transient)
    assert display.dock.widget() is view and window._diagram_renderer.is_drawn
    _pick(window, spectrum)
    assert _empty_line(window).startswith(
        "Force Diagram shows static, staged, pushover and transient cases"
    )
    assert not window._diagram_renderer.is_drawn and display.mode is None
    _pick(window, static[0])
    assert display.dock.widget() is view and window._diagram_renderer.is_drawn
    assert display.mode == "force"

    # Deformed shape: the peak displacement is the chosen case's.
    display.show_deformed()
    shape = display.dock.widget()
    assert isinstance(shape, DeformedShapeView)
    peak = shape._peak
    _pick(window, static[-1])
    assert display.dock.widget() is shape and shape._peak != pytest.approx(peak)

    # Time history: kept behind the line and back with its traces.
    _pick(window, transient)
    assert window._act_show_time_history.isEnabled()
    display.show_time_history()
    history = display.dock.widget()
    assert isinstance(history, TimeHistoryView)
    history._on_add_trace()
    assert len(history._traces) == 1
    _pick(window, modal)
    assert "transient cases" in _empty_line(window)
    _pick(window, transient)
    assert display.dock.widget() is history and len(history._traces) == 1

    # Spectrum.
    _pick(window, spectrum)
    assert "transient cases" in _empty_line(window)
    display.show_response_spectrum()
    assert isinstance(display.dock.widget(), ResponseSpectrumView)
    _pick(window, static[0])
    assert "response spectrum cases" in _empty_line(window)
    display.back_to_model()
    assert display.dock is None
    QApplication.processEvents()


def test_a_model_change_drops_the_results_of_every_case(qtbot, tmp_path) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.commands import AddNodesCommand
    from opensees_studio.core import Node

    window = _open(qtbot, tmp_path / "all")
    _run_all(qtbot, window)
    assert window.results_view.case_combo.count() == len(window._vm.project.analyses)

    window._vm.apply_command(
        AddNodesCommand(window._vm, [Node(id=987654, coords=(99.0, 0.0, 0.0))])
    )

    assert window.results.latest is None
    assert window.results.solved(window._vm.project) == {}
    assert window.results_view.case_combo.count() == 0
