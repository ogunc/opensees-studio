"""Masonry → Reinforced Walls (TMS 402, #448)."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from opensees_studio.commands import SetMasonryWallsCommand
from opensees_studio.core.masonry import MasonryWall
from opensees_studio.core.masonry.simplified import SimplifiedCheckSettings
from opensees_studio.core.masonry.tms402_model import Tms402Settings
from opensees_studio.viewmodels import ProjectViewModel
from opensees_studio.views.dialogs.masonry_tms402 import ReinforcedWallsDialog


def _box(kind: str = "reinforced") -> list[MasonryWall]:
    corners = [(0.0, 0.0), (8.0, 0.0), (8.0, 6.0), (0.0, 6.0)]
    return [
        MasonryWall(
            id=i + 1,
            start=corners[i],
            end=corners[(i + 1) % 4],
            height=2.5,
            thickness=0.19,
            kind=kind,  # type: ignore[arg-type]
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
def test_the_dialog_checks_every_reinforced_wall(qtbot, tmp_path) -> None:  # type: ignore[no-untyped-def]
    vm = _vm()
    assert vm.project is not None
    dlg = ReinforcedWallsDialog(vm.project)
    qtbot.addWidget(dlg)
    result = dlg.check()
    assert result is not None and len(result.walls) == 4
    assert dlg.bars.rowCount() == 4 and dlg.results.rowCount() == 4
    before = result.walls[0].phi_mn
    # Closer vertical bars on wall 1 only: it is stronger, and the setting keeps it.
    dlg.bars.item(0, 2).setText("400")
    after = dlg.check()
    assert after is not None and after.walls[0].phi_mn > before
    tms = dlg.tms402()
    assert [w.wall_id for w in tms.walls] == [1]
    assert tms.walls[0].vertical_spacing_mm == 400.0
    dlg.wall_class.setCurrentIndex(dlg.wall_class.findData("ordinary"))
    assert dlg.tms402().wall_class == "ordinary"
    md = dlg.save_report(tmp_path / "walls.md")
    assert md.read_text(encoding="utf-8").startswith("# Reinforced masonry shear walls")
    pdf = dlg.save_report(tmp_path / "walls.pdf")
    assert pdf.read_bytes().startswith(b"%PDF")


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
    chosen = SimplifiedCheckSettings(tms402=Tms402Settings(fm_mpa=20.0))
    monkeypatch.setattr(ReinforcedWallsDialog, "exec", lambda self: 1)
    monkeypatch.setattr(ReinforcedWallsDialog, "settings", lambda self: chosen)
    action = window.action("masonry.reinforced_walls")
    assert action.isEnabled()
    action.trigger()
    assert project.masonry_check == chosen
    vm.undo_stack.undo()
    assert project.masonry_check is None
