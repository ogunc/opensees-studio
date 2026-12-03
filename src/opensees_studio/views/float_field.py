"""One numeric input for every floating-point value in the GUI.

:class:`FloatField` is a ``QDoubleSpinBox`` that keeps the full double: it
accepts scientific notation (``1e-10``, ``2.9e4``), stores the typed value
without rounding it to a number of decimals, and displays the shortest text
that reads back to the same double (:func:`format_float`). It also takes basic
arithmetic: ``2*3.5``, ``12/4 + 1``, ``(6.5 - 0.3)/2`` evaluate on commit and
the field then shows the result (:func:`opensees_studio.core.arithmetic.evaluate_arithmetic`,
a parser, never ``eval``). Ranges still apply: text outside the range is never
accepted, and on focus-out the field returns to its last valid value. The
value commits on Enter, focus-out or a step, not on every keystroke.

While the field is not being edited it shows the value the way the rest of the
interface does, with at most three decimals or in scientific notation
(:func:`opensees_studio.core.number_format.format_number`). When that text is
shorter than the value, the field gets a yellowish background and its tool tip
gives the exact value; clicking into the field shows every digit again, and the
rounded text never replaces the stored value.

Text inputs holding lists of numbers (grid spacings, cyclic peaks) and table
cells use :func:`format_float` for display, so they lose no digits either.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QLocale
from PySide6.QtGui import QColor, QFocusEvent, QPalette, QValidator
from PySide6.QtWidgets import QApplication, QDoubleSpinBox, QWidget

from opensees_studio.core.arithmetic import evaluate_arithmetic, may_become_arithmetic
from opensees_studio.core.number_format import format_number, is_rounded
from opensees_studio.views.i18n import tr

_FULL_PRECISION = 323
"""QDoubleSpinBox's largest ``decimals``: a value is stored as typed, not rounded."""

ROUNDED_TINT = QColor("#f5c518")
"""The yellow mixed into a field's background when its text is rounded."""

_TINT_SHARE = 0.18
"""How much of :data:`ROUNDED_TINT` goes into the background: a light wash on either theme."""


def rounded_background(base: QColor) -> QColor:
    """``base`` washed with a little yellow: the background of a rounded value."""
    share = _TINT_SHARE
    return QColor(
        round(base.red() * (1 - share) + ROUNDED_TINT.red() * share),
        round(base.green() * (1 - share) + ROUNDED_TINT.green() * share),
        round(base.blue() * (1 - share) + ROUNDED_TINT.blue() * share),
    )


def format_float(value: float) -> str:
    """Shortest text that reads back to ``value`` exactly, with a decimal point.

    ``29000.0`` shows as ``29000``, ``1e-10`` as ``1e-10``, ``0.1`` as ``0.1``.
    """
    value = float(value)
    if value == 0.0:
        return "0"
    if not math.isfinite(value):
        return repr(value)
    text = repr(value)
    return text[:-2] if text.endswith(".0") else text


def parse_float(text: str) -> float:
    """The number in user input: a plain number or basic arithmetic, no nan or inf.

    ``"0.1"`` reads back exactly as ``float("0.1")``; ``"2*3.5"`` gives ``7.0``.
    Surrounding blanks are allowed. Raises :class:`ValueError` otherwise.
    """
    return evaluate_arithmetic(text)


class FloatField(QDoubleSpinBox):
    """Full-precision numeric field with scientific notation and arithmetic.

    Drop-in for ``QDoubleSpinBox``: ranges, steps, prefix, suffix and special
    value text work as before. :meth:`setDecimals` is ignored, since the field
    never rounds the value; only its text is shortened while it is not edited.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        super().setDecimals(_FULL_PRECISION)
        # A decimal point whatever the system locale; no group separators.
        self.setLocale(QLocale(QLocale.Language.C))
        # Commit on Enter, focus-out or a step, not per keystroke: typing 1e-10
        # passes through 1, 0.1, ... and 1e13 through 10.
        self.setKeyboardTracking(False)
        self._editing = False
        self._own_tool_tip = ""
        self._tinted = False
        self.valueChanged.connect(self._mark_rounding)
        self._show_text()
        self._mark_rounding()

    # ── rounded display ────────────────────────────────────────────────
    def shows_rounded(self) -> bool:
        """Whether the text on show has fewer digits than the stored value."""
        return not self._editing and not self._shows_special() and is_rounded(self.value())

    def _shows_special(self) -> bool:
        return bool(self.specialValueText()) and self.value() == self.minimum()

    def _mark_rounding(self, *_: object) -> None:
        rounded = self.shows_rounded()
        if rounded != self._tinted:
            self._tinted = rounded
            palette = QPalette(self.palette())
            if rounded:
                base = QApplication.palette(self).base().color()
                palette.setColor(QPalette.ColorRole.Base, rounded_background(base))
                self.setPalette(palette)
            else:
                self.setPalette(QPalette())
        tip = (
            tr("Rounded for display. Exact value: {value}").format(value=format_float(self.value()))
            if rounded
            else self._own_tool_tip
        )
        super().setToolTip(tip)

    def setToolTip(self, text: str) -> None:
        """The tool tip shown while the value is not rounded."""
        self._own_tool_tip = text
        if not self._tinted:
            super().setToolTip(text)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.ApplicationPaletteChange and self._tinted:
            # The theme changed: wash the new background, not the old one.
            self._tinted = False
            self.setPalette(QPalette())
            self._mark_rounding()

    def _show_text(self) -> None:
        if self._shows_special():
            return
        self.lineEdit().setText(self.prefix() + self.textFromValue(self.value()) + self.suffix())

    def focusInEvent(self, event: QFocusEvent) -> None:
        self._editing = True
        self._show_text()
        self._mark_rounding()
        super().focusInEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)  # commits what was typed, at full precision
        self._editing = False
        self._show_text()
        self._mark_rounding()

    def setDecimals(self, prec: int) -> None:
        """Ignored: the field keeps every digit of the value."""

    def _number_text(self, text: str) -> str:
        prefix, suffix = self.prefix(), self.suffix()
        if prefix and text.startswith(prefix):
            text = text[len(prefix) :]
        if suffix and text.endswith(suffix):
            text = text[: -len(suffix)]
        return text.strip()

    def validate(self, text: str, pos: int) -> object:
        special = self.specialValueText()
        if special and text == special:
            return QValidator.State.Acceptable, text, pos
        number = self._number_text(text)
        try:
            value = parse_float(number)
        except ValueError:
            state = (
                QValidator.State.Intermediate
                if may_become_arithmetic(number)
                else QValidator.State.Invalid
            )
            return state, text, pos
        if self.minimum() <= value <= self.maximum():
            return QValidator.State.Acceptable, text, pos
        return QValidator.State.Intermediate, text, pos

    def valueFromText(self, text: str) -> float:
        special = self.specialValueText()
        if special and text == special:
            return self.minimum()
        number = self._number_text(text)
        if not getattr(self, "_editing", True) and number == format_number(self.value()):
            # The rounded text on show stands for the stored value, every digit of it.
            return self.value()
        try:
            return parse_float(number)
        except ValueError:
            return self.value()

    def textFromValue(self, val: float) -> str:
        # Qt asks for text while the base class is still being built.
        return format_float(val) if getattr(self, "_editing", True) else format_number(val)
