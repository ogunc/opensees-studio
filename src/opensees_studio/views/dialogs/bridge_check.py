"""Design → Bridge Members (AASHTO LRFD 6.8, 6.9): the axial members of a truss bridge."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import Project
from opensees_studio.core.bridges.check import BridgeCheckReport, TensionOptions
from opensees_studio.core.design import aashto6
from opensees_studio.core.labels import label_of
from opensees_studio.core.number_format import format_number, shown_number
from opensees_studio.core.units import labels_for
from opensees_studio.services.bridge_check import bridge_check
from opensees_studio.views.dialogs.parametric_wizard import number_field
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import table_item

_HEADERS = (
    "Member",
    "Class",
    "Section",
    "Length",
    "KL/r",
    "L/r",
    "Pu compression",
    "φc Pn",
    "Pu tension",
    "Pr tension",
    "Ratio",
    "Equation",
    "Combination",
)
_CLASSES = {"primary": "Primary", "secondary": "Secondary"}
_FAIL = QColor("#f8d7da")


class BridgeCheckDialog(FittedDialog):
    """Checks chords, posts, verticals, diagonals and bracing over the results in memory."""

    def __init__(
        self, project: Project, case_results: Mapping[int, Any], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Bridge Members (AASHTO LRFD)"))
        self.resize(1120, 600)
        self._project = project
        self._results = case_results
        self.select_failing_requested = False
        layout = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Axial check of the truss members (AASHTO LRFD 9th ed. 6.8 tension, 6.9 "
                "compression with slender elements and single angles, 6.8.4 and 6.9.3 "
                "slenderness) over every load combination with results. Floor beams, "
                "stringers and the bending of the chords are not checked here."
            )
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QFormLayout()
        self._k = QComboBox()
        self._k.addItem(tr("0.750 (bolted or welded ends)"), aashto6.K_BOLTED_OR_WELDED)
        self._k.addItem(tr("0.875 (pinned ends)"), aashto6.K_PINNED)
        self._k.addItem("1.000", 1.0)
        self._net = number_field(1.0, minimum=0.1, maximum=1.0, step=0.05)
        self._net.setToolTip(tr("Net over gross area of the tension members' connections (6.8.3)."))
        self._rp = QComboBox()
        self._rp.addItem(tr("1.0 (holes drilled or reamed)"), 1.0)
        self._rp.addItem(tr("0.90 (holes punched full size)"), 0.9)
        self._u = number_field(1.0, minimum=0.1, maximum=1.0, step=0.05)
        self._u.setToolTip(
            tr("Shear lag factor U of 6.8.2.2; 1.0 when every element is connected.")
        )
        form.addRow(tr("K of compression members (4.6.2.5):"), self._k)
        form.addRow(tr("An/Ag:"), self._net)
        form.addRow(tr("Rp:"), self._rp)
        form.addRow(tr("U:"), self._u)
        layout.addLayout(form)
        self.summary = QLabel()
        layout.addWidget(self.summary)
        self.table = QTableWidget(0, len(_HEADERS))
        units = labels_for(project.meta.units)
        headers = [tr(h) for h in _HEADERS]
        headers[3] = f"{headers[3]} [{units.length}]"
        for c in (6, 7, 8, 9):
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
        self._report: BridgeCheckReport = BridgeCheckReport([])
        self.run()

    def tension_options(self) -> TensionOptions:
        return TensionOptions(
            net_ratio=self._net.value(), rp=float(self._rp.currentData()), u=self._u.value()
        )

    def run(self) -> None:
        self._report = bridge_check(
            self._project,
            self._results,
            k=float(self._k.currentData()),
            tension=self.tension_options(),
        )
        self._fill()

    def report(self) -> BridgeCheckReport:
        return self._report

    def failing_elements(self) -> set[int]:
        return {c.element_id for c in self._report.failing}

    def _on_select_failing(self) -> None:
        self.select_failing_requested = True
        self.accept()

    def _fill(self) -> None:
        report = self._report
        worst = report.governing
        self.summary.setText(
            tr("{n} members checked, {failing} failing, largest ratio {ratio}.").format(
                n=len(report.checks),
                failing=len(report.failing),
                ratio=format_number(worst.ratio if worst else 0.0),
            )
        )
        self.notes.setText("\n".join(tr(n) for n in report.notes))
        self.select_failing.setEnabled(bool(report.failing))
        rows = sorted(report.checks, key=lambda c: -c.ratio)
        self.table.setRowCount(len(rows))
        for r, c in enumerate(rows):
            d = c.demand
            governing = (
                d.compression_by
                if d.compression and d.compression / c.compression_resistance >= c.ratio
                else d.tension_by
            )
            values = (
                label_of(self._project, "element", c.element_id),
                tr(_CLASSES.get(c.member_class, c.member_class)),
                c.section,
                shown_number(c.length),
                shown_number(c.klr),
                shown_number(c.lr),
                shown_number(d.compression),
                shown_number(c.compression_resistance),
                shown_number(d.tension),
                shown_number(c.tension_resistance),
                shown_number(c.ratio),
                c.equation,
                governing,
            )
            for col, text in enumerate(values):
                item = table_item(text)
                if 3 <= col <= 10:
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                if not c.passes:
                    item.setBackground(_FAIL)
                self.table.setItem(r, col, item)
        self.table.resizeColumnsToContents()

    def summary_text(self) -> str:
        worst = self._report.governing
        return (
            f"{len(self._report.checks)} member(s), {len(self._report.failing)} failing, "
            f"largest ratio {format_number(worst.ratio if worst else 0.0)}"
        )


__all__ = ["BridgeCheckDialog"]
