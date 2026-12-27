"""Copy from a table puts every digit on the clipboard, not the rounded text.

Tables show a number short (``core.number_format.format_number``: three decimals
or scientific notation, or a fixed format such as a ratio's ``.3f``); Ctrl+C
must not lose what the screen leaves out. A cell keeps the text Copy uses in
:data:`COPY_ROLE`, and :func:`enable_full_copy` gives a view the one Copy of the
application: the selected cells, tab-separated, one line per row, each cell's
:data:`COPY_ROLE` text where it has one and its shown text where it has not.

A cell is built from :func:`rounded` (``rounded("{} × {}", a, b)`` shows
``format_number`` of each value, or the value in the field's own format spec,
and copies each one as ``repr``) and :func:`table_item`, which reads both texts.
A table model answers :data:`COPY_ROLE` itself (the Results panel does).
"""

from __future__ import annotations

import string
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QEvent, QModelIndex, QObject, Qt
from PySide6.QtGui import QGuiApplication, QKeyEvent, QKeySequence, QStandardItem
from PySide6.QtWidgets import (
    QAbstractItemView,
    QListWidgetItem,
    QTableView,
    QTableWidgetItem,
    QTreeView,
    QTreeWidgetItem,
    QWidget,
)

from opensees_studio.core.number_format import Shown, format_number

__all__ = [
    "COPY_ROLE",
    "Shown",
    "copy_selection",
    "enable_full_copy",
    "enable_full_copy_in",
    "full_number",
    "list_item",
    "rounded",
    "selection_text",
    "set_copy_text",
    "table_item",
]

#: The item data role that holds the text Copy puts on the clipboard.
COPY_ROLE = int(Qt.ItemDataRole.UserRole) + 0x0C0F


def full_number(value: Any) -> str:
    """Every digit of a number: the shortest text that reads back to the same double."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return str(value)
    if isinstance(value, int):
        return str(value)
    return repr(float(value))


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


class _ShortFormatter(string.Formatter):
    """A field with no format spec shows ``format_number``; one with a spec keeps it."""

    def format_field(self, value: Any, format_spec: str) -> str:
        if not format_spec and isinstance(value, float):
            return format_number(value)
        return format(value, format_spec)


class _FullFormatter(string.Formatter):
    """Every number field at full precision, whatever its format spec."""

    def format_field(self, value: Any, format_spec: str) -> str:
        if _is_number(value):
            return full_number(value)
        return format(value, format_spec)


_SHORT = _ShortFormatter()
_FULL = _FullFormatter()


def rounded(template: str, *values: Any) -> Shown:
    """``template`` filled with ``values`` as shown and, in :attr:`Shown.full`, at full precision.

    ``rounded("{}", x)`` is one number; ``rounded("{:.3f}", ratio)`` keeps a fixed
    format on screen; ``rounded("{} × {} mm", b, h)`` is a cell of several.
    """
    return Shown(_SHORT.format(template, *values), _FULL.format(template, *values))


def _copy_text_of(text: str) -> str | None:
    full = getattr(text, "full", None)
    return full if isinstance(full, str) and full != str(text) else None


def set_copy_text(
    item: QTableWidgetItem | QListWidgetItem | QTreeWidgetItem | QStandardItem,
    text: str,
    column: int = 0,
) -> None:
    """Give ``item`` (``column`` of a tree item) the Copy text of ``text``, if it differs."""
    full = _copy_text_of(text)
    if full is None:
        return
    if isinstance(item, QTreeWidgetItem):
        item.setData(column, COPY_ROLE, full)
    elif isinstance(item, QStandardItem):
        item.setData(full, COPY_ROLE)
    else:
        item.setData(COPY_ROLE, full)


def table_item(text: str) -> QTableWidgetItem:
    """A table cell showing ``text``; a :class:`Shown` text also gives it its Copy text."""
    item = QTableWidgetItem(str(text))
    set_copy_text(item, text)
    return item


def list_item(text: str) -> QListWidgetItem:
    """A list line showing ``text``; a :class:`Shown` text also gives it its Copy text."""
    item = QListWidgetItem(str(text))
    set_copy_text(item, text)
    return item


def _cell_text(index: QModelIndex) -> str:
    full = index.data(COPY_ROLE)
    if isinstance(full, str):
        return full
    shown = index.data(Qt.ItemDataRole.DisplayRole)
    return "" if shown is None else str(shown)


def selection_text(view: QAbstractItemView) -> str:
    """The selected cells of ``view`` as Copy writes them (the current cell if none is selected)."""
    model = view.model()
    selection = view.selectionModel()
    if model is None:
        return ""
    indexes = selection.selectedIndexes() if selection is not None else []
    if not indexes:
        current = view.currentIndex()
        return _cell_text(current) if current.isValid() else ""
    rows = sorted({i.row() for i in indexes})
    columns = sorted({i.column() for i in indexes})
    chosen = {(i.row(), i.column()): i for i in indexes}
    return "\n".join(
        "\t".join(_cell_text(chosen[(r, c)]) if (r, c) in chosen else "" for c in columns)
        for r in rows
    )


def copy_selection(view: QAbstractItemView) -> str:
    """Put :func:`selection_text` of ``view`` on the clipboard and return it."""
    text = selection_text(view)
    QGuiApplication.clipboard().setText(text)
    return text


class _CopyFilter(QObject):
    """Ctrl+C (the platform's Copy) on the view it watches runs :func:`copy_selection`."""

    def __init__(self, view: QAbstractItemView) -> None:
        super().__init__(view)
        self._view = view

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        kind = event.type()
        if kind not in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress):
            return False
        if not isinstance(event, QKeyEvent) or not event.matches(QKeySequence.StandardKey.Copy):
            return False
        if self._view.state() == QAbstractItemView.State.EditingState:
            return False
        event.accept()
        if kind == QEvent.Type.KeyPress:
            copy_selection(self._view)
        return True


def enable_full_copy(view: QAbstractItemView) -> Callable[[], str]:
    """Give ``view`` the full-precision Copy; returns the function that copies its selection."""
    if not any(isinstance(child, _CopyFilter) for child in view.children()):
        view.installEventFilter(_CopyFilter(view))
    return lambda: copy_selection(view)


def enable_full_copy_in(window: QWidget) -> None:
    """:func:`enable_full_copy` for every table and tree of ``window``.

    ``FittedDialog`` and ``ParametricWizard`` call it when they show, so a dialog's
    tables copy every digit without asking for it one by one.
    """
    for kind in (QTableView, QTreeView):
        for view in window.findChildren(kind):
            enable_full_copy(view)
