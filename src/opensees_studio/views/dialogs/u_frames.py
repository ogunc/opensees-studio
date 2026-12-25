"""Design → U-Frames (Pedestrian Bridges): Art. 7.1.1 of the AASHTO pedestrian bridge Guide."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import Project
from opensees_studio.core.labels import label_of
from opensees_studio.core.number_format import format_number, shown_number
from opensees_studio.core.units import labels_for
from opensees_studio.services.u_frames import UFrameError, UFrameReport, u_frame_report
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import table_item

_HEADERS = ("Member", "C", "K", "Pavg", "Combination", "Hf", "h", "Hf h")
_POST_HEADERS = ("End post", "Pu", "Combination", "0.01 Pu", "Moment")


class UFramesDialog(FittedDialog):
    """The lateral forces at the top of the verticals and end posts of a half-through truss."""

    def __init__(
        self, project: Project, case_results: Mapping[int, Any], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("U-Frames (Pedestrian Bridges)"))
        self.resize(980, 640)
        self._project = project
        self._results = case_results
        self._report: UFrameReport | None = None
        units = labels_for(project.meta.units)
        layout = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "AASHTO Guide Specifications for Pedestrian Bridges, Art. 7.1: K of each top "
                "chord member from Table 7.1.2-1 with the U-frame stiffness C, then the lateral "
                "force Hf = 0.01/K (at least 0.003) times the average factored compression of "
                "the two chord members beside each vertical, at its top; end posts take 1 % of "
                "their axial load. Apply Hf with the loads that give that compression."
            )
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QFormLayout()
        self.own_height = QCheckBox(tr("Effective height of the verticals"))
        self.own_height.setToolTip(
            tr(
                "From the floor beam to the chord's centre; unticked, each vertical's length "
                "joint to joint."
            )
        )
        self.height_field = FloatField()
        self.height_field.setRange(1e-9, 1e9)
        self.height_field.setEnabled(False)
        self.own_height.toggled.connect(self.height_field.setEnabled)
        form.addRow(self.own_height, self.height_field)
        self.panels = QSpinBox()
        self.panels.setRange(4, 16)
        self.panels.setToolTip(tr("Number of panels n of Table 7.1.2-1 (4 to 16)."))
        form.addRow(tr("Panels n:"), self.panels)
        layout.addLayout(form)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.table = QTableWidget(0, len(_HEADERS))
        headers = [tr(h) for h in _HEADERS]
        headers[1] = f"C [{units.force}/{units.length}]"
        for c in (3, 5):
            headers[c] = f"{headers[c]} [{units.force}]"
        headers[6] = f"h [{units.length}]"
        headers[7] = f"{headers[7]} [{units.force}·{units.length}]"
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table, 2)
        self.posts = QTableWidget(0, len(_POST_HEADERS))
        post_headers = [tr(h) for h in _POST_HEADERS]
        post_headers[1] = f"Pu [{units.force}]"
        post_headers[3] = f"0.01 Pu [{units.force}]"
        post_headers[4] = f"{post_headers[4]} [{units.force}·{units.length}]"
        self.posts.setHorizontalHeaderLabels(post_headers)
        self.posts.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.posts, 1)
        self.notes = QLabel()
        self.notes.setWordWrap(True)
        layout.addWidget(self.notes)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        compute = QPushButton(tr("Compute"))
        compute.clicked.connect(self.run)
        buttons.addButton(compute, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.run(first=True)

    def report(self) -> UFrameReport | None:
        return self._report

    def run(self, *_args: object, first: bool = False) -> None:
        try:
            self._report = u_frame_report(
                self._project,
                self._results,
                height=self.height_field.value() if self.own_height.isChecked() else None,
                panels=None if first else self.panels.value(),
            )
        except UFrameError as exc:
            self._report = None
            self.summary.setText(tr(str(exc)))
            self.table.setRowCount(0)
            self.posts.setRowCount(0)
            self.notes.setText("")
            return
        if first:
            self.panels.blockSignals(True)
            self.panels.setValue(self._report.panels)
            self.panels.blockSignals(False)
            heights = [v.height for v in self._report.verticals]
            if heights:
                self.height_field.setValue(max(heights))
        self._fill(self._report)

    def _fill(self, report: UFrameReport) -> None:
        self.summary.setText(self.summary_text())
        self.notes.setText("\n".join(tr(n) for n in report.notes))
        self.table.setRowCount(len(report.verticals))
        for r, v in enumerate(report.verticals):
            values: tuple[str, ...] = (
                label_of(self._project, "element", v.element_id),
                shown_number(v.stiffness),
                shown_number(v.k),
                shown_number(v.average_compression),
                v.combination,
                shown_number(v.force),
                shown_number(v.height),
                shown_number(v.moment),
            )
            self._row(self.table, r, values, text_columns=(0, 4))
        self.posts.setRowCount(len(report.end_posts))
        for r, p in enumerate(report.end_posts):
            values = (
                label_of(self._project, "element", p.element_id),
                shown_number(p.compression),
                p.combination,
                shown_number(p.force),
                shown_number(p.moment),
            )
            self._row(self.posts, r, values, text_columns=(0, 2))
        self.table.resizeColumnsToContents()
        self.posts.resizeColumnsToContents()

    @staticmethod
    def _row(
        table: QTableWidget, r: int, values: tuple[str, ...], text_columns: tuple[int, ...]
    ) -> None:
        for c, text in enumerate(values):
            item = table_item(text)
            if c not in text_columns:
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            table.setItem(r, c, item)

    def summary_text(self) -> str:
        report = self._report
        if report is None:
            return tr("No U-frames.")
        largest = max((v.force for v in report.verticals), default=0.0)
        return tr(
            "{n} verticals, {posts} end posts, {panels} panels, trusses {width} apart; "
            "largest Hf {largest}."
        ).format(
            n=len(report.verticals),
            posts=len(report.end_posts),
            panels=report.panels,
            width=format_number(report.width),
            largest=format_number(largest),
        )


__all__ = ["UFramesDialog"]
