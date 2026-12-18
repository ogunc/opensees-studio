"""Table of the node reactions of the case currently displayed.

The bottom dock swaps with Console and Results, so the numbers are two clicks
away without covering the model. The rows come from ``core.reactions`` — the
same function the viewport arrows use, so the table and the picture cannot
disagree about which force belongs to which joint.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.project import Project
from opensees_studio.core.reactions import ReactionRow, reaction_rows
from opensees_studio.views.column_fit import fit_to_contents
from opensees_studio.views.i18n import tr
from opensees_studio.views.table_copy import enable_full_copy, rounded, table_item

HEADERS = ("Node", "Fx", "Fy", "Fz", "Mx", "My", "Mz")
ENVELOPE_HEADERS = ("Node", "Bound", "Fx", "Fy", "Fz", "Mx", "My", "Mz")


def _cell(value: float) -> QTableWidgetItem:
    """A read-only number, right aligned, short enough to read; Copy takes every digit."""
    item = table_item(rounded("{}", value))
    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item


class ReactionsPanel(QWidget):
    """Every restrained node of the shown case, with its six components."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        self._title = QLabel("<i>(no results yet)</i>")
        self._title.setWordWrap(True)
        layout.addWidget(self._title)
        self._table = QTableWidget(0, len(HEADERS), self)
        self._table.setHorizontalHeaderLabels([str(header) for header in HEADERS])
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        enable_full_copy(self._table)
        layout.addWidget(self._table, 1)

    # ── data ────────────────────────────────────────────────────────
    def show_results(self, results: Any | None, project: Project | None) -> None:
        """Fill the table from the results the viewport is showing."""
        self.set_rows(
            reaction_rows(project, getattr(results, "node_reaction", None))
            if results is not None and project is not None
            else []
        )

    def set_rows(self, rows: list[ReactionRow], *, why_none: str = "") -> None:
        """Fill the table; ``why_none`` is the line an empty one shows."""
        self._table.setRowCount(0)
        envelope = any(row.bound for row in rows)
        headers = ENVELOPE_HEADERS if envelope else HEADERS
        self._table.setColumnCount(len(headers))
        self._table.setHorizontalHeaderLabels([tr(header) for header in headers])
        if not rows:
            self._title.setText(f"<i>({why_none or tr('no reactions in this case')})</i>")
            return
        if envelope:
            self._title.setText(
                tr(
                    "{n} restrained node(s) · global units · envelope maximum and minimum; "
                    "hover a value to see the combination that gives it"
                ).format(n=len({row.node_id for row in rows}))
            )
        else:
            self._title.setText(
                f"{len(rows)} restrained node(s) · global units · final step of the case"
            )
        self._table.setRowCount(len(rows))
        first = 2 if envelope else 1
        for index, row in enumerate(rows):
            self._table.setItem(index, 0, _cell(int(row.node_id)))
            if envelope:
                bound = QTableWidgetItem(tr(row.bound))
                bound.setFlags(bound.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self._table.setItem(index, 1, bound)
            for column, value in enumerate((*row.forces, *row.moments)):
                item = _cell(float(value))
                name = row.governing[column] if column < len(row.governing) else ""
                if name:
                    item.setToolTip(tr("Given by {name}").format(name=name))
                self._table.setItem(index, first + column, item)
        self._fit_columns()

    def _fit_columns(self) -> None:
        """Every value whole: after a Run All the columns cut "14.466" to "14.4..."."""
        fit_to_contents(self._table)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        # Filled while its tab was behind Console: fit again now it has its real size.
        self._fit_columns()

    def governing_at(self, row: int, column: int) -> str:
        """The tool tip of a value cell (used by the tests)."""
        item = self._table.item(row, column)
        return item.toolTip() if item is not None else ""

    @property
    def rows(self) -> int:
        """How many reactions the table is showing (used by the tests)."""
        return self._table.rowCount()
