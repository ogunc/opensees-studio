"""The Roof beams tab of Design → Concrete Tank Reinforcement (ACI 350-20)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFormLayout,
    QLabel,
    QSpinBox,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import Project
from opensees_studio.core.number_format import format_number, shown_number
from opensees_studio.services.tank_beam_design import (
    BeamReport,
    BeamRow,
    BeamSettings,
    tank_beam_design,
)
from opensees_studio.views.dialogs.parametric_wizard import number_field
from opensees_studio.views.i18n import tr
from opensees_studio.views.table_copy import table_item

_HEADERS = (
    "Beam line",
    "Section",
    "Bottom steel [mm²]",
    "Bottom bars",
    "Bottom governs",
    "Top steel [mm²]",
    "Top bars",
    "Top governs",
    "Largest Vu [kN]",
    "Stirrup spacing [mm]",
    "Problems",
)
_GOVERNS = {
    "strength": "Strength",
    "durability": "Durability",
    "minimum": "Minimum",
    "-": "-",
}
_FAIL = QColor("#f8d7da")


class TankBeamTab(QWidget):
    """Bars and stirrups of every roof beam line; f'c, fy and the exposure come from the
    dialog (``common``)."""

    def __init__(
        self,
        project: Project,
        case_results: Mapping[int, Any],
        common: Callable[[], tuple[float, float, str]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._results = case_results
        self._common = common
        layout = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Bars and stirrups of the roof beams (ACI 350-20): bottom bars for the "
                "sagging moment, top bars for the hogging one, each half of the axial "
                "tension; strength and durability as for the shells, at least the minimum of "
                "10.5.1. Stirrups for Vs ≥ Sd (Vu - φVc)/φ (11.1.1, R9.2.6.4), at least "
                "Eq. (11-13), spaced no more than d/2 and 12 in. (11.4.5). Covers of "
                "12.7.1(b): 2 in. to the stirrups, 2-1/2 in. to the bars."
            )
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QFormLayout()
        self.fyt = number_field(420.0, minimum=200.0, maximum=700.0, step=10.0, suffix="MPa")
        self.bar = number_field(20.0, minimum=8.0, maximum=60.0, step=1.0, suffix="mm")
        self.stirrup = number_field(10.0, minimum=6.0, maximum=25.0, step=1.0, suffix="mm")
        self.legs = QSpinBox()
        self.legs.setRange(1, 8)
        self.legs.setValue(2)
        form.addRow(tr("Stirrup fyt"), self.fyt)
        form.addRow(tr("Main bar diameter"), self.bar)
        form.addRow(tr("Stirrup diameter"), self.stirrup)
        form.addRow(tr("Stirrup legs"), self.legs)
        layout.addLayout(form)
        self.table = QTableWidget(0, len(_HEADERS))
        self.table.setHorizontalHeaderLabels([tr(h) for h in _HEADERS])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table, 1)
        self.notes = QLabel()
        self.notes.setWordWrap(True)
        layout.addWidget(self.notes)
        for box in (self.fyt, self.bar, self.stirrup):
            box.valueChanged.connect(self.design)
        self.legs.valueChanged.connect(self.design)
        self._report = BeamReport()

    def settings(self) -> BeamSettings:
        fc, fy, exposure = self._common()
        return BeamSettings(
            fc=fc,
            fy=fy,
            fyt=self.fyt.value() * 1e6,
            bar_diameter=self.bar.value() / 1000.0,
            stirrup_diameter=self.stirrup.value() / 1000.0,
            legs=self.legs.value(),
            exposure=exposure,  # type: ignore[arg-type]
        )

    def report(self) -> BeamReport:
        return self._report

    def design(self, *_args: object) -> None:
        settings = self.settings()
        self._report = tank_beam_design(self._project, self._results, settings)
        rows = self._report.rows
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, text in enumerate(self._values(row, settings)):
                item = table_item(text)
                if c in (2, 3, 5, 6, 8, 9):
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                if not row.ok:
                    item.setBackground(_FAIL)
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()
        self.notes.setText("\n".join(tr(n) for n in self._report.notes))

    def _values(self, row: BeamRow, settings: BeamSettings) -> tuple[str, ...]:
        across = "Y" if row.axis == "X" else "X"
        db = settings.bar_diameter
        bars = tr("{n} Ø{d} mm")
        mm = format_number(db * 1000.0)
        return (
            tr("{axis} beam at {across} = {at} m").format(
                axis=row.axis, across=across, at=format_number(row.position)
            ),
            row.section,
            shown_number(row.bottom * 1e6),
            bars.format(n=row.bars(row.bottom, db), d=mm),
            tr(_GOVERNS.get(row.bottom_governs, row.bottom_governs)),
            shown_number(row.top * 1e6),
            bars.format(n=row.bars(row.top, db), d=mm),
            tr(_GOVERNS.get(row.top_governs, row.top_governs)),
            shown_number(row.shear / 1000.0),
            shown_number(row.stirrup_spacing * 1000.0),
            "; ".join(row.errors),
        )


__all__ = ["TankBeamTab"]
