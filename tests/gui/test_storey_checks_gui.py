"""The Seismic checks tab of the Results panel and Design → Storey Seismic Checks.

The NSCM Ejemplo III with its spectral cases left unscaled: the tab must ask
for Ec. 8.2-14's factors, and Apply scale factors must write them in one undo
step.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("openseespy.opensees")

from PySide6.QtWidgets import QWidget

from opensees_studio.commands import SetSpectrumScaleFactorsCommand
from opensees_studio.core.analysis import ResponseSpectrumCase
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.report_storey_checks import translated_table
from opensees_studio.viewmodels.project_vm import ProjectViewModel
from opensees_studio.views.dialogs.storey_checks import StoreyChecksDialog
from opensees_studio.views.docks.results_panel import ResultsPanel
from opensees_studio.views.docks.storey_checks_view import StoreyChecksView

pytestmark = pytest.mark.gui

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "nscm_ejemplo_iii.osmodel"


@pytest.fixture(scope="module")
def solved(tmp_path_factory):  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    for k, case in enumerate(project.analyses):
        if isinstance(case, ResponseSpectrumCase):
            project.analyses[k] = case.model_copy(update={"scale_factor": 1.0})
    runner = OpenSeesRunner(project)
    out = tmp_path_factory.mktemp("storey_checks")
    results = {
        case.id: runner.run(case, results_dir=out)
        for case in project.analyses
        if case.type in ("Static", "ResponseSpectrum")
    }
    return project, results


def _spectral(project) -> dict[str, int]:  # type: ignore[no-untyped-def]
    return {c.name: c.id for c in project.analyses if isinstance(c, ResponseSpectrumCase)}


def test_the_results_panel_offers_the_scale_factors(qtbot, solved) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    panel = ResultsPanel()
    qtbot.addWidget(panel)
    applied: list[dict[int, float]] = []
    panel.case_results = lambda: results
    panel.apply_scales = applied.append
    panel.show_results(results[1], project)
    names = [panel._tabs.tabText(i) for i in range(panel._tabs.count())]
    assert "Seismic checks" in names
    view = panel._tabs.widget(names.index("Seismic checks"))
    assert isinstance(view, StoreyChecksView)
    ids = _spectral(project)
    assert view.updates == {
        ids["RS X"]: pytest.approx(1.229, abs=0.002),
        ids["RS Y"]: pytest.approx(1.201, abs=0.002),
    }
    assert view.tabs.count() == 3  # scaling, X, Y
    panel._tabs.setCurrentWidget(view)
    assert panel.tables()[0].title == "Spectrum scaling"
    view.apply_button.click()
    assert applied == [view.updates]
    assert not view.apply_button.isEnabled()


def test_apply_writes_every_factor_as_one_undo_step(qtbot, solved) -> None:  # type: ignore[no-untyped-def]
    project, _results = solved
    parent = QWidget()
    qtbot.addWidget(parent)
    vm = ProjectViewModel(parent)
    vm.adopt(project.model_copy(deep=True))
    ids = _spectral(project)
    vm.apply_command(SetSpectrumScaleFactorsCommand(vm, {ids["RS X"]: 1.229, ids["RS Y"]: 1.201}))
    scaled = {c.name: c.scale_factor for c in vm.project.analyses if c.id in ids.values()}
    assert scaled == {"RS X": 1.229, "RS Y": 1.201}
    vm.undo_stack.undo()
    assert all(c.scale_factor == 1.0 for c in vm.project.analyses if c.id in ids.values())


def test_the_dialog_saves_its_settings_and_checks(qtbot, solved) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    dialog = StoreyChecksDialog(project, results)
    qtbot.addWidget(dialog)
    assert dialog.code.currentData() == "nscm2021"  # from the project's design spectrum
    tables = dialog.run_check()
    assert [t.title.split(" —")[0] for t in tables] == [
        "Spectrum scaling",
        "Storey checks X",
        "Storey checks Y",
    ]
    dialog.category.setCurrentIndex(dialog.category.findData("C"))
    settings = dialog.settings().storey_checks
    assert settings is not None
    assert settings.code == "nscm2021" and settings.category == "C"
    assert settings.gravity == []  # the cases found by name, kept implicit
    spanish = translated_table(tables[1], "es")
    assert spanish.title.startswith("Chequeos por piso X — NSCM Managua")
    assert "Irregularidades" in spanish.columns
