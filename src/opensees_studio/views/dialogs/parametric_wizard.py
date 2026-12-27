"""What every parametric structure wizard shares: frame, fields, messages, dry-run plan.

The Warehouse and Building wizards, and the steel-structure wizards after them
(signs, stairs, towers, tanks, bridges), are the same kind of dialog:

- a ``QWizard`` in the modern style with a wireframe preview on its side, the
  help page of its menu command, and fitted to the screen when it opens;
- pages whose Next button follows a check of what they hold
  (:class:`CompletablePage`), each closed by a wrapped note (:func:`closing_note`);
- length and pressure fields in the project's units (:meth:`length_field`,
  :meth:`pressure_field`, numbers given in metres and kPa);
- a last page that plans the structure "dry" with the planner the controller
  hands over and says what cannot be built before Finish
  (:meth:`dry_run`), with the same two messages everywhere
  (:func:`check_text`, :func:`cannot_text`).

:class:`ParametricWizard` is that frame; a wizard builds its own pages and
adds them in order with :meth:`add_pages`.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TypeVar

from PySide6.QtCore import Qt
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import QLabel, QSizePolicy, QWidget, QWizard, QWizardPage

from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.units import UnitSystem, labels_for
from opensees_studio.core.warehouse import length_from_m, pressure_from_kpa
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import fit_to_available_screen
from opensees_studio.views.table_copy import enable_full_copy_in
from opensees_studio.views.unverified_mark import add_mark

T = TypeVar("T")


class CompletablePage(QWizardPage):
    """A page whose Next button follows a callable the builder installs.

    Qt calls the virtual ``isComplete`` through the C++ vtable, so the check has
    to live on the class, not on the instance.
    """

    complete_check: Callable[[], bool] = staticmethod(lambda: True)

    def isComplete(self) -> bool:
        return self.complete_check()


def number_field(
    value: float, *, minimum: float, maximum: float, step: float, suffix: str = ""
) -> FloatField:
    """A full-double field with its range, step and unit suffix."""
    box = FloatField()
    box.setRange(minimum, maximum)
    box.setSingleStep(step)
    box.setValue(value)
    if suffix:
        box.setSuffix(f" {suffix}")
    return box


def closing_note(note: QLabel) -> QLabel:
    """``note`` as the last row of a page: wrapped, and given the height left below it.

    A wrapped label in a form is measured at the width it would like, not the
    one it gets, and loses its last line when the text runs longer in another
    language.
    """
    note.setWordWrap(True)
    note.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    note.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.MinimumExpanding)
    return note


def check_text(error: str) -> str:
    """The message of a page whose numbers do not make a structure."""
    return "<b>" + tr("Check the numbers:") + f"</b> {tr(error)}"


def cannot_text(prefix: str, error: str) -> str:
    """The message of a plan that does not fit the project (``prefix`` is translated)."""
    return f"<b>{tr(prefix)}</b> {tr(error)}"


class ParametricWizard(QWizard):
    """The frame of a parametric structure wizard (see the module's docstring)."""

    def __init__(
        self,
        *,
        title: str,
        topic: str,
        units: UnitSystem = UnitSystem.SI_M_N,
        preview: QWidget | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._units = units
        labels = labels_for(units)
        self._unit = labels.length
        self._force = labels.force
        self._pressure = f"{labels.force}/{labels.length}²"
        self.setWindowTitle(title)
        self.setProperty(TOPIC_PROPERTY, topic)
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)
        self.setOption(QWizard.WizardOption.NoBackButtonOnStartPage, True)
        if preview is not None:
            self.setSideWidget(preview)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not event.spontaneous():
            add_mark(self)
            enable_full_copy_in(self)
            fit_to_available_screen(self)

    def add_pages(self, pages: Sequence[QWizardPage]) -> None:
        """Add ``pages`` in order, numbered from 0."""
        for index, page in enumerate(pages):
            self.setPage(index, page)

    def length_field(self, metres: float, *, minimum: float = 0.0) -> FloatField:
        """A length in the project's unit, starting at ``metres``, in steps of 0.5 m."""
        return number_field(
            length_from_m(metres, self._units),
            minimum=minimum,
            maximum=1e9,
            step=length_from_m(0.5, self._units),
            suffix=self._unit,
        )

    def pressure_field(self, kpa: float) -> FloatField:
        """A pressure (a load per area) in the project's units, starting at ``kpa``."""
        return number_field(
            pressure_from_kpa(kpa, self._units),
            minimum=0.0,
            maximum=1e12,
            step=0.0,
            suffix=self._pressure,
        )

    @staticmethod
    def dry_run(
        plan: Callable[[], T], summary: Callable[[T], str], *, cannot: str
    ) -> tuple[str, str]:
        """``(text, error)``: ``plan()`` summarised, or why it cannot be built.

        ``plan`` raises ``ValueError`` (a generator's own error, or a plan that
        does not fit the project); ``cannot`` opens the message then, as in
        "Cannot create the building:". ``error`` is empty when the plan worked.
        """
        try:
            made = plan()
        except ValueError as exc:
            return cannot_text(cannot, str(exc)), str(exc)
        return summary(made), ""


__all__ = [
    "CompletablePage",
    "ParametricWizard",
    "cannot_text",
    "check_text",
    "closing_note",
    "number_field",
]
