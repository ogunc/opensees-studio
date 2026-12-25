"""Design → Mat Foundations through the dialog and the menu."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
pytest.importorskip("openseespy")

from opensees_studio.views.dialogs.mats import MatsDialog
from tests.integration.test_mat_design_run import GRID, SETTINGS, _run, mat_model


@pytest.mark.gui
def test_the_dialog_lays_out_checks_and_keeps_the_mat(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = mat_model(GRID)
    project.design = SETTINGS
    dialog = MatsDialog(project, _run(project))
    qtbot.addWidget(dialog)
    # The mat of the model is found and checked as the window opens.
    assert dialog._columns.rowCount() == 6
    assert dialog.punching_table.rowCount() == 6
    assert dialog.soil_table.rowCount() == 1
    assert "Largest ratio" in dialog._summary.text()
    dialog._columns.item(0, 1).setText("0.9")
    dialog._fields["settlement_limit"].setValue(0.02)
    dialog.check()
    (mat,) = dialog.settings().mats
    assert mat.columns[0].c_x == 0.9 and mat.settlement_limit == 0.02
    dialog.find_thickness()
    report = dialog.report()
    assert report is not None and report.concrete <= 1.0
    assert "run again" in dialog._summary.text()
    # A cell that is not a number is said, and the last good mat stays.
    dialog._strips.item(0, 1).setText("abc")
    assert dialog.check() is None
    assert "not a positive number" in dialog._summary.text()
    dialog.generate()
    assert dialog.check() is not None


@pytest.mark.gui
def test_a_model_without_a_mat_says_what_to_do(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = mat_model(GRID)
    project.area_springs = []
    dialog = MatsDialog(project, {})
    qtbot.addWidget(dialog)
    assert "Area Springs" in dialog._summary.text()
    dialog.accept()
    assert dialog.settings().mats == []


@pytest.mark.gui
def test_the_menu_stores_the_mat_in_one_undo_step(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    project = mat_model(GRID)
    window = MainWindow()
    qtbot.addWidget(window)
    window._vm.adopt(project)
    for result in _run(project).values():
        window.results.cases.put(project, result)
    monkeypatch.setattr(MatsDialog, "exec", lambda self: 1)
    window.action("design.mats").trigger()
    assert len(window._vm.project.design.mats) == 1
    assert "Mat foundations: 1 mat(s)" in window._console.toPlainText()
    assert window.results.cases.current(window._vm.project)
    window._vm.undo_stack.undo()
    assert window._vm.project.design is None
