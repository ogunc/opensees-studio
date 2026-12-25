"""Design → Concrete Reinforcement Design (ACI 318): bars and stirrups per member.

The window reads the case results the session has and runs nothing itself; the
design is :func:`services.concrete_reinforcement.design_reinforcement`. OK
saves the designed members in the project's concrete design settings (one
undoable command, by the window), where Design → Concrete Frame Check, the
calculation memory and the drawings read them.
"""

from __future__ import annotations

from functools import partial
from typing import Any

from PySide6.QtWidgets import (
    QCheckBox,
    QDialogButtonBox,
    QFormLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.design.rc_detail_model import RcBeamDetail, RcColumnDetail
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.labels import element_label
from opensees_studio.core.number_format import format_number, with_copy_text
from opensees_studio.services.concrete_reinforcement import (
    RcDesignReport,
    apply_design,
    design_reinforcement,
)
from opensees_studio.views.dialogs.concrete_design import (
    frame_system_combo,
    slenderness_combo,
    torsion_combo,
)
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog, MessageArea
from opensees_studio.views.table_copy import table_item

COLUMNS = ("Member", "Section", "Type", "Status", "Top (i / mid / j)", "Bottom", "Ties", "Notes")


def detail_cells(
    detail: RcBeamDetail | RcColumnDetail | None, length_factor: float
) -> tuple[str, str, str]:
    """Top, bottom and transverse bars of a member as the table and the memory show them."""
    if detail is None:
        return "—", "—", "—"
    if isinstance(detail, RcColumnDetail) and detail.n_round is not None:
        tie = f"{detail.tie} @ {format_number(detail.spacing * length_factor)}"
        return f"{detail.n_round} {detail.bar}", "", tie
    if isinstance(detail, RcColumnDetail):
        bars = f"{detail.bar_count} {detail.bar} ({detail.n_top} × {detail.n_side + 2})"
        ties = f"{detail.tie} @ {format_number(detail.spacing * length_factor)}"
        return bars, "", ties
    top = " / ".join(g.label() for g in detail.top)
    bottom = " / ".join(g.label() for g in detail.bottom)
    if detail.side is not None:
        bottom += " + 2 × " + detail.side.label()
    ties = (
        f"{detail.legs} {detail.stirrup} @ {format_number(detail.spacing_end * length_factor)} / "
        f"{format_number(detail.spacing_middle * length_factor)}"
    )
    return top, bottom, ties


class ConcreteReinforcementDialog(FittedDialog):
    """Design fills the table; OK keeps the designed bars."""

    def __init__(
        self, project: Any, results: dict[int, Any], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Concrete Reinforcement Design (ACI 318)")
        self.setProperty(TOPIC_PROPERTY, "design.concrete_design")
        self._project = project
        self._results = results
        self._report: RcDesignReport | None = None
        stored = (project.design or DesignSettings()).concrete or ConcreteDesign()
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Designs the bars and stirrups of every reinforced concrete beam (rectangle, T or "
            "L) and column (rectangle or circle) over the load sets of Design → Concrete Frame "
            "Check: beams per face at each end and in the middle, columns for axial force with "
            "biaxial bending, and torsion in both. "
            "OK keeps the bars; the frame check then reads them instead of the section's."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        system_row = QFormLayout()
        self._system = frame_system_combo(stored.frame_system)
        system_row.addRow("Frame system:", self._system)
        self._torsion = torsion_combo(stored.torsion)
        system_row.addRow("Torsion:", self._torsion)
        self._slenderness = slenderness_combo(stored.slenderness)
        system_row.addRow("Slenderness:", self._slenderness)
        layout.addLayout(system_row)
        self._clear = QCheckBox("Remove the designed bars (check the section's own)")
        self._clear.setEnabled(bool(stored.members))
        layout.addWidget(self._clear)
        run = QPushButton("Design Reinforcement")
        run.clicked.connect(self.run)
        layout.addWidget(run)
        self._table = QTableWidget(0, len(COLUMNS))
        self._table.setHorizontalHeaderLabels(list(COLUMNS))
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._table.setMinimumHeight(240)
        layout.addWidget(self._table)
        self._message = MessageArea()
        layout.addWidget(self._message)
        if stored.members:
            self._message.show_message(
                tr("{n} member(s) already have designed bars.").format(n=len(stored.members)),
                "info",
            )
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def report(self) -> RcDesignReport | None:
        return self._report

    def _base(self) -> DesignSettings | None:
        """The project's settings with the frame system, torsion and slenderness of the dialog."""
        base: DesignSettings | None = self._project.design
        chosen = {
            "frame_system": self._system.currentData(),
            "torsion": self._torsion.currentData(),
            "slenderness": self._slenderness.currentData(),
        }
        stored = (base or DesignSettings()).concrete or ConcreteDesign()
        if all(getattr(stored, name) == value for name, value in chosen.items()):
            return base
        concrete = stored.model_copy(update=chosen)
        return (base or DesignSettings()).model_copy(update={"concrete": concrete})

    def settings(self) -> DesignSettings | None:
        """The project's settings with the designed bars (or without any), None if unchanged."""
        base = self._base()
        if self._clear.isChecked():
            current = base or DesignSettings()
            concrete = (current.concrete or ConcreteDesign()).model_copy(update={"members": []})
            return current.model_copy(update={"concrete": concrete})
        if self._report is None:
            return base
        return apply_design(base, self._report)

    def run(self) -> None:
        self._clear.setChecked(False)
        self._report = report = design_reinforcement(self._project, self._results, self._base())
        self._table.setRowCount(len(report.rows))
        for row, item in enumerate(report.rows):
            top, bottom, ties = with_copy_text(partial(detail_cells, item.detail, 1.0))
            element = next(e for e in self._project.elements if e.id == item.element_id)
            cells = (
                element_label(element),
                item.section,
                tr(item.kind.capitalize()) if item.kind != "—" else "—",
                item.status,
                top,
                bottom,
                ties,
                "; ".join(item.notes),
            )
            for column, text in enumerate(cells):
                self._table.setItem(row, column, table_item(text))
        failing = any(r.status == "NG" for r in report.rows)
        level = "error" if failing else "info" if report.details else "warning"
        self._message.show_message(" ".join([report.summary(), *report.notes]), level)
