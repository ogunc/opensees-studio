"""Design → Girder Bridge (AASHTO LRFD 6.10): the line-girder check of a girder bridge."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialogButtonBox,
    QLabel,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import Project
from opensees_studio.core.number_format import format_number, shown_number
from opensees_studio.core.units import labels_for
from opensees_studio.services.girder_bridge_check import (
    GirderBridgeCheckError,
    GirderBridgeReport,
    girder_bridge_check,
)
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import table_item

_HEADERS = (
    "Girder",
    "Span",
    "x/L",
    "Mu+",
    "φMn+",
    "Mu-",
    "φMn-",
    "Cb",
    "Vu",
    "φVn",
    "Service II",
    "Ratio",
    "Governs",
)
_GIRDERS = {"interior": "Interior", "exterior": "Exterior"}
_GOVERNS = {
    "positive flexure": "Positive flexure",
    "negative flexure": "Negative flexure",
    "shear": "Shear",
    "Service II": "Service II",
}
_FAIL = QColor("#f8d7da")


class GirderBridgeCheckDialog(FittedDialog):
    """The interior and exterior girder at every station of the girder line."""

    def __init__(
        self, project: Project, results: Mapping[int, Any], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Girder Bridge (AASHTO LRFD)"))
        self.resize(1180, 640)
        self._project = project
        self._results = results
        self.select_failing_requested = False
        layout = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Strength I flexure and shear and Service II flange stresses of the interior "
                "and exterior girder (AASHTO LRFD 9th ed. 6.10), with HL-93 on the influence "
                "line times the distribution factors of 4.6.2.2. Run the DC1, DC2, DW and "
                "influence line cases first."
            )
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.table = QTableWidget(0, len(_HEADERS))
        units = labels_for(project.meta.units)
        headers = [tr(h) for h in _HEADERS]
        for c in (3, 4, 5, 6):
            headers[c] = f"{headers[c]} [{units.moment}]"
        for c in (8, 9):
            headers[c] = f"{headers[c]} [{units.force}]"
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table, 1)
        self.notes = QLabel()
        self.notes.setWordWrap(True)
        layout.addWidget(self.notes)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        recheck = QPushButton(tr("Check"))
        recheck.clicked.connect(self.run)
        buttons.addButton(recheck, QDialogButtonBox.ButtonRole.ActionRole)
        self.select_failing = QPushButton(tr("Select Failing Members"))
        buttons.addButton(self.select_failing, QDialogButtonBox.ButtonRole.ActionRole)
        self.select_failing.clicked.connect(self._on_select_failing)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._report = GirderBridgeReport()
        self.error = ""
        self.run()

    def run(self) -> None:
        try:
            self._report = girder_bridge_check(self._project, self._results)
            self.error = ""
        except GirderBridgeCheckError as exc:
            self._report = GirderBridgeReport()
            self.error = str(exc)
        self._fill()

    def report(self) -> GirderBridgeReport:
        return self._report

    def failing_elements(self) -> set[int]:
        return {s.element_id for s in self._report.failing}

    def _on_select_failing(self) -> None:
        self.select_failing_requested = True
        self.accept()

    def _fill(self) -> None:
        report = self._report
        worst = report.governing
        if self.error:
            self.summary.setText(tr(self.error))
        else:
            factors = []
            for name, f in report.factors.items():
                factors.append(
                    tr("{girder}: moment {moment}, shear {shear} lanes").format(
                        girder=tr(_GIRDERS[name]),
                        moment=format_number(f.moment_positive[0]),
                        shear=format_number(f.shear[0]),
                    )
                )
            self.summary.setText(
                tr("{section}: {n} stations, {failing} failing, largest ratio {ratio}.").format(
                    section=report.section,
                    n=len(report.stations),
                    failing=len(report.failing),
                    ratio=format_number(worst.ratio if worst else 0.0),
                )
                + "\n"
                + tr("Distribution factors")
                + ": "
                + "; ".join(factors)
            )
        self.notes.setText("\n".join(tr(n) for n in report.notes))
        self.select_failing.setEnabled(bool(report.failing))
        self.table.setRowCount(len(report.stations))

        def number(value: float | None) -> str:
            return "-" if value is None else format_number(value)

        for r, s in enumerate(report.stations):
            c = s.check
            values = (
                tr(_GIRDERS[s.girder]),
                str(s.span),
                shown_number(s.location),
                number(s.mu_max),
                number(s.positive_resistance),
                number(s.mu_min),
                number(s.negative_resistance),
                shown_number(c.cb) if c.method_negative else "-",
                shown_number(s.vu),
                shown_number(s.shear_resistance),
                shown_number(c.service),
                shown_number(s.ratio),
                tr(_GOVERNS[c.governing]),
            )
            for col, text in enumerate(values):
                item = table_item(text)
                if 1 <= col <= 11:
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                if not s.passes:
                    item.setBackground(_FAIL)
                if c.notes and col == 12:
                    item.setToolTip("\n".join(c.notes))
                self.table.setItem(r, col, item)
        self.table.resizeColumnsToContents()

    def summary_text(self) -> str:
        if self.error:
            return self.error
        worst = self._report.governing
        return (
            f"{len(self._report.stations)} station(s), {len(self._report.failing)} failing, "
            f"largest ratio {format_number(worst.ratio if worst else 0.0)}"
        )


__all__ = ["GirderBridgeCheckDialog"]
