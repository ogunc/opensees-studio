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
