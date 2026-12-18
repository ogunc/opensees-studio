"""The Reactions tab shows what the viewport arrows draw."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDockWidget, QMainWindow, QWidget

from opensees_studio.core import Node, Project
from opensees_studio.core.reactions import ReactionRow
from opensees_studio.views.docks.reactions_panel import ReactionsPanel


@pytest.mark.gui
def test_the_table_lists_every_component(qtbot) -> None:  # type: ignore[no-untyped-def]
    panel = ReactionsPanel()
    qtbot.addWidget(panel)

    panel.set_rows([ReactionRow(node_id=7, forces=(1.5, -2.0, 3.0), moments=(0.0, 0.5, -1.0))])

    assert panel.rows == 1
    table = panel._table
    assert [table.item(0, c).text() for c in range(7)] == [
        "7",
        "1.5",
        "-2",
        "3",
        "0",
        "0.5",
        "-1",
    ]


@pytest.mark.gui
def test_values_filled_while_hidden_are_not_cut_when_shown(qtbot) -> None:  # type: ignore[no-untyped-def]
    """The dock is a tab behind Console: it is filled hidden, then raised."""
    window = QMainWindow()
    qtbot.addWidget(window)
    window.setCentralWidget(QWidget())
    console, reactions = QDockWidget("Console", window), QDockWidget("Reactions", window)
    console.setWidget(QWidget())
    panel = ReactionsPanel()
    reactions.setWidget(panel)
    for dock in (console, reactions):
        window.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, dock)
    window.tabifyDockWidget(console, reactions)
    window.resize(900, 600)
    window.show()
    qtbot.waitExposed(window)
    reactions.raise_()
    panel.set_rows([ReactionRow(node_id=7, forces=(1.0, 2.0, 3.0), moments=(0.0, 0.0, 0.0))])
    qtbot.wait(50)
    console.raise_()
    qtbot.wait(50)
    panel.set_rows(
        [
            ReactionRow(1, (14.437, -7.509, 356.628), (-6.759, 13.019, -1.0993e-12)),
            ReactionRow(2, (-14.437, 7.509, 356.628), (-6.759, -13.019, -1.0993e-12)),
        ]
    )
    reactions.raise_()
    qtbot.wait(100)
    table = panel._table
    for column in range(table.columnCount()):
        assert table.columnWidth(column) >= table.sizeHintForColumn(column), column


@pytest.mark.gui
def test_no_reactions_leaves_an_empty_table(qtbot) -> None:  # type: ignore[no-untyped-def]
    panel = ReactionsPanel()
    qtbot.addWidget(panel)

    panel.show_results(None, Project(nodes=[Node(id=1, coords=(0.0, 0.0, 0.0))]))

    assert panel.rows == 0


@pytest.mark.gui
def test_the_canvas_exposes_the_reaction_overlay(qtbot) -> None:  # type: ignore[no-untyped-def]
    """The window calls this on the canvas; it living only on the renderer broke the app."""
    from opensees_studio.views.canvas3d.model_canvas import ModelCanvas

    canvas = ModelCanvas()
    qtbot.addWidget(canvas)

    canvas.set_reactions([], show=False)


@pytest.mark.gui
def test_an_envelope_shows_its_bounds_and_what_gives_each_value(qtbot) -> None:  # type: ignore[no-untyped-def]
    panel = ReactionsPanel()
    qtbot.addWidget(panel)
    names = ("1.2D+1.6L", "", "0.9D+E", "", "", "1.2D+E")
    panel.set_rows(
        [
            ReactionRow(7, (1.0, 0.0, 3.0), (0.0, 0.0, 1.0), bound="Max", governing=names),
            ReactionRow(7, (-1.0, 0.0, 1.0), (0.0, 0.0, -1.0), bound="Min", governing=names),
        ]
    )
    table = panel._table
    assert table.columnCount() == 8
    assert table.horizontalHeaderItem(1).text() in ("Bound", "Límite")
    assert table.item(0, 1).text() in ("Max", "Máx.")
    assert "1.2D+1.6L" in panel.governing_at(0, 2)
    assert "0.9D+E" in panel.governing_at(0, 4)
    assert panel.governing_at(0, 3) == ""
    # A plain case goes back to seven columns.
    panel.set_rows([ReactionRow(node_id=7, forces=(1.0, 0.0, 0.0), moments=(0.0, 0.0, 0.0))])
    assert table.columnCount() == 7


@pytest.mark.gui
def test_the_session_gives_an_envelope_two_rows_per_support(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.services.combination import combine_results
    from opensees_studio.viewmodels.results_session import ResultsSession
    from tests.unit.test_envelope_governing import _project, _results

    project = _project()
    session = ResultsSession()
    session.latest = combine_results(project, 3, _results())
    rows = session.reaction_rows(project)
    assert [(r.node_id, r.bound) for r in rows] == [(1, "Max"), (1, "Min")]
    assert rows[0].governing[0] == "1.2D"
    # A single-valued combination has its own reactions, one row per support.
    session.latest = combine_results(project, 1, _results())
    rows = session.reaction_rows(project)
    assert [(r.node_id, r.bound) for r in rows] == [(1, "")]
