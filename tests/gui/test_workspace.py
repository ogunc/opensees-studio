"""The workspace picker and the contextual tabs of the ribbon."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from opensees_studio.core import Project
from opensees_studio.core.generated import GeneratedModel
from opensees_studio.core.workspaces import WORKSPACES
from opensees_studio.views.main_window import MainWindow
from opensees_studio.views.ribbon.layout import CONTEXTUAL_TABS

pytestmark = pytest.mark.gui


@pytest.fixture
def window(qtbot):  # type: ignore[no-untyped-def]
    win = MainWindow()
    qtbot.addWidget(win)
    win._vm.new_project()
    return win


def _contextual(window: MainWindow) -> list[str]:
    ids = {tab_id for _, tab_id, _, _ in CONTEXTUAL_TABS}
    return [t for t in window._ribbon.visible_tabs() if t in ids]


def test_every_contextual_tab_belongs_to_a_known_workspace() -> None:
    for key, _, _, _ in CONTEXTUAL_TABS:
        assert key in WORKSPACES


def test_a_general_project_shows_no_contextual_tab(window: MainWindow) -> None:
    assert window.workspace.current() == "general"
    assert _contextual(window) == []


def test_picking_a_workspace_shows_its_tab_and_undo_takes_it_back(window: MainWindow) -> None:
    combo = window.workspace.combo
    combo.setCurrentIndex(combo.findData("warehouse"))
    assert window._vm.project.meta.workspace == "warehouse"
    assert _contextual(window) == ["ws_warehouse"]
    assert window._ribbon.currentTab() == "ws_warehouse"

    window._vm.undo_stack.undo()
    assert window._vm.project.meta.workspace == "general"
    assert _contextual(window) == []
    assert combo.currentData() == "general"
    assert window._ribbon.currentTab() == "home"


def test_a_generated_model_switches_the_workspace_in_its_undo_step(window: MainWindow) -> None:
    from opensees_studio.commands.generated import insert_generated

    insert_generated(window._vm, GeneratedModel(workspace="building"), text="Create building")
    assert _contextual(window) == ["ws_building"]
    assert window.workspace.combo.currentData() == "building"
    window._vm.undo_stack.undo()
    assert window._vm.project.meta.workspace == "general"


def test_opening_a_project_shows_its_workspace(window: MainWindow) -> None:
    project = Project()
    project.meta.workspace = "warehouse"
    window._vm.adopt(project)
    assert _contextual(window) == ["ws_warehouse"]
