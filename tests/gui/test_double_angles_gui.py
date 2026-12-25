"""Design → Double Angles through the dialog and the menu."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from opensees_studio.core import Project, ProjectMeta, UnitSystem
from opensees_studio.core.design.built_up_model import BuiltUpShape
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.views.dialogs.double_angles import (
    ANGLE,
    GAP,
    LEGS,
    NAME,
    SPACING,
    DoubleAnglesDialog,
)


def _project() -> Project:
    return Project(meta=ProjectMeta(units=UnitSystem.US_IN_KIP), ndm=2, ndf=3)


@pytest.mark.gui
def test_the_dialog_proposes_a_name_and_computes_properties(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = DoubleAnglesDialog(_project())
    qtbot.addWidget(dialog)
    dialog.add_pair()
    table = dialog._table
    assert table.item(0, NAME).text() == "2L3X3X1/4"
    angles = table.cellWidget(0, ANGLE)
    angles.setCurrentIndex(angles.findData("L6X4X1_2"))
    table.item(0, GAP).setText("0.375")
    assert table.item(0, NAME).text() == "2L6X4X1/2 s=0.375"
    legs = table.cellWidget(0, LEGS)
    legs.setCurrentIndex(legs.findData("short"))
    assert table.item(0, NAME).text() == "2L6X4X1/2 SLBB s=0.375"
    assert table.item(0, 6).text() == "9.5"  # A = 2 x 4.75
    table.item(0, NAME).setText("Chord")
    table.item(0, GAP).setText("0.5")
    table.item(0, SPACING).setText("24")
    (pair,) = dialog.settings().double_angles
    assert (pair.name, pair.angle, pair.legs, pair.gap) == ("Chord", "L6X4X1_2", "short", 0.5)
    assert pair.connector_spacing == 24.0
    (section,) = dialog.new_sections()
    assert section.name == "Chord" and section.id == 1


@pytest.mark.gui
def test_a_name_taken_twice_or_by_a_built_up_shape_disables_ok(qtbot) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtWidgets import QDialogButtonBox

    project = _project()
    project.design = DesignSettings(
        built_up=[BuiltUpShape(name="BU1", d=20.0, bf=8.0, tf=0.5, tw=0.25)]
    )
    dialog = DoubleAnglesDialog(project)
    qtbot.addWidget(dialog)
    ok = dialog._buttons.button(QDialogButtonBox.StandardButton.Ok)
    dialog.add_pair()
    dialog.add_pair()
    assert not ok.isEnabled() and "used twice" in dialog._message.text()
    dialog._table.item(1, NAME).setText("bu1")
    assert not ok.isEnabled() and "built-up" in dialog._message.text()
    dialog._table.item(1, NAME).setText("Other")
    assert ok.isEnabled()


@pytest.mark.gui
def test_the_menu_stores_pairs_and_sections_in_one_undo_step(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    mw._vm.adopt(_project())

    def _accept(self) -> int:  # type: ignore[no-untyped-def]
        self.add_pair()
        return 1

    monkeypatch.setattr(DoubleAnglesDialog, "exec", _accept)
    assert mw._act_double_angles.isEnabled()
    mw._act_double_angles.trigger()
    project = mw._vm.project
    assert [p.name for p in project.design.double_angles] == ["2L3X3X1/4"]
    assert [s.name for s in project.sections] == ["2L3X3X1/4"]
    assert "Double angles: 1 defined, 1 analysis section(s) added." in mw._console.toPlainText()
    mw._vm.undo_stack.undo()
    assert project.design is None and project.sections == []
