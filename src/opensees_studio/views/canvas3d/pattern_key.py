"""The load pattern key in the top-left corner of a viewport: a small dropdown.

Collapsed it is one short line, "Patterns (n)", in the interface font on the
backing of the corner texts. Opened it lists the patterns drawn, each with the
colour of its arrows and a box that shows or hides its loads, under "All" and
"None". It closes on a click outside it or on Escape, and it takes only the
mouse events inside its own rectangle, so the canvas around it stays usable.

What is hidden is kept per project for the rest of the session
(:func:`hidden_patterns`, :func:`remember_hidden`), not in the project file.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QMenu,
    QPushButton,
    QToolButton,
    QWidget,
    QWidgetAction,
)

from opensees_studio.views.canvas3d.corner_overlay import MARGIN, PADDING_X, PADDING_Y
from opensees_studio.views.canvas3d.style import RenderStyle, legible
from opensees_studio.views.i18n import tr

#: Project key → ids of the load patterns hidden in it, for this session.
_HIDDEN: dict[str, frozenset[int]] = {}

#: Logical pixels: the side of a colour swatch in the list.
SWATCH = 12


def hidden_patterns(project_key: str) -> frozenset[int]:
    """The pattern ids hidden in the project ``project_key`` this session."""
    return _HIDDEN.get(project_key, frozenset())


def remember_hidden(project_key: str, ids: Iterable[int]) -> None:
    """Keep ``ids`` hidden in the project ``project_key`` until the session ends."""
    hidden = frozenset(ids)
    if hidden:
        _HIDDEN[project_key] = hidden
    else:
        _HIDDEN.pop(project_key, None)


def forget_hidden() -> None:
    """Show every pattern of every project again (a fresh session, or a test)."""
    _HIDDEN.clear()


@dataclass(frozen=True)
class PatternEntry:
    """One row of the key: a pattern, the colour of its arrows (None: no swatch)."""

    pattern_id: int
    name: str
    color: str | None
    hidden: bool = False


def _swatch(color: str | None, ink: str) -> QIcon:
    pixmap = QPixmap(SWATCH, SWATCH)
    pixmap.fill(Qt.GlobalColor.transparent)
    if color is not None:
        painter = QPainter(pixmap)
        painter.setPen(QColor(ink))
        painter.setBrush(QColor(color))
        painter.drawRect(0, 0, SWATCH - 1, SWATCH - 1)
        painter.end()
    return QIcon(pixmap)


class PatternKey(QToolButton):
    """The "Patterns (n)" button and its list; emits the hidden ids after every change."""

    hiddenChanged = Signal(frozenset)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("patternKey")
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._menu = QMenu(self)
        self._menu.setObjectName("patternKeyList")
        self.setMenu(self._menu)
        self._entries: list[PatternEntry] = []
        self._boxes: dict[int, QCheckBox] = {}
        self._style = RenderStyle()
        self.hide()

    # ── content ─────────────────────────────────────────────────────
    @property
    def entries(self) -> list[PatternEntry]:
        """The rows of the list, as last set."""
        return list(self._entries)

    @property
    def boxes(self) -> dict[int, QCheckBox]:
        """The show/hide box of each pattern, by id."""
        return dict(self._boxes)

    @property
    def hidden(self) -> frozenset[int]:
        """The ids whose box is clear."""
        return frozenset(e.pattern_id for e in self._entries if e.hidden)

    def set_entries(self, entries: Sequence[PatternEntry], style: RenderStyle) -> None:
        """Show these rows; no rows hides the key."""
        rows = [(e.pattern_id, e.name, e.color) for e in entries]
        rebuild = rows != [(e.pattern_id, e.name, e.color) for e in self._entries] or (
            style.label_ink != self._style.label_ink
        )
        self._style = style
        self._entries = list(entries)
        self._update_text()
        self._apply_style()
        if rebuild and not self._menu.isVisible():
            self._fill()
        else:  # the same patterns, or the list is open: only the ticks follow
            for entry in self._entries:
                box = self._boxes.get(entry.pattern_id)
                if box is not None:
                    box.blockSignals(True)
                    box.setChecked(not entry.hidden)
                    box.blockSignals(False)

    def place(self, top: float = MARGIN) -> None:
        """Pin the key to the left edge of its viewport, ``top`` logical pixels down."""
        self.adjustSize()
        self.move(QPoint(round(MARGIN), round(top)))
        self.raise_()

    # ── the list ────────────────────────────────────────────────────
    def show_all(self) -> None:
        """All: every pattern drawn."""
        self._set_hidden(frozenset())

    def show_none(self) -> None:
        """None: no pattern drawn."""
        self._set_hidden(frozenset(e.pattern_id for e in self._entries))

    def set_pattern_shown(self, pattern_id: int, shown: bool) -> None:
        """Tick or clear one pattern."""
        hidden = set(self.hidden)
        if shown:
            hidden.discard(pattern_id)
        else:
            hidden.add(pattern_id)
        self._set_hidden(frozenset(hidden))

    def _set_hidden(self, hidden: frozenset[int]) -> None:
        if hidden == self.hidden:
            return
        self._entries = [
            PatternEntry(e.pattern_id, e.name, e.color, e.pattern_id in hidden)
            for e in self._entries
        ]
        for pattern_id, box in self._boxes.items():
            box.blockSignals(True)
            box.setChecked(pattern_id not in hidden)
            box.blockSignals(False)
        self._update_text()
        self.hiddenChanged.emit(hidden)

    def _fill(self) -> None:
        self._menu.clear()
        self._boxes = {}
        header = QWidget(self._menu)
        row = QHBoxLayout(header)
        row.setContentsMargins(6, 2, 6, 2)
        for text, slot in ((tr("All"), self.show_all), (tr("None"), self.show_none)):
            button = QPushButton(text, header)
            button.setFlat(True)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(lambda _=False, fn=slot: fn())
            row.addWidget(button)
        row.addStretch(1)
        self._add_row(header)
        self._menu.addSeparator()
        for entry in self._entries:
            box = QCheckBox(entry.name, self._menu)
            box.setIcon(_swatch(entry.color, self._style.label_ink))
            box.setChecked(not entry.hidden)
            box.setContentsMargins(6, 0, 6, 0)
            box.toggled.connect(
                lambda on, pattern_id=entry.pattern_id: self.set_pattern_shown(pattern_id, on)
            )
            self._boxes[entry.pattern_id] = box
            self._add_row(box)

    def _add_row(self, widget: QWidget) -> None:
        action = QWidgetAction(self._menu)
        action.setDefaultWidget(widget)
        self._menu.addAction(action)

    # ── look ────────────────────────────────────────────────────────
    def _update_text(self) -> None:
        total = len(self._entries)
        shown = total - len(self.hidden)
        if total and shown < total:
            text = tr("Patterns ({shown}/{total})").format(shown=shown, total=total)
        else:
            text = tr("Patterns ({total})").format(total=total)
        self.setText(text + " ▾")  # a small down arrow: it opens
        self.setToolTip(tr("Show or hide the loads of each load pattern"))

    def _apply_style(self) -> None:
        paper = self._style.label_paper
        ink = legible(self._style.label_ink, paper, 4.5)
        self.setStyleSheet(
            "QToolButton#patternKey {"
            f" background: {paper}; color: {ink}; border: none; border-radius: 4px;"
            f" padding: 0px {PADDING_X:g}px; margin: 0px; }}"
            "QToolButton#patternKey::menu-indicator { image: none; width: 0px; }"
        )
        # One line of the interface font on the backing, as the corner texts.
        self.setFixedHeight(math.ceil(QFontMetricsF(self.font()).height() + 2.0 * PADDING_Y))
