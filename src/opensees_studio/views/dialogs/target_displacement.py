"""Design → Target Displacement: ASCE 41-23 7.4.3 on a pushover case of this session.

Pick the pushover case and the target spectrum, say where Ti, W, C0 and Cm
come from, and Compute shows every term of Eq. 7-29
(:func:`services.nsp_check.nsp_table`) with the pushover curve, its bilinear
idealization of Figure 7-3 and the target displacement. OK keeps the choices
in the project's design settings (the report repeats the calculation).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import Project
from opensees_studio.core.design.nsp_model import ConcreteHingeSettings, NspSettings
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.nsp import TargetDisplacement
from opensees_studio.core.number_format import format_number
from opensees_studio.services import concrete_hinges, steel_hinges
from opensees_studio.services.nsp_check import (
    SPANISH_NSP,
    NspError,
    evaluate,
    first_period,
    nsp_table,
)
from opensees_studio.services.result_tables import ResultTable
from opensees_studio.services.results import PushoverResults
from opensees_studio.views.docks.results_panel import ResultTableModel
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.plot_style import readable_plot
from opensees_studio.views.screen_fit import FittedDialog, MessageArea
from opensees_studio.views.stored_values import edited

#: Table 7-4 columns, as (stored value, label).
SYSTEMS = (
    ("other", "Other"),
    ("steel_moment_frame", "Steel moment frame"),
    ("steel_cbf", "Steel concentrically braced frame"),
    ("steel_ebf", "Steel eccentrically braced frame"),
    ("concrete_moment_frame", "Concrete moment frame"),
    ("concrete_shear_wall", "Concrete shear wall"),
    ("concrete_pier_spandrel", "Concrete pier-spandrel"),
)
#: Table 7-5 columns.
C0_KINDS = (
    ("other", "Other buildings, any load pattern"),
    ("shear_triangular", "Shear building, triangular load pattern"),
    ("shear_uniform", "Shear building, uniform load pattern"),
)
#: Table 4.2.2.2.2a of ACI 369.1-22, what controls the beams.
BEAM_CONDITIONS = (
    ("flexure", "Bars developed and embedded"),
    ("splice", "Inadequate development or splices along the span"),
    ("embedment", "Inadequate embedment into the joint"),
)


def _combo(items: tuple[tuple[str, str], ...], current: str) -> QComboBox:
    combo = QComboBox()
    for value, label in items:
        combo.addItem(tr(label), value)
    combo.setCurrentIndex(max(0, combo.findData(current)))
    return combo


def _table_model(headers: list[str], rows: list[list[str]]) -> ResultTableModel:
    """The table in the interface's language, with the words of the report."""
    if current_language() == "es":
        headers = [SPANISH_NSP.get(h, h) for h in headers]
        rows = [[SPANISH_NSP.get(cell, cell) for cell in row] for row in rows]
    return ResultTableModel(ResultTable("", headers, rows))  # type: ignore[arg-type]


class TargetDisplacementDialog(FittedDialog):
    """The NSP target displacement of one pushover case (ASCE 41-23 7.4.3.3)."""

    def __init__(
        self, project: Project, results: Mapping[int, Any], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._results = results
        self.outcome: TargetDisplacement | None = None
        self.hinge_states: list[steel_hinges.HingeState] = []
        self.concrete_states: list[concrete_hinges.ConcreteHingeState] = []
        stored = (project.design.nsp if project.design is not None else None) or NspSettings()
        self._stored = stored
        self.setWindowTitle("Target Displacement (ASCE 41-23)")
        self.setProperty(TOPIC_PROPERTY, "design.target_displacement")
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "The target displacement of the Nonlinear Static Procedure (ASCE 41-23 "
                "7.4.3.3.2) on a pushover case, with its bilinear idealization (Figure 7-3)."
            )
        )
        form = QFormLayout()
        self.pushover = QComboBox()
        for case in project.analyses:
            if case.type == "Pushover":
                self.pushover.addItem(case.name, case.id)
        self.pushover.setCurrentIndex(max(0, self.pushover.findData(stored.pushover_case_id)))
        form.addRow("Pushover case:", self.pushover)
        self.spectrum = QComboBox()
        for spectrum in project.target_spectra:
            self.spectrum.addItem(spectrum.name, spectrum.id)
        self.spectrum.setCurrentIndex(max(0, self.spectrum.findData(stored.target_spectrum_id)))
        form.addRow("Target spectrum (Sa in g):", self.spectrum)
        modal = first_period(results)
        self.ti_auto, self.ti = self._optional(
            stored.ti, modal or 0.5, "From the first modal period", auto_ok=modal is not None
        )
        form.addRow("Elastic period Ti [s]:", self._row(self.ti_auto, self.ti))
        self.weight_auto, self.weight = self._optional(
            stored.weight, 1.0, "From the masses along the push", auto_ok=True
        )
        form.addRow("Effective seismic weight W:", self._row(self.weight_auto, self.weight))
        self.stories = QSpinBox()
        self.stories.setRange(0, 200)
        self.stories.setSpecialValueText(tr("From the storeys"))
        self.stories.setValue(stored.stories or 0)
        form.addRow("Number of stories:", self.stories)
        self.system = _combo(SYSTEMS, stored.system)
        form.addRow("System (Table 7-4, Cm):", self.system)
        self.c0_kind = _combo(C0_KINDS, stored.c0_kind)
        form.addRow("Building (Table 7-5, C0):", self.c0_kind)
        self.site_class = QComboBox()
        self.site_class.addItems(["A", "B", "C", "D", "E", "F"])
        self.site_class.setCurrentText(stored.site_class)
        form.addRow("Site class:", self.site_class)
        self.near_field = QCheckBox("SX1 ≥ 0.6 g for BSE-2N (λ = 0.8 in Eq. 7-34)")
        self.near_field.setChecked(stored.near_field)
        form.addRow(self.near_field)
        layout.addLayout(form)
        compute = QPushButton("&Compute")
        compute.clicked.connect(self.compute)
        layout.addWidget(compute)
        self.message = MessageArea()
        layout.addWidget(self.message)
        body = QHBoxLayout()
        self.table = QTableView()
        body.addWidget(self.table, 1)
        self.plot = readable_plot()
        self.plot.setLabel("bottom", tr("Control displacement"))
        self.plot.setLabel("left", tr("Base shear"))
        self.plot.setMinimumSize(320, 240)
        body.addWidget(self.plot, 1)
        layout.addLayout(body, 1)
        self.tabs = QTabWidget()
        self.hinge_label = QLabel(
            "Hinges of steel beams and columns at δt (AISC 342-22 Tables C2.2 and C3.6):"
        )
        self.hinges = QTableView()
        steel = QWidget()
        steel_box = QVBoxLayout(steel)
        steel_box.addWidget(self.hinge_label)
        steel_box.addWidget(self.hinges, 1)
        self.tabs.addTab(self._concrete_page(stored.concrete_hinges), tr("Concrete hinges"))
        self.tabs.addTab(steel, tr("Steel hinges"))
        layout.addWidget(self.tabs, 1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _concrete_page(self, stored: ConcreteHingeSettings) -> QWidget:
        page = QWidget()
        box = QVBoxLayout(page)
        form = QFormLayout()
        self.rc_beams = _combo(BEAM_CONDITIONS, stored.beams)
        form.addRow("Beams (Table 4.2.2.2.2a):", self.rc_beams)
        self.rc_spliced = QCheckBox("Columns with inadequate development or splices")
        self.rc_spliced.setChecked(stored.columns_spliced)
        self.rc_ties = QCheckBox("Ties anchored in the core (135° hooks)")
        self.rc_ties.setChecked(stored.ties_anchored)
        self.rc_nominal = QCheckBox("Strengths are nominal: × 1.50 concrete, × 1.25 steel")
        self.rc_nominal.setChecked(stored.nominal_strengths)
        box.addLayout(form)
        ticks = QHBoxLayout()
        for tick in (self.rc_spliced, self.rc_ties, self.rc_nominal):
            ticks.addWidget(tick)
        ticks.addStretch(1)
        box.addLayout(ticks)
        self.concrete_label = QLabel(
            "Hinges of concrete beams and columns at δt (ACI 369.1-22 Tables 4.2.2.2.2a to c):"
        )
        box.addWidget(self.concrete_label)
        self.concrete_table = QTableView()
        box.addWidget(self.concrete_table, 1)
        return page

    @staticmethod
    def _optional(
        stored: float | None, default: float, text: str, *, auto_ok: bool
    ) -> tuple[QCheckBox, FloatField]:
        auto = QCheckBox(text)
        field = FloatField()
        field.setRange(1e-9, 1e15)
        field.setValue(stored if stored is not None else default)
        auto.setChecked(stored is None and auto_ok)
        field.setEnabled(not auto.isChecked())
        auto.toggled.connect(lambda checked: field.setEnabled(not checked))
        return auto, field

    @staticmethod
    def _row(auto: QCheckBox, field: FloatField) -> QWidget:
        row = QWidget()
        box = QHBoxLayout(row)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(field)
        box.addWidget(auto)
        return row

    def settings(self) -> NspSettings:
        return edited(
            self._stored,
            pushover_case_id=self.pushover.currentData(),
            target_spectrum_id=self.spectrum.currentData(),
            ti=None if self.ti_auto.isChecked() else self.ti.value(),
            weight=None if self.weight_auto.isChecked() else self.weight.value(),
            stories=self.stories.value() or None,
            system=self.system.currentData(),
            c0_kind=self.c0_kind.currentData(),
            site_class=self.site_class.currentText(),  # type: ignore[arg-type]
            near_field=self.near_field.isChecked(),
            concrete_hinges=ConcreteHingeSettings(
                nominal_strengths=self.rc_nominal.isChecked(),
                beams=self.rc_beams.currentData(),
                columns_spliced=self.rc_spliced.isChecked(),
                ties_anchored=self.rc_ties.isChecked(),
            ),
        )

    def compute(self) -> TargetDisplacement | None:
        """Eq. 7-29 with the choices on screen; None with the reason shown."""
        try:
            result = evaluate(self._project, self._results, self.settings())
        except (NspError, ValueError) as exc:
            self.message.show_message(str(exc), "error")
            return None
        self.outcome = result
        headers, rows = nsp_table(result)
        self.table.setModel(_table_model(headers, rows))
        self._draw(result)
        self._show_hinges(result)
        self._show_concrete(result)
        if result.notes:
            self.message.show_message(" ".join(result.notes), "warning")
        else:
            self.message.show_message(
                tr("Target displacement δt = {value}").format(value=format_number(result.delta_t)),
                "info",
            )
        return result

    def _show_hinges(self, result: TargetDisplacement) -> None:
        states = steel_hinges.at_target(
            self._project, self._results, self.pushover.currentData(), result.delta_t
        )
        self.hinge_states = states
        rows = steel_hinges.hinge_rows(states)
        self.hinges.setModel(_table_model(steel_hinges.HINGE_HEADERS, rows))
        counts = steel_hinges.summary(states)
        self.hinge_label.setText(
            tr(
                "Hinges of steel beams and columns at δt (AISC 342-22): {io} IO, {ls} LS, "
                "{cp} CP, {over} beyond CP"
            ).format(io=counts["IO"], ls=counts["LS"], cp=counts["CP"], over=counts[">CP"])
            if states
            else tr("No steel I-shaped beam or column to assess (AISC 342-22).")
        )

    def _show_concrete(self, result: TargetDisplacement) -> None:
        states = concrete_hinges.at_target(
            self._project, self._results, self.settings(), result.delta_t
        )
        self.concrete_states = states
        rows = concrete_hinges.hinge_rows(states)
        self.concrete_table.setModel(_table_model(concrete_hinges.HINGE_HEADERS, rows))
        counts = steel_hinges.summary(states)
        self.concrete_label.setText(
            tr(
                "Hinges of concrete beams and columns at δt (ACI 369.1-22): {io} IO, {ls} LS, "
                "{cp} CP, {over} beyond CP"
            ).format(io=counts["IO"], ls=counts["LS"], cp=counts["CP"], over=counts[">CP"])
            if states
            else tr("No concrete beam or column to assess (ACI 369.1-22).")
        )
        if self.hinge_states and not states:
            self.tabs.setCurrentIndex(1)

    def _draw(self, result: TargetDisplacement) -> None:
        curve = self._results.get(self.pushover.currentData())
        self.plot.clear()
        if isinstance(curve, PushoverResults):
            d = np.abs(np.asarray(curve.control_disp))
            v = np.abs(np.asarray(curve.base_shear))
            self.plot.plot(d, v, pen=pg.mkPen(width=2))
        points = np.array(result.curve.points())
        self.plot.plot(
            points[:, 0], points[:, 1], pen=pg.mkPen("r", width=1, style=Qt.PenStyle.DashLine)
        )
        self.plot.addItem(pg.InfiniteLine(result.delta_t, angle=90, pen=pg.mkPen("g")))
