"""Accidental eccentricity and several directions of a response spectrum case in the GUI."""

from __future__ import annotations

import numpy as np
import pytest
from PySide6.QtWidgets import QWidget

from opensees_studio.commands.analysis import SetSpectrumScaleFactorsCommand
from opensees_studio.core import (
    ModalCase,
    Project,
    ResponseSpectrum,
    ResponseSpectrumCase,
    SpectrumDirection,
)
from opensees_studio.core.accidental_torsion import FloorTorque
from opensees_studio.services.results import ResponseSpectrumResults, SpectrumDirectionResult
from opensees_studio.services.spectrum import ModeContribution
from opensees_studio.viewmodels.project_vm import ProjectViewModel
from opensees_studio.views.dialogs.case_forms import ResponseSpectrumCaseForm
from opensees_studio.views.docks.response_spectrum import ResponseSpectrumView
from opensees_studio.views.docks.results_panel import ResultsPanel

pytestmark = pytest.mark.gui

CASE = ResponseSpectrumCase(
    id=2,
    name="RS XY",
    modal_case_id=1,
    spectrum_id=1,
    direction=1,
    accidental_eccentricity=0.05,
    other_directions=[SpectrumDirection(direction=2, spectrum_id=2, scale_factor=0.7)],
    directional_combination="ABS",
    orthogonal_factor=0.3,
)


def _results() -> ResponseSpectrumResults:
    def part(direction: int, ratio: float) -> SpectrumDirectionResult:
        mode = ModeContribution(1, 0.5, 2.0, 12.57, 1.0, 1.0, ratio, 3.0, {1: np.zeros(3)})
        return SpectrumDirectionResult(
            direction, [mode], torques=[FloorTorque("Roof", 3.0, 100.0, 0.3, 30.0)]
        )

    parts = [part(1, 0.8), part(2, 0.6)]
    return ResponseSpectrumResults(
        case_id=2,
        case_name="RS XY",
        direction=1,
        combination="CQC",
        combined_disp={1: np.zeros(3)},
        modes=parts[0].modes,
        directions=parts,
        directional_combination="ABS",
    )


def test_the_form_reads_back_what_it_shows(qtbot) -> None:  # type: ignore[no-untyped-def]
    form = ResponseSpectrumCaseForm([], [])
    qtbot.addWidget(form)
    assert not form._directional.isEnabled()
    form.populate(CASE)
    assert form._directional.isEnabled() and form._share.isEnabled()
    assert form.read(2) == CASE
    form._others[0].use.setChecked(False)
    assert form.read(2).other_directions == []
    assert not form._share.isEnabled()


def test_the_dock_shows_one_direction_at_a_time(qtbot) -> None:  # type: ignore[no-untyped-def]
    view = ResponseSpectrumView()
    qtbot.addWidget(view)
    spectra = [
        ResponseSpectrum(id=i, name=f"S{i}", periods=[0.1, 1.0], accelerations=[3.0, 1.0])
        for i in (1, 2)
    ]
    view.set_results(_results(), spectra[0], spectra[1:])
    assert not view._direction_row.isHidden()
    assert view._table.item(0, 5).text() == "80.00"
    view._direction.setCurrentIndex(1)
    assert view._table.item(0, 5).text() == "60.00"
    assert "DOF 1 and 2 (100 % + 30 %)" in view._info.text()


def test_the_results_panel_has_the_torques(qtbot) -> None:  # type: ignore[no-untyped-def]
    panel = ResultsPanel()
    qtbot.addWidget(panel)
    panel.show_results(_results(), Project(ndm=3, ndf=6))
    names = [panel._tabs.tabText(i) for i in range(panel._tabs.count())]
    assert "Accidental torsion" in names


def test_scale_factors_go_to_their_direction_and_undo(qtbot) -> None:  # type: ignore[no-untyped-def]
    parent = QWidget()
    qtbot.addWidget(parent)
    vm = ProjectViewModel(parent)
    vm.adopt(Project(ndm=3, ndf=6, analyses=[ModalCase(id=1, name="M"), CASE.model_copy()]))
    vm.apply_command(SetSpectrumScaleFactorsCommand(vm, {2: 1.2, (2, 2): 0.9}))
    assert [d.scale_factor for d in vm.project.analyses[1].all_directions()] == [1.2, 0.9]
    vm.undo_stack.undo()
    assert [d.scale_factor for d in vm.project.analyses[1].all_directions()] == [1.0, 0.7]
