"""Design → Tower Members: TIA-222-H chapter 4 (or ASCE 10-15) ratios of a tower's members."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import Project
from opensees_studio.core.labels import label_of
from opensees_studio.core.number_format import format_number, shown_number
from opensees_studio.core.towers.check import STANDARDS, TowerCheckReport
from opensees_studio.services.tower_check import tower_check
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import table_item

_HEADERS = (
    "Member",
    "Role",
    "Section",
    "L",
    "KL/r",
    "Limit",
    "Pu (compression)",
    "φPn",
    "Tu (tension)",
    "φTn",
    "Ratio",
    "Combination",
)

_POLE_HEADERS = (
    "Member",
    "Section",
    "Sides",
    "D",
    "t",
    "Pu",
    "φPn",
    "Mu",
    "φMn",
    "Vu",
    "φVn",
    "Tu",
    "φTn",
    "Ratio",
    "Combination",
)

_ROLES = {"leg": "Leg", "diagonal": "Diagonal", "horizontal": "Horizontal"}

_FAIL = QColor("#f8d7da")


class TowerCheckDialog(FittedDialog):
    """Checks the tower's members over the results in memory and lists the ratios."""

    def __init__(
        self, project: Project, case_results: Mapping[int, Any], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Tower Members ({standard})").format(standard=STANDARDS[0]))
        self.resize(980, 560)
        self._project = project
        self._results = case_results
        self._report: TowerCheckReport | None = None
        self.select_failing_requested = False

        layout = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Axial check of the legs, diagonals and horizontals of the tower's groups, "
                "and the 4.8.2 interaction of a monopole's shaft (TIA-222-H chapter 4), "
                "over every load combination with results."
            )
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Legs and braces checked to")))
        self.standard = QComboBox()
        self.standard.addItems(STANDARDS)
        self.standard.setToolTip(
            tr(
                "ASCE 10-15 (transmission towers): design stresses of chapter 3 for the "
                "design-factored loads, angles and solid bars only. A monopole's shaft and "
                "the guys stay TIA-222-H."
            )
        )
        self.standard.currentIndexChanged.connect(self._check)
        row.addWidget(self.standard)
        row.addStretch(1)
        layout.addLayout(row)
        self.multi_bolt = QCheckBox(tr("Brace ends with two or more bolts"))
        self.multi_bolt.toggled.connect(self._check)
        layout.addWidget(self.multi_bolt)
        self.summary = QLabel()
        layout.addWidget(self.summary)
        self.table = QTableWidget(0, len(_HEADERS))
        self.table.setHorizontalHeaderLabels([tr(h) for h in _HEADERS])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSortingEnabled(False)
        layout.addWidget(self.table, 1)
        self.poles = QTableWidget(0, len(_POLE_HEADERS))
        self.poles.setHorizontalHeaderLabels([tr(h) for h in _POLE_HEADERS])
        self.poles.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.poles, 1)
        self.notes = QLabel()
        self.notes.setWordWrap(True)
        layout.addWidget(self.notes)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.select_failing = QPushButton(tr("Select Failing Members"))
        buttons.addButton(self.select_failing, QDialogButtonBox.ButtonRole.ActionRole)
        self.select_failing.clicked.connect(self._on_select_failing)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._check()

    def report(self) -> TowerCheckReport | None:
        return self._report

    def failing_elements(self) -> set[int]:
        return {m.element_id for m in self._report.failing} if self._report else set()

    def _on_select_failing(self) -> None:
        self.select_failing_requested = True
        self.accept()

    def _check(self) -> None:
        standard = STANDARDS[self.standard.currentIndex()]
        self.setWindowTitle(tr("Tower Members ({standard})").format(standard=standard))
        report = tower_check(
            self._project,
            self._results,
            multi_bolt=self.multi_bolt.isChecked(),
            standard=standard,
        )
        self._report = report
        self.summary.setText(
            tr("{n} members checked, {failing} failing, largest ratio {ratio}.").format(
                n=report.checked,
                failing=len(report.failing),
                ratio=format_number(report.max_ratio),
            )
        )
        self.notes.setText("\n".join(tr(n) for n in report.notes))
        self.select_failing.setEnabled(bool(report.failing))
        self._fill_poles(report)
        self.table.setVisible(bool(report.members) or not report.poles)
        rows = sorted(report.members, key=lambda m: -m.ratio)
        self.table.setRowCount(len(rows))
        for r, m in enumerate(rows):
            values = (
                label_of(self._project, "element", m.element_id),
                tr(_ROLES.get(m.role, m.role)),
                m.section,
                shown_number(m.length),
                shown_number(m.klr),
                shown_number(m.limit),
                shown_number(m.compression),
                shown_number(m.compression_strength),
                shown_number(m.tension),
                shown_number(m.tension_strength),
                shown_number(m.ratio),
                m.governing,
            )
            for c, text in enumerate(values):
                item = table_item(text)
                if c >= 3 and c <= 10:
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                if not m.ok:
                    item.setBackground(_FAIL)
                    if (c == 4 and m.slender) or (c == 10 and m.ratio > 1.0):
                        item.setToolTip(tr("Over the limit"))
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()

    def _fill_poles(self, report: TowerCheckReport) -> None:
        self.poles.setVisible(bool(report.poles))
        rows = sorted(report.poles, key=lambda p: -p.ratio)
        self.poles.setRowCount(len(rows))
        for r, pole in enumerate(rows):
            f, s = pole.forces, pole.strength
            values = (
                label_of(self._project, "element", pole.element_id),
                pole.section,
                str(pole.shape.sides) if pole.shape.sides else tr("Round"),
                shown_number(pole.shape.d),
                shown_number(pole.shape.t),
                shown_number(max(f.axial, 0.0)),
                shown_number(s.axial),
                shown_number(f.moment),
                shown_number(s.flexure),
                shown_number(f.shear),
                shown_number(s.shear),
                shown_number(f.torque),
                shown_number(s.torsion),
                shown_number(pole.ratio),
                f.load_set,
            )
            for c, text in enumerate(values):
                item = table_item(text)
                if 3 <= c <= 13:
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                if not pole.ok:
                    item.setBackground(_FAIL)
                self.poles.setItem(r, c, item)
        self.poles.resizeColumnsToContents()
