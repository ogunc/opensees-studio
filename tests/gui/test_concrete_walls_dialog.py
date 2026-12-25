"""Design → Concrete Walls: walls from the selection, editing, settings, check."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from opensees_studio.core.design.wall_model import BarLine
from opensees_studio.services import load_project
from opensees_studio.views.dialogs.concrete_walls import (
    ConcreteWallsDialog,
    format_lines,
    parse_lines,
)

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "seaoc_v3_e1_wall.osmodel"

pytestmark = pytest.mark.gui


def test_bar_lines_read_back_what_they_show() -> None:
    lines = [BarLine(distance=3.0, bars=3), BarLine(distance=12.5, bars=2)]
    assert parse_lines(format_lines(lines)) == lines
    assert parse_lines(" 3 × 3 ;; 12.5x2 ") == lines
    with pytest.raises(ValueError):
        parse_lines("3 bars")


def test_the_example_wall_round_trips_unchanged(qtbot) -> None:
    project = load_project(EXAMPLE)
    dialog = ConcreteWallsDialog(project, {})
    qtbot.addWidget(dialog)
    assert dialog.wall_list.count() == 1
    assert dialog.settings() == project.design
    report = dialog.report()
    assert report is not None and len(report.walls) == 1
    assert dialog.table.rowCount() == 1


def test_an_invalid_edit_is_not_kept(qtbot) -> None:
    project = load_project(EXAMPLE)
    dialog = ConcreteWallsDialog(project, {})
    qtbot.addWidget(dialog)
    dialog.cover.setValue(15.0)  # more than half the 20 in thickness
    walls = dialog.walls()
    assert walls[0].section.cover == 3.0
    assert dialog.error.text()
    dialog.cover.setValue(2.5)
    dialog.boundary_lines.setText("3x4")
    walls = dialog.walls()
    assert walls[0].section.cover == 2.5
    assert walls[0].section.boundary_lines == [BarLine(distance=3.0, bars=4)]
    assert dialog.error.text() == ""


def test_a_wall_is_added_from_the_selected_frames_and_removed(qtbot) -> None:
    project = load_project(EXAMPLE)
    project.design = None
    frames = [e.id for e in project.elements][:3]
    dialog = ConcreteWallsDialog(project, {}, frames)
    qtbot.addWidget(dialog)
    assert dialog.settings().concrete is None
    assert not dialog.editor.isEnabled()
    dialog.add_button.click()
    walls = dialog.walls()
    assert [w.element_ids for w in walls] == [frames]
    assert walls[0].name == "W1"
    assert walls[0].section.length == pytest.approx(3.0 / 0.0254)  # 3 m in inches
    assert walls[0].fc == pytest.approx(28.0 / 6.894757, rel=1e-6)  # 28 MPa in ksi
    dialog.remove_button.click()
    assert dialog.walls() == []


COUPLED = Path(__file__).resolve().parents[2] / "examples" / "seaoc_v3_e2_coupled_wall.osmodel"


def test_the_coupling_beams_round_trip_and_can_be_edited(qtbot) -> None:
    project = load_project(COUPLED)
    dialog = ConcreteWallsDialog(project, {})
    qtbot.addWidget(dialog)
    tab = dialog.coupling
    assert tab.beam_list.count() == 9
    assert dialog.settings() == project.design
    report = dialog.report()
    assert report is not None and len(report.coupling) == 9
    assert dialog.coupling_table.rowCount() == 9
    tab.diagonal_bars.setValue(6)
    tab.alpha.setValue(0.0)
    tab.offset.setValue(8.0)
    beams = tab.beams()
    assert beams[0].diagonal_bars == 6
    assert beams[0].alpha is None and beams[0].diagonal_offset == 8.0


def test_a_coupling_beam_is_added_from_the_selection(qtbot) -> None:
    project = load_project(COUPLED)
    project.design = None
    dialog = ConcreteWallsDialog(project, {}, [5])
    qtbot.addWidget(dialog)
    dialog.coupling.add_button.click()
    beams = dialog.coupling.beams()
    assert [b.element_ids for b in beams] == [[5]]
    assert dialog.settings().concrete.coupling_beams == beams
    dialog.coupling.remove_button.click()
    assert dialog.settings().concrete is None


SHELLS = Path(__file__).resolve().parents[2] / "examples" / "coupled_shell_wall.osmodel"


def test_walls_and_beams_come_from_the_labels_of_the_shells(qtbot) -> None:
    project = load_project(SHELLS)
    saved = project.design
    dialog = ConcreteWallsDialog(project, {})
    qtbot.addWidget(dialog)
    assert dialog.settings() == saved
    assert not dialog.add_labels_button.isEnabled()
    assert not dialog.lw.isEnabled() and not dialog.coupling.h.isEnabled()

    project.design = None
    dialog = ConcreteWallsDialog(project, {})
    qtbot.addWidget(dialog)
    assert dialog.add_labels_button.isEnabled()
    dialog.add_labels_button.click()
    dialog.coupling.add_labels_button.click()
    assert not dialog.add_labels_button.isEnabled()
    dialog.category.setCurrentIndex(dialog.category.findData("ordinary"))
    walls = dialog.walls()
    assert [(w.name, w.pier_label, w.element_ids, w.category) for w in walls] == [
        ("P1", "P1", [], "special"),
        ("P2", "P2", [], "ordinary"),
    ]
    assert walls[1].section.length == pytest.approx(3.5)
    assert walls[1].section.thickness == pytest.approx(0.25)
    beams = dialog.coupling.beams()
    assert [(b.spandrel_label, b.height, b.clear_length) for b in beams] == [
        ("S1", pytest.approx(1.0), pytest.approx(1.5))
    ]


def test_the_end_bars_of_the_flanges_are_asked_only_where_there_are_flanges(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.services.verification.design_walls import (
        special_wall_project,
        t_wall_project,
    )

    dialog = ConcreteWallsDialog(t_wall_project(), {})
    qtbot.addWidget(dialog)
    assert dialog.flange_ends.isEnabled() and not dialog.flange_ends.isChecked()
    dialog.flange_ends.setChecked(True)
    assert dialog.settings().concrete.walls[0].section.flange_end_bars

    flat = ConcreteWallsDialog(special_wall_project(), {})
    qtbot.addWidget(flat)
    assert not flat.flange_ends.isEnabled()


def test_the_edition_is_kept_in_the_settings_and_changes_the_check(qtbot) -> None:
    project = load_project(EXAMPLE)
    dialog = ConcreteWallsDialog(project, {})
    qtbot.addWidget(dialog)
    assert dialog.edition.currentText() == "ACI 318-19"
    dialog.edition.setCurrentText("ACI 318-25")
    dialog.check()
    assert dialog.settings().concrete.code == "ACI 318-25"
    assert dialog.report().code == "ACI 318-25"
