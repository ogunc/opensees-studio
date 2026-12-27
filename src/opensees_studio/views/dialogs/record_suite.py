"""Design → Record Suite (ASCE 7-16 Ch. 16): the drift of a suite of time histories.

Tick the transient cases of the suite (one per ground motion or pair), give the
Table 12.12-1 drift limit and whether one unacceptable response is permitted,
and Check shows :func:`services.record_suite.suite_tables`: the peak storey
drift of each run and the suite's mean (or 120 % median) against twice the
limit (16.4.1.2). Nothing is stored in the project.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import Project
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.services.record_suite import SuiteSummary, suite_summary, suite_tables
from opensees_studio.services.results import TransientResults
from opensees_studio.views.docks.results_panel import ResultTableModel
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog, MessageArea


class RecordSuiteDialog(FittedDialog):
    """Pick the runs of a suite and check its storey drift (ASCE 7-16 16.4.1.2)."""

    def __init__(
        self, project: Project, results: Mapping[int, Any], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._runs = {cid: r for cid, r in results.items() if isinstance(r, TransientResults)}
        self.summary: SuiteSummary | None = None
        self.setWindowTitle("Record Suite (ASCE 7-16 Ch. 16)")
        self.setProperty(TOPIC_PROPERTY, "design.record_suite")
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Peak storey drift of each time-history run and of the suite: the mean of "
                "the runs, against twice the drift limit (ASCE 7-16 16.4.1.2)."
            )
        )
        layout.addWidget(QLabel("Transient cases of the suite:"))
        self.cases = QListWidget()
        for cid, run in sorted(self._runs.items()):
            item = QListWidgetItem(run.case_name or str(cid))
            item.setData(Qt.ItemDataRole.UserRole, cid)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.cases.addItem(item)
        layout.addWidget(self.cases)
        form = QFormLayout()
        self.drift_limit = FloatField()
        self.drift_limit.setRange(0.001, 0.1)
        design = project.design
        self.drift_limit.setValue(design.drift_limit if design is not None else 0.020)
        self.drift_limit.setToolTip(tr("Table 12.12-1 allowable storey drift ratio Δa / hsx"))
        form.addRow("Drift limit of Table 12.12-1:", self.drift_limit)
        self.allow_one = QCheckBox(
            "One unacceptable response permitted (Risk Category I or II, no spectral matching)"
        )
        self.allow_one.setChecked(True)
        form.addRow(self.allow_one)
        layout.addLayout(form)
        check = QPushButton("&Check")
        check.clicked.connect(self.run_check)
        layout.addWidget(check)
        self.message = MessageArea()
        layout.addWidget(self.message)
        self.table = QTableView()
        self.runs_table = QTableView()
        layout.addWidget(self.table, 1)
        layout.addWidget(self.runs_table, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def chosen(self) -> list[TransientResults]:
        """The ticked runs, in the list's order."""
        out = []
        for row in range(self.cases.count()):
            item = self.cases.item(row)
            if item.checkState() == Qt.CheckState.Checked:
                out.append(self._runs[int(item.data(Qt.ItemDataRole.UserRole))])
        return out

    def run_check(self) -> SuiteSummary | None:
        """Read the ticked runs and show the tables; None with the reason shown."""
        try:
            summary = suite_summary(
                self._project,
                self.chosen(),
                drift_limit=self.drift_limit.value(),
                allow_one=self.allow_one.isChecked(),
            )
        except ValueError as exc:
            self.message.show_message(str(exc), "error")
            return None
        self.summary = summary
        runs, check = suite_tables(summary)
        self.table.setModel(ResultTableModel(check))
        self.runs_table.setModel(ResultTableModel(runs))
        verdict = tr("The suite meets 16.4.1.2.") if summary.passes else tr("NOT satisfied.")
        level = "info" if summary.passes else "warning"
        self.message.show_message(" ".join([verdict, *check.notes]), level)
        return summary
