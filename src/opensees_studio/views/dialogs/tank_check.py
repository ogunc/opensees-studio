"""Design → Tank Members (AWWA D100-21): the ratios of an elevated tank's tower."""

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
from opensees_studio.core.labels import label_of
from opensees_studio.core.number_format import format_number, shown_number
from opensees_studio.core.tanks.check import TankCheckReport
from opensees_studio.services.tank_check import tank_check
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import table_item

_HEADERS = (
    "Member",
    "Role",
    "Section",
    "L [m]",
    "KL/r",
    "Limit",
    "fa [MPa]",
    "Fa or Ft [MPa]",
    "fb [MPa]",
    "Fb [MPa]",
    "Ratio",
    "Combination",
)

_ROLES = {"column": "Column", "strut": "Strut", "rod": "Rod"}

_FAIL = QColor("#f8d7da")


class TankCheckDialog(FittedDialog):
    """Checks the tank's columns, struts and rods over the results in memory."""

    def __init__(
        self, project: Project, case_results: Mapping[int, Any], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Tank Members (AWWA D100-21)"))
        self.resize(1000, 560)
        self._project = project
        self._results = case_results
        self.select_failing_requested = False

        layout = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Allowable stress check of the columns, struts and rods of an elevated "
                "tank (AWWA D100-21 Sec. 3.2 to 3.4) over every load combination with "
                "results; wind and earthquake combinations take the one-third increase."
            )
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.summary = QLabel()
        layout.addWidget(self.summary)
        self.table = QTableWidget(0, len(_HEADERS))
        self.table.setHorizontalHeaderLabels([tr(h) for h in _HEADERS])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table, 1)
        self.notes = QLabel()
        self.notes.setWordWrap(True)
        layout.addWidget(self.notes)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.select_failing = QPushButton(tr("Select Failing Members"))
        buttons.addButton(self.select_failing, QDialogButtonBox.ButtonRole.ActionRole)
        self.select_failing.clicked.connect(self._on_select_failing)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._report = tank_check(project, case_results)
        self._fill()

    def report(self) -> TankCheckReport:
        return self._report

    def failing_elements(self) -> set[int]:
        return {m.element_id for m in self._report.failing}

    def _on_select_failing(self) -> None:
        self.select_failing_requested = True
        self.accept()

    def _fill(self) -> None:
        report = self._report
        self.summary.setText(
            tr("{n} members checked, {failing} failing, largest ratio {ratio}.").format(
                n=len(report.members),
                failing=len(report.failing),
                ratio=format_number(report.max_ratio),
            )
        )
        self.notes.setText("\n".join(tr(n) for n in report.notes))
        self.select_failing.setEnabled(bool(report.failing))
        rows = sorted(report.members, key=lambda m: -m.ratio)
        self.table.setRowCount(len(rows))
        mpa = 1e-6
        for r, m in enumerate(rows):
            rod = m.role == "rod"
            values = (
                label_of(self._project, "element", m.element_id),
                tr(_ROLES.get(m.role, m.role)),
                m.section,
                shown_number(m.length),
                "" if rod else shown_number(m.klr),
                "" if rod else shown_number(m.limit),
                shown_number(m.fa * mpa),
                shown_number(m.allowable_axial * mpa),
                "" if rod else shown_number(m.fb * mpa),
                "" if rod else shown_number(m.allowable_bending * mpa),
                shown_number(m.ratio),
                m.governing,
            )
            for c, text in enumerate(values):
                item = table_item(text)
                if 3 <= c <= 10:
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                if not m.ok:
                    item.setBackground(_FAIL)
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()


__all__ = ["TankCheckDialog"]
