"""The buckling case form, its results in the Results panel and the buckled shapes on screen."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
pytest.importorskip("openseespy")

from opensees_studio.core import BucklingCase
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.results import BucklingResults
from opensees_studio.views.dialogs.case_forms import form_for
from opensees_studio.views.docks.mode_shape_animator import ModeShapeAnimator
from opensees_studio.views.docks.results_panel import ResultsPanel
from opensees_studio.views.main_window import MainWindow


def _cantilever():  # type: ignore[no-untyped-def]
    from tests.integration.test_buckling_run import FIXED, _column

    project = _column(2, FIXED, (False,) * 6)
    case = BucklingCase(id=1, name="Euler", pattern_ids=[1], n_modes=2)
    project.analyses.append(case)
    results = OpenSeesRunner(project).run(case)
    assert isinstance(results, BucklingResults)
    return project, results


@pytest.mark.gui
def test_the_case_form_round_trips(qtbot) -> None:  # type: ignore[no-untyped-def]
    from tests.integration.test_buckling_run import FIXED, _column

    project = _column(2, FIXED, (False,) * 6)
    case = BucklingCase(id=4, name="Gravity", pattern_ids=[1], pattern_factors=[1.4], n_modes=5)
    form = form_for(case, project.load_patterns, [case])
    qtbot.addWidget(form)
    assert form._n_modes.value() == 5
    assert form.read() == case  # the pattern keeps its factor


@pytest.mark.gui
def test_the_results_panel_lists_factors_and_members(qtbot) -> None:  # type: ignore[no-untyped-def]
    project, results = _cantilever()
    panel = ResultsPanel()
    qtbot.addWidget(panel)
    panel.show_results(results, project)
    names = [panel._tabs.tabText(i) for i in range(panel._tabs.count())]
    assert names == ["Load factors", "Members"]
    panel._tabs.setCurrentIndex(0)
    (factors,) = panel.tables()
    assert [row[0] for row in factors.rows] == [1, 2]
    panel._tabs.setCurrentIndex(1)
    (members,) = panel.tables()
    label, reference, critical = members.rows[0]
    assert label == "B1"
    assert reference == pytest.approx(-1000.0)
    assert critical == pytest.approx(results.load_factors[0] * -1000.0)


@pytest.mark.gui
def test_the_buckled_shapes_animate(qtbot) -> None:  # type: ignore[no-untyped-def]
    project, results = _cantilever()
    window = MainWindow()
    qtbot.addWidget(window)
    window._vm.adopt(project)
    window.results.cases.put(window._vm.project, results)
    window.results_view.show(results)
    assert window.action("display.show_mode_shape").isEnabled()
    window.display.show_mode_shape()
    animator = window.display.dock.widget()
    assert isinstance(animator, ModeShapeAnimator)
    assert animator._mode_combo.itemText(0).startswith("Mode 1  —  λ = ")
    assert window.display.mode == "mode"
