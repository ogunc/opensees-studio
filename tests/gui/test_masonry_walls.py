"""Masonry walls in the interface (phase M2): Draw Wall, Define → Masonry Walls, the canvas."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from opensees_studio.commands import SetMasonryWallsCommand
from opensees_studio.core.masonry import MasonryWall, Opening
from opensees_studio.core.masonry import layout as lay
from opensees_studio.viewmodels import ProjectViewModel
from opensees_studio.views.canvas3d import SelectionState
from opensees_studio.views.dialogs.masonry_elevation import element_tip
from opensees_studio.views.dialogs.masonry_walls import MasonryWallsDialog
from opensees_studio.views.tools.draw_wall import DrawWallTool


class _CanvasStub:
    def __init__(self) -> None:
        self.selection = SelectionState()
        self.snap_reference: tuple[float, float, float] | None = None

    def set_snap_preview_enabled(self, _enabled: bool) -> None:
        pass

    def set_snap_reference(self, point: tuple[float, float, float] | None) -> None:
        self.snap_reference = point

    def set_working_plane(self, plane: str, offset: float) -> None:
        self.working_plane = (plane, offset)


def _vm() -> ProjectViewModel:
    vm = ProjectViewModel()
    vm.new_project()
    assert vm.project is not None and vm.project.ndm == 3
    return vm


def _wall(wall_id: int = 1, **kw: object) -> MasonryWall:
    values: dict[str, object] = {
        "id": wall_id,
        "name": f"Wall {wall_id}",
        "start": (0.0, 0.0),
        "end": (5.0, 0.0),
        "height": 2.7,
        "thickness": 0.15,
    }
    values.update(kw)
    return MasonryWall(**values)  # type: ignore[arg-type]


@pytest.mark.gui
def test_draw_wall_chains_walls_from_click_to_click(qtbot) -> None:  # type: ignore[no-untyped-def]
    vm = _vm()
    tool = DrawWallTool(_CanvasStub(), vm)  # type: ignore[arg-type]
    tool.activate()
    for point in ((0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (4.0, 3.0, 0.0)):
        tool.on_empty_clicked(*point)
    project = vm.project
    assert project is not None
    walls = project.masonry_walls
    assert [(w.start, w.end) for w in walls] == [((0.0, 0.0), (4.0, 0.0)), ((4.0, 0.0), (4.0, 3.0))]
    assert all(w.height == pytest.approx(2.7) and w.thickness == pytest.approx(0.15) for w in walls)
    assert project.nodes == []  # a wall is not an element: no joint
    tool.reset()  # Esc ends the chain
    tool.on_empty_clicked(10.0, 0.0, 0.0)
    assert len(project.masonry_walls) == 2
    vm.undo_stack.undo()
    assert len(project.masonry_walls) == 1


@pytest.mark.gui
def test_draw_wall_ignores_a_click_on_its_start(qtbot) -> None:  # type: ignore[no-untyped-def]
    vm = _vm()
    tool = DrawWallTool(_CanvasStub(), vm)  # type: ignore[arg-type]
    messages: list[str] = []
    tool.statusChanged.connect(messages.append)
    tool.activate()
    tool.on_empty_clicked(1.0, 1.0, 0.0)
    tool.on_empty_clicked(1.0, 1.0, 3.0)  # straight above: no length in plan
    assert vm.project is not None and vm.project.masonry_walls == []
    assert "on the start" in messages[-1]


@pytest.mark.gui
def test_the_command_refuses_repeated_ids(qtbot) -> None:  # type: ignore[no-untyped-def]
    vm = _vm()
    with pytest.raises(ValueError, match="id 1"):
        vm.apply_command(SetMasonryWallsCommand(vm, [_wall(1), _wall(1, start=(0.0, 2.0))]))


@pytest.mark.gui
def test_the_dialog_edits_a_wall_and_shows_its_confinement(qtbot) -> None:  # type: ignore[no-untyped-def]
    vm = _vm()
    project = vm.project
    assert project is not None
    project.masonry_walls.append(_wall())
    dlg = MasonryWallsDialog(project)
    qtbot.addWidget(dlg)
    assert dlg.wall_list.count() == 1
    # 5 m: columns at both ends and one for the spacing.
    assert dlg.confinement.rowCount() >= 3
    dlg.add_window_button.click()
    dlg.extra_edit.setText("4.2")
    walls = dlg.walls()
    assert len(walls[0].openings) == 1
    assert walls[0].extra_castillos == [4.2]
    reasons = {r for c in dlg.layout_plan().castillos for r in c.reasons}
    assert {lay.OPENING, lay.MANUAL} <= reasons
    # The project is untouched until the controller pushes the command.
    assert project.masonry_walls[0].openings == []


@pytest.mark.gui
def test_the_dialog_refuses_an_opening_past_the_wall(qtbot) -> None:  # type: ignore[no-untyped-def]
    vm = _vm()
    project = vm.project
    assert project is not None
    project.masonry_walls.append(_wall())
    dlg = MasonryWallsDialog(project)
    qtbot.addWidget(dlg)
    dlg.add_door_button.click()
    dlg.openings.item(0, 2).setText("4.5")  # 4.5 + 0.9 > 5
    assert not dlg.ok_button.isEnabled()
    assert "past the end" in dlg.message.text()
    dlg.openings.item(0, 2).setText("1.0")
    assert dlg.ok_button.isEnabled()
    assert dlg.walls()[0].openings[0].x == pytest.approx(1.0)


@pytest.mark.gui
def test_add_and_remove_walls_in_the_dialog(qtbot) -> None:  # type: ignore[no-untyped-def]
    vm = _vm()
    project = vm.project
    assert project is not None
    dlg = MasonryWallsDialog(project)
    qtbot.addWidget(dlg)
    dlg.add_button.click()
    dlg.add_button.click()
    walls = dlg.walls()
    assert [w.id for w in walls] == [1, 2]
    assert walls[1].start == walls[0].end
    dlg.remove_button.click()
    assert [w.id for w in dlg.walls()] == [1]


@pytest.mark.gui
def test_the_tool_tip_says_why_and_the_clause(qtbot) -> None:  # type: ignore[no-untyped-def]
    vm = _vm()
    project = vm.project
    assert project is not None
    project.masonry_walls.append(
        _wall(openings=[Opening(kind="door", x=1.0, width=0.9, height=2.1)])
    )
    dlg = MasonryWallsDialog(project)
    qtbot.addWidget(dlg)
    column = next(c for c in dlg.layout_plan().castillos if lay.OPENING in c.reasons)
    tip = element_tip(column)
    assert "door or window" in tip
    assert "8.6" in tip


@pytest.mark.gui
def test_the_canvas_draws_panels_columns_and_beams(qtbot) -> None:  # type: ignore[no-untyped-def]
    pytest.importorskip("pyvista")
    from opensees_studio.views.canvas3d.masonry_layer import masonry_meshes

    vm = _vm()
    project = vm.project
    assert project is not None
    assert masonry_meshes(project) == {}
    project.masonry_walls.append(_wall())
    meshes = masonry_meshes(project)
    assert set(meshes) == {"walls", "castillos", "dalas"}
    assert meshes["castillos"].n_lines == 3


@pytest.mark.gui
def test_draw_wall_draws_on_the_chosen_level(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core.storeys import Storey

    vm = _vm()
    project = vm.project
    assert project is not None
    project.storeys.extend([Storey(id=1, name="Piso 2", elevation=3.0)])
    canvas = _CanvasStub()
    tool = DrawWallTool(canvas, vm)  # type: ignore[arg-type]
    tool.activate()
    assert canvas.working_plane == ("XY", 0.0)
    tool.set_level(3.0)
    assert canvas.working_plane == ("XY", 3.0)
    tool.on_empty_clicked(0.0, 0.0, 0.0)  # a joint at another height: the level wins
    tool.on_empty_clicked(4.0, 0.0, 7.0)
    (wall,) = project.masonry_walls
    assert wall.base == pytest.approx(3.0)
    assert wall.height == pytest.approx(2.7)  # no storey above: the default


@pytest.mark.gui
def test_the_level_box_lists_level_0_and_the_storeys(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core.masonry.geometry import drawing_levels
    from opensees_studio.core.storeys import Storey

    vm = _vm()
    project = vm.project
    assert project is not None
    project.storeys.extend(
        [Storey(id=1, name="Base", elevation=0.0), Storey(id=2, name="Piso 2", elevation=3.0)]
    )
    assert drawing_levels(project) == [("Base", 0.0), ("Piso 2", 3.0)]
    project.storeys.clear()
    assert drawing_levels(project) == [(None, 0.0)]


@pytest.mark.gui
def test_the_dialog_slopes_the_top_of_a_wall(qtbot) -> None:  # type: ignore[no-untyped-def]
    vm = _vm()
    project = vm.project
    assert project is not None
    project.masonry_walls.append(_wall())
    dlg = MasonryWallsDialog(project)
    qtbot.addWidget(dlg)
    dlg.sloped_check.setChecked(True)
    dlg.height_end_field.setValue(4.0)
    (wall,) = dlg.walls()
    assert wall.sloped and wall.height_end == pytest.approx(4.0)
    tops = [d for d in dlg.layout_plan().dalas if d.z_end is not None]
    assert len(tops) == 1 and tops[0].z_end == pytest.approx(4.0)
    dlg.sloped_check.setChecked(False)
    assert dlg.walls()[0].height_end is None


@pytest.mark.gui
def test_select_move_replicate_and_delete_walls(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.masonry_offset import WallOffsetDialog
    from opensees_studio.views.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    window.files.new_blank()
    vm = window._vm
    project = vm.project
    assert project is not None
    vm.apply_command(
        SetMasonryWallsCommand(vm, [_wall(1), _wall(2, start=(0.0, 4.0), end=(5.0, 4.0))])
    )
    masonry = window.masonry
    masonry.toggle(2)
    assert masonry.selected == {2}
    monkeypatch.setattr(WallOffsetDialog, "exec", lambda self: 1)
    monkeypatch.setattr(WallOffsetDialog, "offset", lambda self: (1.0, 0.0, 0.0))
    monkeypatch.setattr(WallOffsetDialog, "n_copies", lambda self: 2)
    masonry.move_walls()
    assert project.masonry_walls[1].start == (1.0, 4.0)
    masonry.replicate_walls()
    assert [w.id for w in project.masonry_walls] == [1, 2, 3, 4]
    assert project.masonry_walls[3].start == (3.0, 4.0)
    assert project.masonry_walls[3].name == "Wall 4"
    masonry.select_all()
    masonry.toggle(1)
    masonry.delete_walls()
    assert [w.id for w in project.masonry_walls] == [1]
    assert masonry.selected == set()
    vm.undo_stack.undo()
    assert len(project.masonry_walls) == 4
    for action_id in ("masonry.move_walls", "masonry.delete_walls", "masonry.masonry_walls"):
        assert window.action(action_id).isEnabled()


@pytest.mark.gui
def test_a_click_picks_the_wall_under_it(qtbot) -> None:  # type: ignore[no-untyped-def]
    import numpy as np

    from opensees_studio.views.tools.select_walls import wall_at

    class _Screen:
        """Plan view: X to the right, Y up, 10 px per metre, Z ignored."""

        def to_logical_pixels(self, points):  # type: ignore[no-untyped-def]
            pts = np.asarray(points, dtype=float)
            return np.column_stack([100 + 10 * pts[:, 0], 300 - 10 * pts[:, 1]])

    vm = _vm()
    project = vm.project
    assert project is not None
    project.masonry_walls.extend([_wall(1), _wall(2, start=(0.0, 4.0), end=(5.0, 4.0))])
    screen = _Screen()
    assert wall_at(screen, project, 125.0, 300.0) == 1  # type: ignore[arg-type]
    assert wall_at(screen, project, 125.0, 262.0) == 2  # type: ignore[arg-type]  # 2 px off
    assert wall_at(screen, project, 125.0, 280.0) is None  # type: ignore[arg-type]


@pytest.mark.gui
def test_edit_delete_also_deletes_the_selected_walls(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    window.files.new_blank()
    vm = window._vm
    project = vm.project
    assert project is not None
    vm.apply_command(
        SetMasonryWallsCommand(vm, [_wall(1), _wall(2, start=(0.0, 4.0), end=(5.0, 4.0))])
    )
    delete = window.action("edit.delete")
    assert not delete.isEnabled()
    window.masonry.toggle(2)
    assert delete.isEnabled()
    delete.trigger()
    assert [w.id for w in project.masonry_walls] == [1]
    assert window.masonry.selected == set() and not delete.isEnabled()
    vm.undo_stack.undo()
    assert len(project.masonry_walls) == 2
