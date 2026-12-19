"""Find every numeric input of the views and see whether a value keeps all its digits.

:func:`scan` builds every widget :mod:`tests.gui.interface_probe` can construct twice:

* from a project whose every float has 15 significant digits
  (:func:`precise_project`), then reads, without editing anything, what the widget
  would hand back: each :class:`FloatField`, each editable line edit and table
  cell, the Copy text of every table, tree and list cell, and what its getters
  return. A number that is close to a project value but not equal to it is that
  value rounded through a displayed text (the "reopen and accept" case);
* with a 15-digit value typed into every numeric input (:func:`type_markers`),
  then the same reading: a number close to a typed value but not equal to it is
  the typed value rounded on its way into the model.

The inventory (:func:`inventory`) lists every input per window class: float
fields, integer spin boxes (counts, deliberately whole numbers), editable line
edits, editable table cells and list text fields.
"""

from __future__ import annotations

import bisect
import inspect
import math
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractSpinBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QSpinBox,
    QTableWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

#: Every float of the sample project is multiplied by this: 15 significant digits,
#: and far enough (5 %) from the original that a default equal to an original
#: value is never mistaken for a rounded project value.
PERTURBATION = 1.0523456789012345

#: A number within this relative distance of a reference value, and not equal to it,
#: is that value rounded (three decimals of 0.1 is 0.5 %; six significant digits 5e-6).
NEAR = 1e-2

#: The first marker typed into a field; the next ones step by 3 % so they never meet.
MARKER = 1.23456789012345

#: Keys of a model or mapping that hold a label, not a value: a default name like
#: "sine 3.68395 Hz" is text the user may change, not a number read back.
LABELS = frozenset({"name", "title", "label", "description", "text", "notes", "comment"})

_NUMBER = re.compile(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?")


def _floats_in(value: Any, depth: int = 0) -> Iterator[float]:
    """Every float inside ``value``: models, mappings, sequences and texts with numbers."""
    if depth > 12:
        return
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, float):
        yield value
    elif isinstance(value, int):
        return
    elif isinstance(value, str):
        for text in _NUMBER.findall(value):
            if "." in text or "e" in text.lower():
                yield float(text)
    elif hasattr(value, "model_dump"):
        yield from _floats_in(value.model_dump(), depth + 1)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key not in LABELS:
                yield from _floats_in(item, depth + 1)
    elif isinstance(value, list | tuple | set | frozenset):
        for item in value:
            yield from _floats_in(item, depth + 1)
    elif hasattr(value, "__dataclass_fields__"):
        for name in value.__dataclass_fields__:
            if name not in LABELS:
                yield from _floats_in(getattr(value, name, None), depth + 1)
    elif hasattr(value, "tolist"):  # a numpy array or scalar
        yield from _floats_in(value.tolist(), depth + 1)


def _scale(value: Any) -> Any:
    if isinstance(value, bool) or not isinstance(value, float):
        if isinstance(value, dict):
            return {key: _scale(item) for key, item in value.items()}
        if isinstance(value, list):
            return [_scale(item) for item in value]
        return value
    return value * PERTURBATION


def precise_project(project: Any) -> Any:
    """``project`` with every float scaled by :data:`PERTURBATION` (15 significant digits)."""
    return type(project).model_validate(_scale(project.model_dump(mode="python")))


def is_rounding(value: float, reference: float) -> bool:
    """Whether ``value`` is ``reference`` rounded to 3 to 14 significant digits (and not equal)."""
    if value == reference:
        return False
    return any(float(f"{reference:.{digits}g}") == value for digits in range(3, 15))


def near_misses(
    found: Iterable[float], references: set[float], allowed: set[float]
) -> list[tuple[float, float]]:
    """``(found, reference)`` for each found number that is a reference rounded."""
    ordered = sorted(r for r in references if r != 0.0 and math.isfinite(r))
    misses = []
    for value in set(found):
        if value in references or value in allowed or not math.isfinite(value) or value == 0:
            continue
        low = bisect.bisect_left(ordered, value - abs(value) * NEAR)
        high = bisect.bisect_right(ordered, value + abs(value) * NEAR)
        for reference in ordered[low:high]:
            if is_rounding(value, reference):
                misses.append((value, reference))
                break
    return misses


# ── inventory ────────────────────────────────────────────────────────────────


@dataclass
class Inputs:
    """The numeric inputs of one window."""

    floats: list[QDoubleSpinBox] = field(default_factory=list)
    integers: list[QSpinBox] = field(default_factory=list)
    line_edits: list[QLineEdit] = field(default_factory=list)
    texts: list[QPlainTextEdit] = field(default_factory=list)
    cells: list[tuple[QTableWidget, int, int]] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        return {
            "float fields": len(self.floats),
            "integer spin boxes": len(self.integers),
            "line edits": len(self.line_edits),
            "text fields": len(self.texts),
            "editable table cells": len(self.cells),
        }


def _owned_by_spin_or_combo(edit: QLineEdit) -> bool:
    parent = edit.parent()
    return isinstance(parent, QAbstractSpinBox | QComboBox)


def _editable_table(table: QTableWidget) -> bool:
    return table.editTriggers() != QAbstractItemView.EditTrigger.NoEditTriggers


def inputs_of(root: QWidget) -> Inputs:
    """Every input of ``root`` that takes a number (or a list of numbers)."""
    found = Inputs()
    for widget in [root, *root.findChildren(QWidget)]:
        if isinstance(widget, QDoubleSpinBox):
            found.floats.append(widget)
        elif isinstance(widget, QSpinBox):
            found.integers.append(widget)
        elif isinstance(widget, QLineEdit):
            if not _owned_by_spin_or_combo(widget) and not widget.isReadOnly():
                found.line_edits.append(widget)
        elif isinstance(widget, QPlainTextEdit):
            if not widget.isReadOnly():
                found.texts.append(widget)
        elif isinstance(widget, QTableWidget) and _editable_table(widget):
            for row in range(widget.rowCount()):
                for column in range(widget.columnCount()):
                    item = widget.item(row, column)
                    if (
                        item is not None
                        and item.flags() & Qt.ItemFlag.ItemIsEditable
                        and _NUMBER.fullmatch(item.text().strip() or "x")
                    ):
                        found.cells.append((widget, row, column))
    return found


# ── what a window hands back ─────────────────────────────────────────────────

#: Methods the reading never calls: they show, run, save or change state.
_NOT_GETTERS = re.compile(
    r"^(exec|show|open|close|accept|reject|done|run|start|stop|save|load|export|import|"
    r"apply|delete|remove|add|set|refresh|rebuild|reload|update|clear|reset|paint|"
    r"render|print|copy|paste|cut|select|create|new|edit|draw|plot|redraw|on|toggle|"
    r"browse|pick|choose|generate|propose|insert|push|undo|redo|grab|resize|move)"
)

#: Getters whose text is a description for the user, not a value read back.
LABEL_GETTERS = ("_text", "_label", "_title", "_name", "_html", "_message")

_QT_NAMES = {name for cls in (QDialog, QWidget) for name in dir(cls)}


def getters(widget: QWidget) -> Iterator[tuple[str, Callable[[], Any]]]:
    """The public methods of ``widget``'s own classes that take nothing and return something."""
    seen: set[str] = set()
    for cls in type(widget).__mro__:
        if not cls.__module__.startswith("opensees_studio."):
            continue
        for name, member in vars(cls).items():
            if name.startswith("_") or name in seen or name in _QT_NAMES:
                continue
            if _NOT_GETTERS.match(name):
                continue
            seen.add(name)
            if isinstance(member, property):
                yield name, lambda member=member: member.fget(widget)  # type: ignore[misc]
                continue
            if not inspect.isfunction(member):
                continue
            signature = inspect.signature(member)
            required = [
                p
                for p in list(signature.parameters.values())[1:]
                if p.default is p.empty and p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD)
            ]
            returns = signature.return_annotation
            if required or returns in (None, "None", str, "str") or name.endswith(LABEL_GETTERS):
                continue
            yield name, getattr(widget, name)


def _cell_copy_texts(widget: QWidget) -> Iterator[str]:
    from opensees_studio.views.table_copy import COPY_ROLE

    def tree(item: QTreeWidgetItem, columns: int) -> Iterator[str]:
        for column in range(columns):
            full = item.data(column, COPY_ROLE)
            yield full if isinstance(full, str) else item.text(column)
        for index in range(item.childCount()):
            yield from tree(item.child(index), columns)

    if isinstance(widget, QTableWidget):
        for row in range(min(widget.rowCount(), 300)):
            for column in range(widget.columnCount()):
                item = widget.item(row, column)
                if item is not None:
                    full = item.data(COPY_ROLE)
                    yield full if isinstance(full, str) else item.text()
    elif isinstance(widget, QTreeWidget):
        for index in range(widget.topLevelItemCount()):
            yield from tree(widget.topLevelItem(index), widget.columnCount())
    elif isinstance(widget, QListWidget):
        for index in range(widget.count()):
            item = widget.item(index)
            full = item.data(COPY_ROLE)
            yield full if isinstance(full, str) else item.text()


@dataclass
class Reading:
    """What one window hands back, by channel."""

    channels: dict[str, list[float]] = field(default_factory=dict)

    def add(self, channel: str, values: Iterable[float]) -> None:
        self.channels.setdefault(channel, []).extend(values)


def read_back(widget: QWidget, *, with_getters: bool = True) -> Reading:
    """The numbers ``widget`` would hand back or put on the clipboard, by channel."""
    reading = Reading()
    found = inputs_of(widget)
    for spin in found.floats:
        reading.add(f"field {spin.objectName() or type(spin).__name__}", [spin.value()])
    for edit in found.line_edits:
        reading.add(f"line edit {edit.objectName()}", _floats_in(edit.text()))
    for text in found.texts:
        reading.add("text field", _floats_in(text.toPlainText()))
    for child in [widget, *widget.findChildren(QWidget)]:
        if isinstance(child, QTableWidget | QTreeWidget | QListWidget):
            reading.add(
                f"copy {type(child).__name__} {child.objectName()}",
                _floats_in(list(_cell_copy_texts(child))),
            )
    if with_getters:
        for name, call in getters(widget):
            try:
                value = call()
            except Exception:
                continue
            reading.add(f"getter {name}()", _floats_in(value))
    return reading


# ── typing values ────────────────────────────────────────────────────────────


def _marker(index: int, low: float, high: float) -> float | None:
    """A 15-significant-digit value in ``[low, high]``, distinct for every ``index``."""
    base = MARKER * (1.0 + 0.031 * (index % 300))
    for exponent in (0, -1, 1, -2, 2, -3, 3, -4, 4, -6, 6, -8, 8):
        for sign in (1.0, -1.0):
            value = sign * base * 10.0**exponent
            if low <= value <= high:
                return value
    return None


def type_markers(widget: QWidget, start: int = 0) -> tuple[list[float], list[str]]:
    """Type a marker into every numeric input of ``widget``; returns the markers and failures.

    A float field gets its marker typed and committed as the user would; the
    field must then hold the marker exactly. Line edits and table cells holding
    numbers get one marker per number.
    """
    markers: list[float] = []
    failures: list[str] = []
    found = inputs_of(widget)
    index = start
    for spin in found.floats:
        value = _marker(index, spin.minimum(), spin.maximum())
        index += 1
        if value is None:
            continue
        edit = spin.lineEdit()
        spin.setFocus()
        edit.selectAll()
        edit.setText(spin.prefix() + repr(value) + spin.suffix())
        spin.interpretText()
        spin.editingFinished.emit()
        markers.append(value)
        if spin.value() != value:
            failures.append(
                f"{type(widget).__name__}: {type(spin).__name__} {spin.objectName()!r} "
                f"holds {spin.value()!r} after typing {value!r}"
            )

    def replace(text: str) -> str:
        nonlocal index

        def one(match: re.Match[str]) -> str:
            nonlocal index
            value = _marker(index, -math.inf, math.inf)
            index += 1
            assert value is not None
            markers.append(value)
            return repr(value)

        return _NUMBER.sub(one, text)

    for edit in found.line_edits:
        if _NUMBER.search(edit.text()):
            edit.setText(replace(edit.text()))
            edit.editingFinished.emit()
    for table, row, column in found.cells:
        item = table.item(row, column)
        if item is not None:
            item.setText(replace(item.text()))
    return markers, failures


# ── the scan ─────────────────────────────────────────────────────────────────

#: The second run's perturbation: a value that only follows the first is a default.
SECOND_PERTURBATION = 1.0876543210987654


@dataclass(frozen=True)
class Loss:
    """A number that came back rounded: where, what came back, and what was given."""

    window: str
    channel: str
    found: float
    given: float

    def __str__(self) -> str:
        return f"{self.window} {self.channel}: {self.found!r} for {self.given!r}"


def _scaled(project: Any, factor: float) -> Any:
    global PERTURBATION
    saved = PERTURBATION
    PERTURBATION = factor
    try:
        return precise_project(project)
    finally:
        PERTURBATION = saved


def _reopen_run(original: Any, factor: float) -> tuple[dict[str, Reading], set[float]]:
    from tests.gui.interface_probe import build_every_widget

    project = _scaled(original, factor)
    built, _failed = build_every_widget(project)
    try:
        return {type(w).__name__: read_back(w) for w in built}, set(_floats_in(project))
    finally:
        dispose(built)


def _forward_run(
    original: Any, start: int
) -> tuple[dict[str, Reading], dict[str, list[float]], list[str]]:
    from tests.gui.interface_probe import build_every_widget

    built, _failed = build_every_widget(original)
    readings: dict[str, Reading] = {}
    markers: dict[str, list[float]] = {}
    failures: list[str] = []
    try:
        for widget in built:
            name = type(widget).__name__
            if name.startswith("_"):  # an abstract base: its subclasses are typed into
                continue
            typed, failed = type_markers(widget, start)
            failures.extend(failed)
            markers[name] = typed
            readings[name] = read_back(widget)
        return readings, markers, failures
    finally:
        dispose(built)


def dispose(built: list[QWidget]) -> None:
    """Delete what the probe built, now (not at the next event loop turn)."""
    from PySide6.QtCore import QCoreApplication, QEvent

    for widget in built:
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _differential(
    first: dict[str, Reading],
    second: dict[str, Reading],
    references: Callable[[str], set[float]],
    allowed: set[float],
) -> list[Loss]:
    losses = []
    for window, reading in first.items():
        other = second.get(window, Reading())
        for channel, values in reading.channels.items():
            again = set(other.channels.get(channel, []))
            for found, given in near_misses(values, references(window), allowed):
                if found not in again:  # it moved with the input: it is the input, rounded
                    losses.append(Loss(window, channel, found, given))
    return losses


def scan(original: Any) -> tuple[list[Loss], list[str]]:
    """Every rounded number the windows built from ``original`` hand back, and field failures.

    Each direction runs twice with different values, and a number counts as a
    loss only when it changed with them: a default or a catalog value that
    happens to look like a rounded input stays the same in both runs.
    """
    first, refs_first = _reopen_run(original, PERTURBATION)
    second, _refs = _reopen_run(original, SECOND_PERTURBATION)
    plain = set(_floats_in(original))
    losses = _differential(first, second, lambda _window: refs_first, plain)
    typed_first, markers_first, failures = _forward_run(original, 0)
    typed_second, _markers, _failures = _forward_run(original, 151)
    losses += _differential(
        typed_first,
        typed_second,
        lambda window: set(markers_first.get(window, [])),
        plain | refs_first,
    )
    return losses, failures
