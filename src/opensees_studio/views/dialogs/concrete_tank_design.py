"""Design → Concrete Tank Reinforcement (ACI 350-20): the steel of each wall and slab face.

The fields (concrete, steel, bars, exposure, movement joints) on top, the
governing face of every section, face and direction below; the design follows
every field. Everything it computes is
:func:`opensees_studio.services.concrete_tank_design.tank_reinforcement`.
Units are SI whatever the project's: MPa, mm, m, mm²/m.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import Project
from opensees_studio.core.design.aci350 import INCH
from opensees_studio.core.labels import label_of
from opensees_studio.core.number_format import format_number, shown_number
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.services.concrete_tank_design import (
    TankDesignReport,
    TankDesignSettings,
    default_fc,
    tank_reinforcement,
)
from opensees_studio.services.tank_beam_design import has_beams
from opensees_studio.services.tank_soil import SoilReport, soil_pressures
from opensees_studio.views.dialogs.parametric_wizard import number_field
from opensees_studio.views.dialogs.tank_beam_tab import TankBeamTab
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import table_item

_HEADERS = (
    "Section",
    "Face",
    "Bars",
    "Required [mm²/m]",
    "Provided [mm²/m]",
    "Ratio",
    "Governs",
    "Element",
    "Combination",
)

_SOIL_HEADERS = (
    "Combination",
    "Service",
    "Largest pressure [kPa]",
    "Element",
    "Lifted area [m²]",
    "Lifted [%]",
)

_FACES = {"outer": "Outer", "inner": "Inner", "top": "Top", "bottom": "Bottom"}
_DIRECTIONS = {
    "vertical": "Vertical",
    "horizontal": "Horizontal",
    "along X": "Along X",
    "along Y": "Along Y",
    "along Z": "Along Z",
}
_GOVERNS = {"strength": "Strength", "durability": "Durability", "minimum": "Minimum"}

_FAIL = QColor("#f8d7da")


class ConcreteTankDesignDialog(FittedDialog):
    """Designs the walls and slabs of a concrete tank over the results in memory."""

    def __init__(
        self, project: Project, case_results: Mapping[int, Any], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Concrete Tank Reinforcement (ACI 350-20)"))
        self.resize(1000, 640)
        self._project = project
        self._results = case_results
        self.select_failing_requested = False

        layout = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Steel of each face of the walls and slabs, per direction: the largest of "
                "strength (factored combinations, φ = 0.90), durability (service "
                "combinations, fs,max of 10.6.4 and 9.2.6, as R9.2.6) and the shrinkage and "
                "temperature minimum of Table 12.13.2.1, half on each face. A combination "
                "whose factors are all 1 is a service one."
            )
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        fc = default_fc(project)
        self.fc = number_field(
            (fc or 28e6) / 1e6, minimum=10.0, maximum=120.0, step=1.0, suffix="MPa"
        )
        self.fy = number_field(420.0, minimum=200.0, maximum=700.0, step=10.0, suffix="MPa")
        self.cover = number_field(
            2.0 * INCH * 1000.0, minimum=10.0, maximum=200.0, step=5.0, suffix="mm"
        )
        self.bar = number_field(16.0, minimum=6.0, maximum=60.0, step=1.0, suffix="mm")
        self.spacing = number_field(200.0, minimum=50.0, maximum=600.0, step=25.0, suffix="mm")
        self.exposure = QComboBox()
        self.exposure.addItem(tr("Normal (pH > 5, sulfates ≤ 1000 ppm)"), "normal")
        self.exposure.addItem(tr("Severe"), "severe")
        self.two_way = QCheckBox(tr("Two-way action (10.6.2: aspect ratio ≤ 2)"))
        self.joints = number_field(
            self._longest_side(), minimum=0.0, maximum=1000.0, step=1.0, suffix="m"
        )
        form.addRow(tr("f'c"), self.fc)
        form.addRow(tr("fy"), self.fy)
        form.addRow(tr("Concrete cover"), self.cover)
        form.addRow(tr("Bar diameter"), self.bar)
        form.addRow(tr("Bar spacing"), self.spacing)
        form.addRow(tr("Exposure"), self.exposure)
        form.addRow("", self.two_way)
        form.addRow(tr("Distance between movement joints"), self.joints)
        self.qa = number_field(0.0, minimum=0.0, maximum=1e5, step=10.0, suffix="kPa")
        self.qa.setToolTip(
            tr(
                "Allowable bearing pressure of the soil, for the service combinations of the "
                "Soil under the slab tab; 0 does not compare."
            )
        )
        form.addRow(tr("Allowable bearing qa"), self.qa)
        layout.addLayout(form)

        self.summary = QLabel()
        layout.addWidget(self.summary)
        self.table = QTableWidget(0, len(_HEADERS))
        self.table.setHorizontalHeaderLabels([tr(h) for h in _HEADERS])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.soil_table = QTableWidget(0, len(_SOIL_HEADERS))
        self.soil_table.setHorizontalHeaderLabels([tr(h) for h in _SOIL_HEADERS])
        self.soil_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.table, tr("Reinforcement"))
        self.tabs.addTab(self.soil_table, tr("Soil under the slab"))
        self.beams: TankBeamTab | None = None
        if has_beams(project):
            self.beams = TankBeamTab(project, case_results, self._beam_common)
            self.tabs.addTab(self.beams, tr("Roof beams"))
        layout.addWidget(self.tabs, 1)
        self.notes = QLabel()
        self.notes.setWordWrap(True)
        layout.addWidget(self.notes)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.select_failing = QPushButton(tr("Select Failing Shells"))
        buttons.addButton(self.select_failing, QDialogButtonBox.ButtonRole.ActionRole)
        self.select_failing.clicked.connect(self._on_select_failing)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        for box in (self.fc, self.fy, self.cover, self.bar, self.spacing, self.joints):
            box.valueChanged.connect(self._design)
        self.qa.valueChanged.connect(self._check_soil)
        self.exposure.currentIndexChanged.connect(self._design)
        self.two_way.toggled.connect(self._design)
        self._report = TankDesignReport()
        self._soil = SoilReport()
        self._design()
        self._check_soil()

    def _longest_side(self) -> float:
        xs = [n.coords[0] for n in self._project.nodes]
        ys = [n.coords[1] for n in self._project.nodes]
        if not xs:
            return 0.0
        to_m = length_scale(self._project.meta.units, UnitSystem.SI_M_N)
        return float(max(max(xs) - min(xs), max(ys) - min(ys)) * to_m)

    def settings(self) -> TankDesignSettings:
        return TankDesignSettings(
            fc=self.fc.value() * 1e6,
            fy=self.fy.value() * 1e6,
            cover=self.cover.value() / 1000.0,
            bar_diameter=self.bar.value() / 1000.0,
            spacing=self.spacing.value() / 1000.0,
            exposure=self.exposure.currentData(),
            two_way=self.two_way.isChecked(),
            joint_spacing=self.joints.value(),
        )

    def report(self) -> TankDesignReport:
        return self._report

    def _beam_common(self) -> tuple[float, float, str]:
        return (self.fc.value() * 1e6, self.fy.value() * 1e6, self.exposure.currentData())

    def soil_report(self) -> SoilReport:
        return self._soil

    def _check_soil(self) -> None:
        self._soil = soil_pressures(self._project, self._results, self.qa.value() or None)
        soil = self._soil
        self.soil_table.setRowCount(len(soil.rows))
        for r, row in enumerate(soil.rows):
            values = (
                row.combination,
                tr("Yes") if row.service else tr("No"),
                shown_number(row.max_pressure),
                label_of(self._project, "element", row.element_id),
                shown_number(row.lifted_area),
                shown_number(100.0 * row.lifted_fraction),
            )
            bad = soil.exceeds(row) or row.lifted_area > 0.0
            for c, text in enumerate(values):
                item = table_item(text)
                if c in (2, 4, 5):
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                if bad:
                    item.setBackground(_FAIL)
                self.soil_table.setItem(r, c, item)
        self.soil_table.resizeColumnsToContents()
        self._show_notes()

    def _show_notes(self) -> None:
        notes = [*self._report.notes, *getattr(self, "_soil", SoilReport()).notes]
        self.notes.setText("\n".join(tr(n) for n in notes))

    def failing_elements(self) -> set[int]:
        return {f.element_id for f in self._report.failing}

    def _on_select_failing(self) -> None:
        self.select_failing_requested = True
        self.accept()

    def _design(self) -> None:
        self._report = tank_reinforcement(self._project, self._results, self.settings())
        self._fill()
        if getattr(self, "beams", None) is not None:
            self.beams.design()  # type: ignore[union-attr]

    def _fill(self) -> None:
        report = self._report
        shells = {f.element_id for f in report.faces}
        self.summary.setText(
            tr("{n} shells designed, {failing} need more steel, largest ratio {ratio}.").format(
                n=len(shells),
                failing=len(self.failing_elements()),
                ratio=format_number(report.max_ratio),
            )
        )
        self._show_notes()
        self.select_failing.setEnabled(bool(report.failing))
        mm2 = 1e6
        self.table.setRowCount(len(report.rows))
        for r, row in enumerate(report.rows):
            worst = row.worst
            face = _FACES.get(row.face)
            values = (
                row.section,
                tr(face) if face else row.face,
                tr(_DIRECTIONS.get(row.direction, row.direction)),
                shown_number(worst.required * mm2),
                shown_number(worst.provided * mm2),
                shown_number(worst.ratio),
                tr(_GOVERNS.get(worst.governs, worst.governs)),
                label_of(self._project, "element", worst.element_id),
                worst.combination,
            )
            for c, text in enumerate(values):
                item = table_item(text)
                if 3 <= c <= 5:
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                if not worst.ok:
                    item.setBackground(_FAIL)
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()


__all__ = ["ConcreteTankDesignDialog"]
