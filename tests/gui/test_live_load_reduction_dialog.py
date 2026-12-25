"""Design → Live Load Reduction: the dialog, its typed cells, the report and the memory."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QMainWindow

from opensees_studio.core import Project
from opensees_studio.services.report_live_load import live_load_section
from opensees_studio.viewmodels import ProjectViewModel
from opensees_studio.views.controllers import Shell
from opensees_studio.views.controllers.design import DesignController
from opensees_studio.views.dialogs.live_load_reduction import LiveLoadReductionDialog
from tests.unit.test_live_load_reduction import building

pytestmark = pytest.mark.gui


@pytest.fixture
def project() -> Project:
    return building(1)[0]


def test_it_starts_with_the_live_cases_and_shows_every_member(qtbot, project) -> None:  # type: ignore[no-untyped-def]
    dialog = LiveLoadReductionDialog(project)
    qtbot.addWidget(dialog)
    chosen = dialog.reduction_settings()
    assert chosen is not None
    assert [c.case_id for c in chosen.cases] == [1]
    assert dialog.table.rowCount() == len(dialog.report().members) > 0
    dialog.enabled_box.setChecked(False)
    assert dialog.reduction_settings() is None
    assert dialog.table.rowCount() == 0


def test_a_typed_factor_is_kept_and_an_emptied_cell_goes_back(qtbot, project) -> None:  # type: ignore[no-untyped-def]
    dialog = LiveLoadReductionDialog(project)
    qtbot.addWidget(dialog)
    before = dialog.report().members[0]
    dialog.table.item(0, 7).setText("0.45")
    chosen = dialog.reduction_settings()
    assert chosen is not None
    assert {o.element_id for o in chosen.overrides} == set(before.element_ids)
    row = next(m for m in dialog.report().members if m.element_ids == before.element_ids)
    assert row.factor == 0.45
    index = dialog.report().members.index(row)
    dialog.table.item(index, 7).setText("3")  # above 1: refused
    assert dialog.report().members[index].factor == 0.45
    dialog.table.item(index, 7).setText("")
    assert dialog.reduction_settings().overrides == []  # type: ignore[union-attr]


def test_unticking_the_case_leaves_nothing_to_reduce(qtbot, project) -> None:  # type: ignore[no-untyped-def]
    dialog = LiveLoadReductionDialog(project)
    qtbot.addWidget(dialog)
    dialog.cases.item(0, 0).setCheckState(Qt.CheckState.Unchecked)
    assert dialog.settings().live_load_reduction is None


def test_ok_stores_the_settings_in_one_undo_step(qtbot, project, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    parent = QMainWindow()
    qtbot.addWidget(parent)
    vm = ProjectViewModel()
    vm.adopt(project)
    log: list[str] = []
    controller = DesignController(
        Shell(
            window=parent, vm=vm, canvas=lambda: None, log=log.append, refresh_actions=lambda: None
        ),
        results=lambda: {},
        show_ratios=lambda *_a: None,
    )
    monkeypatch.setattr(LiveLoadReductionDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    assert live_load_section(vm.project, lambda *_a: "") == ""
    controller.live_load_reduction()
    assert vm.project.design.live_load_reduction.code == "ASCE 7-22"
    assert "ASCE 7-22" in log[-1]
    assert "<h2>Live load reduction</h2>" in live_load_section(vm.project, lambda *_a: "")
    vm.undo_stack.undo()
    assert vm.project.design is None or vm.project.design.live_load_reduction is None
