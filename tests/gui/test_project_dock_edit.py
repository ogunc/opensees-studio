"""The Project panel's Edit button opens the editor of the category on screen."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QDialog, QPushButton

from opensees_studio.views.main_window import MainWindow
from opensees_studio.views.project_dock import CATEGORIES, ProjectDock

pytestmark = pytest.mark.gui

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "building_office.osmodel"

#: Category → the command its Edit opens (None: it selects the row's object instead).
EDITORS = {
    "nodes": None,
    "elements": None,
    "materials": "_act_material_library",
    "sections": "_act_section_library",
    "patterns": "_act_table_editing",
    "analyses": "_act_case_manager",
    "combinations": "_act_load_combinations",
    "connections": "_act_joint_connections",
}


@pytest.fixture
def window(qtbot, monkeypatch):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(QDialog, "exec", lambda self: int(QDialog.DialogCode.Rejected))
    main = MainWindow()
    qtbot.addWidget(main)
    main._vm.open(EXAMPLE)
    return main


def _edit_button(dock: ProjectDock) -> QPushButton:
    return next(b for b in dock.findChildren(QPushButton) if b.text() == "Edit")


def test_every_category_has_an_editor() -> None:
    assert set(EDITORS) == {category for category, _label, _attr in CATEGORIES}


@pytest.mark.parametrize("category", list(EDITORS))
def test_the_edit_button_opens_the_editor_of_its_category(window, category) -> None:  # type: ignore[no-untyped-def]
    dock: ProjectDock = window._project_dock
    dock._select_category(category)
    entities = dock._entities(category)
    if entities:
        dock._select_row(entities[0].id)
    triggered: list[str] = []
    for attr in {a for a in EDITORS.values() if a}:
        getattr(window, attr).triggered.connect(lambda _=False, a=attr: triggered.append(a))
    requests: list[tuple[str, int]] = []
    dock.editRequested.connect(lambda c, i: requests.append((c, i)))

    _edit_button(dock).click()

    selected = entities[0].id if entities else 0
    assert requests == [(category, selected)]
    expected = EDITORS[category]
    assert triggered == ([expected] if expected else [])
    selection = window._main_canvas.selection
    if category == "nodes":
        assert selection.nodes == {selected}
    if category == "elements":
        assert selection.elements == {selected}


def test_edit_with_no_row_selected_selects_nothing(window) -> None:  # type: ignore[no-untyped-def]
    dock: ProjectDock = window._project_dock
    dock._select_category("nodes")
    dock._rows.clearSelection()
    _edit_button(dock).click()
    assert not window._main_canvas.selection.nodes
