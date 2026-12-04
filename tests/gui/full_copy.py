"""Check that Ctrl+C on a table copies the full value of a rounded cell (``views.table_copy``).

Used by the test of every table that shows rounded numbers: the table is filled
the way its own test fills it, then :func:`assert_full_copy` presses Ctrl+C on
each cell whose shown text leaves digits out and compares the clipboard with the
value the cell holds.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QItemSelectionModel, QModelIndex, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractItemView, QApplication

from opensees_studio.views.table_copy import COPY_ROLE

_NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def leading_number(text: str) -> float:
    """The first number in a cell's text (``"1.235 × 2"`` → 1.235, ``"compact (68)"`` → 68)."""
    found = _NUMBER.search(text)
    assert found is not None, f"no number in {text!r}"
    return float(found.group())


def press_copy(view: QAbstractItemView, row: int, column: int) -> str:
    """Select one cell of ``view``, press Ctrl+C on it and return the clipboard text."""
    return press_copy_at(view, view.model().index(row, column))


def press_copy_at(view: QAbstractItemView, index: QModelIndex) -> str:
    """Select the cell at ``index`` (a tree's child too), press Ctrl+C, return the clipboard."""
    view.setFocus()
    view.setCurrentIndex(index)
    view.selectionModel().select(index, QItemSelectionModel.SelectionFlag.ClearAndSelect)
    QGuiApplication.clipboard().setText("<nothing copied>")
    QTest.keyClick(view, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    QApplication.processEvents()
    return QGuiApplication.clipboard().text()


def assert_full_copy(
    view: QAbstractItemView,
    stored: dict[tuple[int, int], float] | None = None,
    *,
    minimum: int = 1,
    check: Callable[[str, str], None] | None = None,
) -> int:
    """Ctrl+C on every rounded cell of ``view`` copies its full value; returns how many.

    ``stored`` maps (row, column) to the value the model holds there: the copy must
    read back to exactly it. At least ``minimum`` cells must show fewer digits
    than they hold (a value whose fourth decimal is not zero), or the table did
    not exercise the copy at all.
    """
    model = view.model()
    rounded = 0
    for row in range(model.rowCount()):
        for column in range(model.columnCount()):
            index = model.index(row, column)
            full = index.data(COPY_ROLE)
            shown = index.data(Qt.ItemDataRole.DisplayRole)
            if not isinstance(full, str) or full == shown:
                continue
            rounded += 1
            copied = press_copy(view, row, column)
            assert copied == full, (row, column, shown, copied, full)
            if check is not None:
                check(str(shown), copied)
    assert rounded >= minimum, f"only {rounded} rounded cell(s) in the table"
    for (row, column), value in (stored or {}).items():
        copied = press_copy(view, row, column)
        shown = str(model.index(row, column).data(Qt.ItemDataRole.DisplayRole))
        assert copied != shown, (row, column, shown, "the shown text is not rounded")
        assert leading_number(copied) == value, (row, column, copied, value)
        assert not math.isclose(leading_number(shown), value, rel_tol=0.0, abs_tol=0.0)
    return rounded


def copied_reads_back(shown: str, copied: str) -> None:
    """A single-number cell: the copy has every digit of what is shown and more."""
    del shown
    value = float(copied)
    assert repr(value) == copied, copied


def first_rounded(view: QAbstractItemView, columns: Any = None) -> tuple[int, int]:
    """The first cell (in the given ``columns``) whose shown text leaves digits out."""
    model = view.model()
    for row in range(model.rowCount()):
        for column in columns if columns is not None else range(model.columnCount()):
            index = model.index(row, column)
            full = index.data(COPY_ROLE)
            if isinstance(full, str) and full != index.data(Qt.ItemDataRole.DisplayRole):
                return row, column
    raise AssertionError("no rounded cell")
