"""The project dock: tree, entity table and contextual help."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from opensees_studio.commands import AddElementsCommand, AddNodesCommand
from opensees_studio.core import ElasticBeamColumn, ElasticSection, Node
from opensees_studio.views.main_window import MainWindow


@pytest.fixture
def window(qtbot):  # type: ignore[no-untyped-def]
    win = MainWindow()
    qtbot.addWidget(win)
    win._vm.new_project(ndm=3, ndf=6)
    win._vm.apply_command(
        AddNodesCommand(
            win._vm,
            [Node(id=1, coords=(0.0, 0.0, 0.0)), Node(id=2, coords=(6.0, 0.0, 0.0))],
        )
    )
    win._vm.apply_command(
        AddSectionsCommand_stub(win),
    )
    win._vm.apply_command(
        AddElementsCommand(
            win._vm,
            [ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1)],
        )
    )
    return win


def AddSectionsCommand_stub(win: MainWindow):  # type: ignore[no-untyped-def]
    from opensees_studio.commands import AddSectionsCommand

    return AddSectionsCommand(
        win._vm,
        [ElasticSection(id=1, name="W12X40", E=200e9, A=0.0094, Iz=1.21e-4)],
    )


def test_the_dock_has_tree_edit_and_help(window: MainWindow) -> None:  # type: ignore[no-untyped-def]
    tabs = window._project_dock._tabs

    assert [tabs.tabText(i) for i in range(tabs.count())] == ["Tree", "Edit", "Help"]


def test_the_tree_lists_the_categories_with_counts(window: MainWindow) -> None:  # type: ignore[no-untyped-def]
    tree = window._project_dock._tree

    labels = {tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())}

    assert "Nodes" in labels
    assert "Elements" in labels
    nodes = next(
        tree.topLevelItem(i)
        for i in range(tree.topLevelItemCount())
        if tree.topLevelItem(i).text(0) == "Nodes"
    )
    assert nodes.childCount() == 2


def test_the_edit_table_shows_the_selected_category(window: MainWindow) -> None:  # type: ignore[no-untyped-def]
    dock = window._project_dock
    dock._select_category("nodes")

    assert dock._rows.rowCount() == 2
    assert dock._rows.item(0, 0).text() == "1"


def test_a_long_id_is_not_cut_in_the_tree(qtbot) -> None:  # type: ignore[no-untyped-def]
    """The retained joints 9001 to 9003 read "#90..." in a dock 270 px wide at 125 %."""
    from opensees_studio.core import Project
    from opensees_studio.views.project_dock import ProjectDock

    dock = ProjectDock()
    qtbot.addWidget(dock)
    dock.resize(270, 400)
    dock.show()
    qtbot.waitExposed(dock)
    nodes = [Node(id=1, coords=(0.0, 0.0, 0.0)), Node(id=9001, coords=(123.25, 456.75, 789.125))]
    dock.set_project(Project(ndm=3, ndf=6, nodes=nodes))
    tree = dock._tree
    assert tree.columnWidth(0) >= tree.sizeHintForColumn(0)
    # Nor are its coordinates: the second column is not squeezed into the dock.
    assert tree.columnWidth(1) >= tree.sizeHintForColumn(1)


def test_the_help_tab_shows_a_page(window: MainWindow) -> None:  # type: ignore[no-untyped-def]
    dock = window._project_dock
    dock.show_topic("analyze.cases")

    assert "Analysis" in dock._help.toHtml() or "analysis" in dock._help.toHtml().lower()
