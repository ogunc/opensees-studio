"""Design → Member Classification through the dialog and the menu."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from opensees_studio.views.dialogs.member_classification import MemberClassificationDialog


def _portal():  # type: ignore[no-untyped-def]
    from tests.unit.test_direct_analysis import _portal

    return _portal()


@pytest.mark.gui
def test_the_dialog_lists_members_and_sets_roles(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = _portal()
    dialog = MemberClassificationDialog(project)
    qtbot.addWidget(dialog)
    assert dialog.member_count() == 3
    assert dialog._table.item(0, 1).text() == "1"
    assert dialog._roles[1].currentText() == "Auto (column)"
    assert dialog._table.item(2, 3).text() == "240"
    dialog.set_role(3, "brace")
    settings = dialog.settings()
    assert [(m.element_id, m.role) for m in settings.members] == [(3, "brace")]
    # Back to auto removes the override.
    project.design = settings
    again = MemberClassificationDialog(project)
    qtbot.addWidget(again)
    assert again._roles[3].currentData() == "brace"
    again.set_role(3, None)
    assert again.settings().members == []


@pytest.mark.gui
def test_the_menu_stores_the_roles_in_one_undo_step(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    mw._vm.adopt(_portal())

    def _accept(self) -> int:  # type: ignore[no-untyped-def]
        self.set_role(1, "beam")
        return 1

    monkeypatch.setattr(MemberClassificationDialog, "exec", _accept)
    assert mw._act_member_classification.isEnabled()
    mw._act_member_classification.trigger()
    project = mw._vm.project
    assert project.design.member(1).role == "beam"
    assert "Member classification: 3 member(s)" in mw._console.toPlainText()
    mw._vm.undo_stack.undo()
    assert project.design is None


@pytest.mark.gui
def test_an_entered_length_is_shown_and_marked(qtbot) -> None:  # type: ignore[no-untyped-def]
    """The lengths the check uses: an override wins over the bracing points."""
    from opensees_studio.core.design.settings import DesignSettings, SteelMemberDesign

    project = _portal()
    auto = MemberClassificationDialog(project)
    qtbot.addWidget(auto)
    assert not auto._table.item(2, 5).text().endswith("*")
    project.design = DesignSettings(members=[SteelMemberDesign(element_id=3, length_minor=1.5)])
    dialog = MemberClassificationDialog(project)
    qtbot.addWidget(dialog)
    assert dialog._table.item(2, 5).text() == "1.5 *"
    assert dialog._table.item(2, 4).text() == auto._table.item(2, 4).text()


@pytest.mark.gui
def test_lengths_go_back_to_automatic(qtbot) -> None:  # type: ignore[no-untyped-def]
    """The button drops the entered lengths of the selected members, nothing else."""
    from opensees_studio.core.design.settings import DesignSettings, SteelMemberDesign

    project = _portal()
    auto = MemberClassificationDialog(project)
    qtbot.addWidget(auto)
    project.design = DesignSettings(
        members=[
            SteelMemberDesign(element_id=3, length_minor=1.5, length_ltb=1.5, k_major=2.0),
            SteelMemberDesign(element_id=1, length_major=9.0),
        ]
    )
    dialog = MemberClassificationDialog(project)
    qtbot.addWidget(dialog)
    assert not dialog._automatic.isEnabled()
    dialog._table.selectRow(2)
    assert dialog._automatic.isEnabled()
    dialog._automatic.click()
    assert dialog._table.item(2, 5).text() == auto._table.item(2, 5).text()
    members = {m.element_id: m for m in dialog.settings().members}
    assert members[3] == SteelMemberDesign(element_id=3, k_major=2.0)
    assert members[1].length_major == 9.0  # not selected
    dialog.reset_lengths([1])
    assert 1 not in {m.element_id for m in dialog.settings().members}
