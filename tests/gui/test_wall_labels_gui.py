"""Assign → Area → Pier and Spandrel Labels: the dialog, the command, the colours and the results tab."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtWidgets import QDialog

from opensees_studio.core import (
    ElasticMembranePlateSection,
    Node,
    Project,
    ShellMITC4Element,
)
from opensees_studio.core.color_by import element_categories
from opensees_studio.services.results import StaticResults
from opensees_studio.views.dialogs.wall_labels import WallLabelsDialog

pytestmark = pytest.mark.gui


def _project() -> Project:
    corners = [(0, 0), (2, 0), (4, 0), (0, 3), (2, 3), (4, 3)]
    return Project(
        ndm=3,
        ndf=6,
        nodes=[Node(id=i, coords=(x, 0.0, z)) for i, (x, z) in enumerate(corners, 1)],
        sections=[ElasticMembranePlateSection(id=1, E=25e9, nu=0.2, h=0.2)],
        elements=[
            ShellMITC4Element(id=1, nodes=(1, 2, 5, 4), section_id=1),
            ShellMITC4Element(id=2, nodes=(2, 3, 6, 5), section_id=1, spandrel="S1"),
        ],
    )


def test_the_dialog_sets_only_what_is_ticked(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = _project()
    dialog = WallLabelsDialog(project.elements, {"pier": ["P1"], "spandrel": ["S1"]})
    qtbot.addWidget(dialog)
    pier, pier_box = dialog._rows["pier"]
    spandrel, spandrel_box = dialog._rows["spandrel"]
    assert pier.isChecked() and not spandrel.isChecked()
    pier_box.setCurrentText(" P7 ")
    assert dialog.fields() == {"pier": "P7"}
    spandrel.setChecked(True)
    spandrel_box.setCurrentText("")
    assert dialog.fields() == {"pier": "P7", "spandrel": None}


def test_a_shared_label_is_shown(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = WallLabelsDialog(_project().elements[1:], {"pier": [], "spandrel": ["S1"]})
    qtbot.addWidget(dialog)
    assert dialog.fields() == {"spandrel": "S1"}


def test_the_command_labels_the_shells_and_undoes(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    window._vm.adopt(_project())
    window._canvas.selection.set_selection(set(), {1, 2})
    monkeypatch.setattr(WallLabelsDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(WallLabelsDialog, "fields", lambda self: {"pier": "P1"})
    window.areas.wall_labels()
    project = window._vm.project
    assert [e.pier for e in project.elements] == ["P1", "P1"]
    assert element_categories(project, "wall", "#cccccc").labels == ["P1", "P1 / S1"]
    window._act_color_wall.trigger()
    assert window._canvas.view_settings.color_by == "wall"
    window._vm.undo_stack.undo()
    assert [e.pier for e in project.elements] == [None, None]


def test_the_results_panel_has_a_tab_for_the_walls(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.docks.results_panel import ResultsPanel

    panel = ResultsPanel()
    qtbot.addWidget(panel)
    project = _project()
    results = StaticResults(
        1, "EQ", 1, element_forces={2: [[1.0, 0, -2.0, 0, 0, 0] * 4], 1: [[0.0] * 24]}
    )
    panel.show_results(results, project)
    tabs = [panel._tabs.tabText(i) for i in range(panel._tabs.count())]
    assert "Piers and spandrels" in tabs
