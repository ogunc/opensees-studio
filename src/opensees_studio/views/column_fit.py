"""Columns as wide as their text, with the text whole at a fractional display scale.

Qt sizes a column "to its contents" in whole logical pixels, but at 125 % a text is
a fraction of a pixel wider than that ("14.466" is 40.4 px in a 40 px text rect),
so the Windows 11 style elided it to "14.4...". A few pixels of slack keep it whole.
"""

from __future__ import annotations

from PySide6.QtWidgets import QHeaderView, QTableView, QTreeView

#: Logical pixels added to a column sized to its text.
SLACK = 6


def fit_to_contents(view: QTableView | QTreeView, *, stretch_last: bool = False) -> None:
    """Size every column of ``view`` to its text plus :data:`SLACK`; a wider view scrolls."""
    header = view.horizontalHeader() if isinstance(view, QTableView) else view.header()
    header.setStretchLastSection(False)
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    for column in range(header.count()):
        view.resizeColumnToContents(column)
        header.resizeSection(column, header.sectionSize(column) + SLACK)
    header.setStretchLastSection(stretch_last)
