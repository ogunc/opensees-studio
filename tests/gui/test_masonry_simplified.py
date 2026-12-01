"""Masonry → Simplified Check (phase M3): the dialog, its report, and the data it keeps."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from opensees_studio.commands import SetMasonryWallsCommand
from opensees_studio.core.masonry import MasonryWall
from opensees_studio.core.masonry.simplified import SimplifiedCheckSettings
from opensees_studio.viewmodels import ProjectViewModel
from opensees_studio.views.dialogs.masonry_simplified import SimplifiedCheckDialog


def _box() -> list[MasonryWall]:
    corners = [(0.0, 0.0), (8.0, 0.0), (8.0, 6.0), (0.0, 6.0)]
    return [
        MasonryWall(
            id=i + 1, start=corners[i], end=corners[(i + 1) % 4], height=2.5, thickness=0.15
        )
        for i in range(4)
    ]


def _vm() -> ProjectViewModel:
    vm = ProjectViewModel()
    vm.new_project()
    assert vm.project is not None
    vm.project.masonry_walls.extend(_box())
    return vm


@pytest.mark.gui
def test_the_dialog_shows_every_storey_wall_and_condition(qtbot, tmp_path) -> None:  # type: ignore[no-untyped-def]
    vm = _vm()
    assert vm.project is not None
    dlg = SimplifiedCheckDialog(vm.project)
    qtbot.addWidget(dlg)
    assert dlg.check() is not None
    assert dlg.storeys.rowCount() == 1
    assert dlg.walls.rowCount() == 4  # two walls in each direction
    assert dlg.conditions.rowCount() > 5
    assert dlg.ok_button.isEnabled() and dlg.report_button.isEnabled()
    # A coefficient of one's own replaces the code's.
    dlg.manual_check.setChecked(True)
    dlg.c_field.setValue(0.25)
    result = dlg.check()
    assert result is not None and result.coefficient == pytest.approx(0.25)
    assert dlg.settings().coefficient == pytest.approx(0.25)


@pytest.mark.gui
def test_the_report_saves_as_pdf_html_and_markdown(qtbot, tmp_path) -> None:  # type: ignore[no-untyped-def]
    vm = _vm()
    assert vm.project is not None
    dlg = SimplifiedCheckDialog(vm.project)
    qtbot.addWidget(dlg)
    md = dlg.save_report(tmp_path / "check.md")
    assert [p.name for p in md] == ["check.md", "check-plan-1.svg"]
    text = (tmp_path / "check.md").read_text(encoding="utf-8")
    assert text.startswith("# Quick check of masonry walls")
    assert "(check-plan-1.svg)" in text
    (page,) = dlg.save_report(tmp_path / "check.html")
    assert "data:image/svg+xml;base64," in page.read_text(encoding="utf-8")
    (pdf,) = dlg.save_report(tmp_path / "check.pdf")
    assert pdf.read_bytes().startswith(b"%PDF") and pdf.stat().st_size > 5000


@pytest.mark.gui
def test_f1_help_is_usable_over_the_modal_dialog(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtWidgets import QApplication, QWidget

    from opensees_studio.views.help_window import HelpController

    main = QWidget()
    qtbot.addWidget(main)
    controller = HelpController(main)
    vm = _vm()
    assert vm.project is not None
    dlg = SimplifiedCheckDialog(vm.project, main)
    qtbot.addWidget(dlg)
    monkeypatch.setattr(QApplication, "activeModalWidget", staticmethod(lambda: dlg))
    controller.open_help()
    window = controller.help_window()
    assert window.topic_id() == "masonry.simplified_check"
    # A child of the modal dialog is the one window the dialog does not block.
    assert window.parentWidget() is dlg and window.isWindow()
    dlg.done(0)
    assert window.parentWidget() is main


@pytest.mark.gui
def test_a_bad_floor_area_blocks_ok(qtbot) -> None:  # type: ignore[no-untyped-def]
    vm = _vm()
    assert vm.project is not None
    dlg = SimplifiedCheckDialog(vm.project)
    qtbot.addWidget(dlg)
    dlg.areas_edit.setText("48; abc")
    assert dlg.check() is None and not dlg.ok_button.isEnabled()
    dlg.areas_edit.setText("60")
    assert dlg.check() is not None
    assert dlg.check().storeys[0].floor_area == pytest.approx(60.0)  # type: ignore[union-attr]


@pytest.mark.gui
def test_ok_keeps_the_data_in_one_undo_step(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    window.files.new_blank()
    vm = window._vm
    project = vm.project
    assert project is not None
    vm.apply_command(SetMasonryWallsCommand(vm, _box()))
    monkeypatch.setattr(SimplifiedCheckDialog, "exec", lambda self: 1)
    monkeypatch.setattr(
        SimplifiedCheckDialog, "settings", lambda self: SimplifiedCheckSettings(vm_mpa=0.3)
    )
    action = window.action("masonry.simplified_check")
    assert action.isEnabled()
    action.trigger()
    assert project.masonry_check == SimplifiedCheckSettings(vm_mpa=0.3)
    vm.undo_stack.undo()
    assert project.masonry_check is None


@pytest.mark.gui
def test_the_dialog_proposes_horizontal_reinforcement(qtbot) -> None:  # type: ignore[no-untyped-def]
    vm = _vm()
    assert vm.project is not None
    dlg = SimplifiedCheckDialog(vm.project)
    qtbot.addWidget(dlg)
    dlg.manual_check.setChecked(True)
    dlg.c_field.setValue(1.0)  # strong enough to fail every wall without bars
    assert not dlg.fyh_field.isEnabled()
    result = dlg.check()
    assert result is not None and not result.reinforced
    dlg.reinforce_check.setChecked(True)
    assert dlg.fyh_field.isEnabled()
    result = dlg.check()
    assert result is not None and len(result.reinforced) == 4
    column = dlg.walls_columns.index("Horizontal reinforcement")
    item = dlg.walls.item(0, column)
    assert item is not None and "Ø6.35 mm" in item.text()
    assert dlg.settings().horizontal_reinforcement
    # A bar thicker than the joint allows: said, and no bars proposed.
    dlg.bar_field.setValue(12.0)
    result = dlg.check()
    assert result is not None and result.reinforcement_error is not None
    assert not result.reinforced
