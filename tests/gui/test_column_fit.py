"""A column sized to its text keeps a margin over Qt's own size hint."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem

from opensees_studio.views.column_fit import SLACK, fit_to_contents

pytestmark = pytest.mark.gui

VALUES = ("-14.466", "2.132e-14", "Column 300 x 300", "356.628", "-1.099e-12")


def test_every_table_column_is_its_text_and_a_margin(qtbot) -> None:  # type: ignore[no-untyped-def]
    """In the running window at 125 % a column of exactly Qt's size hint read "14.4..."."""
    table = QTableWidget(1, len(VALUES))
    qtbot.addWidget(table)
    for column, text in enumerate(VALUES):
        table.setItem(0, column, QTableWidgetItem(text))
    table.show()
    qtbot.waitExposed(table)
    fit_to_contents(table, stretch_last=False)
    header = table.horizontalHeader()
    for column in range(len(VALUES)):
        need = max(table.sizeHintForColumn(column), header.sectionSizeHint(column))
        assert table.columnWidth(column) >= need + SLACK, VALUES[column]
    # Later rows are not refitted by themselves: the caller fits again after each fill.
    assert header.sectionResizeMode(0).name == "Interactive"


def test_a_tree_gets_the_same_margin(qtbot) -> None:  # type: ignore[no-untyped-def]
    tree = QTreeWidget()
    qtbot.addWidget(tree)
    tree.setColumnCount(2)
    tree.addTopLevelItem(QTreeWidgetItem(["#9001", "6.5, 4.8, 2.7"]))
    tree.show()
    qtbot.waitExposed(tree)
    fit_to_contents(tree)
    for column in range(2):
        assert tree.columnWidth(column) >= tree.sizeHintForColumn(column) + SLACK
    assert not tree.header().stretchLastSection()
