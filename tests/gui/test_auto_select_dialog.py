"""Design → Auto Select Sections: lists, sections, deflection limits, the proposal, Apply."""

from __future__ import annotations

import math

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("openseespy")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QMainWindow

from opensees_studio.core.design.settings import DEFLECTION_PRESETS, DesignSettings
from opensees_studio.viewmodels import ProjectViewModel
from opensees_studio.views.controllers import Shell
from opensees_studio.views.controllers.design import DesignController
from opensees_studio.views.dialogs.auto_select import AutoSelectDialog
from tests.integration.test_auto_select_run import W_LIST, _columns, _solve

pytestmark = pytest.mark.gui


def _project():  # type: ignore[no-untyped-def]
    project, _settings = _columns()
    # The dialog starts from a project with no lists: it makes them itself.
    project.design = DesignSettings(p_delta=True)
    return project


def test_the_dialog_builds_the_lists_and_proposes_for_the_failing_section(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = _project()
    dialog = AutoSelectDialog(project, _solve(project))
    qtbot.addWidget(dialog)

    dialog.add_list("W", W_LIST)
    dialog.set_section_list(1, "W")
    settings = dialog.settings()
    assert [lst.name for lst in settings.auto_select_lists] == ["W"]
    assert {m.element_id: m.auto_select for m in settings.members} == {1: "W", 2: "W", 3: "W"}
    assert settings.p_delta  # the rest of the design settings is kept

    proposal = dialog.run_proposal()
    (change,) = proposal.changes
    # The columns are cantilevers: their free tip is unbraced, so Cb = 1.0 (AISC 360 F1),
    # and W14X68 (passing with the Cb of F1-1) no longer does.
    assert math.isinf(change.current_ratio) and change.proposed == "W14X74"
    assert dialog.chosen_changes() == [change]
    # Unticking a row keeps that section.
    dialog._table.item(0, 0).setCheckState(Qt.CheckState.Unchecked)
    assert dialog.chosen_changes() == []


def test_a_code_fills_the_deflection_limits(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = _project()
    dialog = AutoSelectDialog(project, {})
    qtbot.addWidget(dialog)
    label = "RNC-07 Arto. 7 (L/240 + 0.5 cm)"
    dialog.set_preset(label)
    (limit,) = dialog.settings().deflection_limits
    assert (limit.source, limit.ref_id) == ("case", 1)
    assert limit.divisor == 240.0 and limit.extra == pytest.approx(0.005)
    assert dialog.settings().deflection_preset == label
    assert len(DEFLECTION_PRESETS["IBC Table 1604.3, floor members"]) == 2


def test_apply_changes_the_sections_in_one_undo_step_and_runs_the_cases(  # type: ignore[no-untyped-def]
    qtbot, monkeypatch
) -> None:
    parent = QMainWindow()
    qtbot.addWidget(parent)
    vm = ProjectViewModel()
    project = _project()
    vm.adopt(project)
    results = _solve(project)
    ran: list[str] = []
    log: list[str] = []
    controller = DesignController(
        Shell(
            window=parent, vm=vm, canvas=lambda: None, log=log.append, refresh_actions=lambda: None
        ),  # type: ignore[arg-type, return-value]
        results=lambda: results,
        show_ratios=lambda *a, **k: None,
        run_all=lambda: ran.append("run"),
    )

    def accept(self: AutoSelectDialog) -> int:
        self.add_list("W", W_LIST)
        self.set_section_list(1, "W")
        self.run_proposal()
        return int(QDialog.DialogCode.Accepted)

    monkeypatch.setattr(AutoSelectDialog, "exec", accept)
    controller.auto_select()

    new = project.sections[-1]
    assert new.name == "W14X74" and new.id == 2
    assert {e.section_id for e in project.elements} == {2}
    assert project.design.auto_select_lists[0].name == "W"
    assert ran == ["run"]
    assert log[0] == "Auto select: W8X18 → W14X74 (3 member(s), list W)."
    vm.undo_stack.undo()
    assert {e.section_id for e in project.elements} == {1}
    assert len(project.sections) == 1
    assert project.design.auto_select_lists == []
