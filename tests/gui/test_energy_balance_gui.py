"""The transient case's energy option and the Energy balance plot of the Time History dock."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")
pytest.importorskip("openseespy")

from opensees_studio.core import TransientCase
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.persistence import load_project
from opensees_studio.views.dialogs.case_forms import form_for
from opensees_studio.views.docks.time_history import TimeHistoryView

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "ex1a_canti2d_eq.osmodel"


def _run(tmp_path: Path, energy: bool):  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    case = next(c for c in project.analyses if isinstance(c, TransientCase))
    case = case.model_copy(update={"energy_balance": energy, "n_steps": 200})
    project.analyses = [case if c.id == case.id else c for c in project.analyses]
    return project, case, OpenSeesRunner(project).run(case, results_dir=tmp_path)


@pytest.mark.gui
def test_the_case_form_keeps_the_energy_option(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    case = next(c for c in project.analyses if isinstance(c, TransientCase))
    case = case.model_copy(update={"energy_balance": True})
    form = form_for(case, project.load_patterns, project.analyses)
    qtbot.addWidget(form)
    assert form._energy_balance.isChecked()
    assert form.read().energy_balance


@pytest.mark.gui
def test_the_dock_plots_the_energy_terms(qtbot, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _project, _case, results = _run(tmp_path, energy=True)
    view = TimeHistoryView()
    qtbot.addWidget(view)
    view.set_results(results)
    view.show_energy()
    assert view._trace_list.count() == 5
    assert "%" in view._info.text()


@pytest.mark.gui
def test_without_the_option_the_dock_says_how_to_get_it(qtbot, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _project, _case, results = _run(tmp_path, energy=False)
    view = TimeHistoryView()
    qtbot.addWidget(view)
    view.set_results(results)
    view.show_energy()
    assert view._trace_list.count() == 0
    assert "Energy balance" in view._info.text()
