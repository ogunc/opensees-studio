"""Design → Pile Caps through the dialog, the menu and the 3D view."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
pytest.importorskip("openseespy")

from PySide6.QtCore import Qt

from opensees_studio.views.dialogs.footings import FootingsDialog
from opensees_studio.views.dialogs.pile_caps import PileCapsDialog


def _solved():  # type: ignore[no-untyped-def]
    from tests.integration.test_base_plates_run import _solved

    return _solved()


@pytest.mark.gui
def test_the_dialog_arranges_sizes_and_keeps_the_caps(qtbot) -> None:  # type: ignore[no-untyped-def]
    project, settings, results = _solved()
    project.design = settings
    dialog = PileCapsDialog(project, results)
    qtbot.addWidget(dialog)
    assert dialog._table.rowCount() == 2
    assert dialog.reports() == []
    assert "no pile cap" in dialog._details.toPlainText()
    dialog._table.selectRow(0)
    # A standard arrangement fills the table with the spacing of the form.
    dialog._arrangement.setCurrentIndex(dialog._arrangement.findData(6))
    dialog._arrange()
    assert dialog._piles.rowCount() == 6
    spacing = dialog._fields["spacing"].value() * 1.5
    dialog._fields["spacing"].setValue(spacing)
    dialog.apply_to_selected()
    (cap,) = dialog.settings().pile_caps
    assert cap.node_id == 1 and len(cap.piles) == 6
    assert cap.piles[1][0] - cap.piles[0][0] == pytest.approx(spacing)
    assert "Pile compression" in dialog._details.toPlainText()
    # A pile moved by hand is a custom group.
    dialog._piles.item(0, 0).setText("-90")
    assert dialog._arrangement.currentData() == 0
    dialog.apply_to_selected()
    assert dialog.settings().pile_caps[0].piles[0][0] == -90.0
    dialog._table.selectAll()
    dialog.size_selected()
    assert [r.status for r in dialog.run_check()] == ["OK", "OK"]
    # Two piles in the same place are not a cap.
    first = dialog._piles.item(0, 0).text(), dialog._piles.item(0, 1).text()
    for column, text in enumerate(first):
        dialog._piles.item(1, column).setText(text)
    dialog.apply_to_selected()
    assert "own place" in dialog._summary.text()
    dialog._table.item(1, 0).setCheckState(Qt.CheckState.Unchecked)
    assert [c.node_id for c in dialog.settings().pile_caps] == [1]


@pytest.mark.gui
def test_the_menu_stores_the_caps_and_the_view_draws_them(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    project, _settings, results = _solved()
    window = MainWindow()
    qtbot.addWidget(window)
    window._vm.adopt(project)
    for result in results.values():
        window.results.cases.put(project, result)

    def _accept(self) -> int:  # type: ignore[no-untyped-def]
        self._table.selectRow(0)
        self.size_selected()
        return 1

    monkeypatch.setattr(PileCapsDialog, "exec", _accept)
    window.action("design.pile_caps").trigger()
    design = window._vm.project.design
    assert [c.node_id for c in design.pile_caps] == [1]
    assert "Pile caps: 1 cap(s)." in window._console.toPlainText()
    assert window.results.cases.current(window._vm.project)
    actors = window._canvas.renderer.actors
    assert "footings" in actors and "piles" in actors
    # The footings window leaves that support out.
    footings = FootingsDialog(window._vm.project, results)
    qtbot.addWidget(footings)
    assert [s.node_id for s in footings._supports] == [2]
    window._vm.undo_stack.undo()
    assert window._vm.project.design is None
