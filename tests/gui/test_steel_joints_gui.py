"""Design → Flange Plates, Gussets and HSS Joints: suggest, add, check, keep."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

pytestmark = pytest.mark.gui


def _frame():  # type: ignore[no-untyped-def]
    """The portal of the moment connections, with a HSS brace across it."""
    from opensees_studio.core import ElasticBeamColumn
    from tests.unit.test_moment_connection_check import _portal, _section

    project = _portal()
    project.sections.append(_section(3, "HSS6X6X3_8"))
    project.elements.append(ElasticBeamColumn(id=4, nodes=(1, 4), section_id=3))
    return project


def test_the_dialog_suggests_adds_checks_and_returns_joints(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.steel_joints import SteelJointsDialog

    dialog = SteelJointsDialog(_frame(), {}, elements=frozenset({2, 3, 4}))
    qtbot.addWidget(dialog)
    # The members selected in the model are picked: the beam, the column and the brace.
    plates = dialog._forms["flange_plate"]
    assert (plates.value("beam_element_id"), plates.value("column_element_id")) == (3, 2)
    dialog._suggest()
    assert plates.value("top_width") > 0.0
    dialog._add()

    dialog._kind.setCurrentIndex(dialog._kind.findData("gusset"))
    gusset = dialog._forms["gusset"]
    assert gusset.value("brace_element_id") == 4
    gusset.set_value("end", "j")
    dialog._suggest()
    assert gusset.value("attachment") == "welded"
    assert gusset.value("support") == "corner"
    # What the choices do not use is greyed out.
    assert not gusset._widgets["bolt_rows"].isEnabled()
    assert not gusset._widgets["second_brace_element_id"].isEnabled()
    dialog._add()

    joints = dialog.settings().steel_joints
    assert [(j.type, j.id) for j in joints] == [("flange_plate", 1), ("gusset", 2)]
    # Without results the joints stay, and the dialog says what is missing.
    report = dialog.check()
    assert [r.label for r in report.rows] == ["FP1", "GP2"]
    assert "run the cases first" in dialog._notes.text()

    dialog._table.selectRow(0)
    assert dialog._kind.currentData() == "flange_plate"
    plates.set_value("top_width", 12.0)
    dialog._update()
    assert dialog.settings().steel_joints[0].top_width == 12.0
    dialog._remove()
    assert [j.type for j in dialog.settings().steel_joints] == ["gusset"]


def test_a_value_the_joint_cannot_take_is_explained(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs import steel_joints

    told: list[str] = []
    monkeypatch.setattr(steel_joints.QMessageBox, "warning", lambda *a: told.append(a[2]))
    dialog = steel_joints.SteelJointsDialog(_frame(), {}, elements=frozenset({2, 3}))
    qtbot.addWidget(dialog)
    dialog._add()  # nothing filled in: every size is 0
    dialog._suggest()
    dialog._forms["flange_plate"].set_value("gage", 50.0)
    dialog._add()
    dialog._kind.setCurrentIndex(dialog._kind.findData("hss"))
    dialog._suggest()  # W-shapes only at that joint
    assert dialog.settings().steel_joints == []
    assert len(told) == 3
    assert "greater than 0" in told[0]
    assert told[1] == "The bolt gage does not fit in the flange plates."
    assert told[2] == "Fewer than two HSS members meet at the joint."


def test_the_command_keeps_the_joints_and_undoes_them(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtWidgets import QDialog

    from opensees_studio.views.dialogs.steel_joints import SteelJointsDialog
    from opensees_studio.views.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    window._vm.adopt(_frame())

    def accept(dialog: SteelJointsDialog) -> int:
        dialog._forms["flange_plate"].set_value("beam_element_id", 3)
        dialog._forms["flange_plate"].set_value("column_element_id", 1)
        dialog._suggest()
        dialog._add()
        return int(QDialog.DialogCode.Accepted)

    monkeypatch.setattr(SteelJointsDialog, "exec", accept)
    window.action("design.steel_joints").trigger()
    assert [j.type for j in window._vm.project.design.steel_joints] == ["flange_plate"]
    window._vm.undo_stack.undo()
    design = window._vm.project.design
    assert design is None or design.steel_joints == []


def test_every_text_of_the_form_has_spanish(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core.i18n import translate
    from opensees_studio.views.dialogs.steel_joints import _INTRO, FORMS

    texts = [_INTRO]
    for groups in FORMS.values():
        for title, specs in groups:
            texts.append(title)
            texts += [s.label for s in specs]
            texts += [text for s in specs for text, _value in s.choices]
    assert [t for t in texts if translate(t, "es") is None] == []
