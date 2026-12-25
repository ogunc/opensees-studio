"""Define → Pattern Live Load: what the dialog plans and the one undo step it makes."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QMainWindow

from opensees_studio.viewmodels import ProjectViewModel
from opensees_studio.views.controllers import Shell
from opensees_studio.views.controllers.patterns import PatternsController
from opensees_studio.views.dialogs.pattern_live_load import PatternLiveLoadDialog
from tests.unit.test_pattern_live_load import three_spans

pytestmark = pytest.mark.gui


def test_it_shows_the_bays_and_follows_the_options(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = PatternLiveLoadDialog(three_spans())
    qtbot.addWidget(dialog)
    assert dialog.settings().case_ids == [1]
    assert dialog.names.count() == 4
    dialog.adjacent.setChecked(False)
    assert dialog.names.count() == 2
    plan = dialog.plan()
    assert plan is not None and plan.changed == 1
    dialog.lateral.setChecked(True)
    plan = dialog.plan()
    assert plan is not None and plan.changed == 2


def test_a_case_with_self_weight_cannot_be_accepted(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = three_spans()
    project.load_patterns[0].self_weight = 1.0
    dialog = PatternLiveLoadDialog(project)
    qtbot.addWidget(dialog)
    ok = dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert dialog.plan() is None and not ok.isEnabled()
    dialog.cases.item(0).setCheckState(Qt.CheckState.Unchecked)
    assert ok.isEnabled()


def test_ok_is_one_undo_step(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    parent = QMainWindow()
    qtbot.addWidget(parent)
    vm = ProjectViewModel()
    vm.adopt(three_spans())
    log: list[str] = []
    controller = PatternsController(
        Shell(
            window=parent,
            vm=vm,
            canvas=lambda: None,  # type: ignore[arg-type, return-value]
            log=log.append,
            refresh_actions=lambda: None,
        ),
        new_project=lambda: None,
    )
    monkeypatch.setattr(PatternLiveLoadDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    before = vm.project.model_dump_json()  # type: ignore[union-attr]
    controller.pattern_live_load()
    assert "4 arrangement(s)" in log[-1]
    assert vm.undo_stack.count() == 1
    vm.undo_stack.undo()
    assert vm.project.model_dump_json() == before  # type: ignore[union-attr]
    vm.undo_stack.redo()
    assert len(vm.project.analyses) == 7  # type: ignore[union-attr]
