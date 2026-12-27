"""Design → Concrete Frame Check (ACI 318): settings, a run, and the member table.

The window reads the case results the session has and runs nothing itself; the
check is :func:`services.concrete_design.concrete_frame_check`. OK stores the
settings with the project (one undoable command, by the window).
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.units import UnitSystem, labels_for, length_scale, stress_scale
from opensees_studio.services.concrete_design import ConcreteReport
from opensees_studio.services.design_cache import concrete_frame_report
from opensees_studio.views.column_fit import fit_to_contents
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog, MessageArea
from opensees_studio.views.table_copy import enable_full_copy, rounded, table_item

COLUMNS = ("Member", "Section", "Ratio", "Governing check", "ACI 318-19", "Load set", "Station")


def frame_system_combo(current: str) -> QComboBox:
    """Ordinary, or special moment frame (the Chapter 18 rules designed and checked too)."""
    combo = QComboBox()
    combo.addItem(tr("Ordinary (Chapters 9, 10, 22)"), "ordinary")
    combo.addItem(tr("Special moment frame (Chapter 18)"), "special")
    combo.setCurrentIndex(max(0, combo.findData(current)))
    return combo


def torsion_combo(current: str) -> QComboBox:
    """Whether the torsion of the analysis is designed whole or may drop to φTcr."""
    combo = QComboBox()
    combo.addItem(tr("Equilibrium: the whole Tu (22.7.3.1)"), "equilibrium")
    combo.addItem(tr("Compatibility: Tu up to φTcr (22.7.3.2)"), "compatibility")
    combo.setCurrentIndex(max(0, combo.findData(current)))
    combo.setToolTip(
        "Compatibility torsion comes from the member twisting with the floor it holds: after "
        "cracking it sheds to the rest of the structure. Torsion the structure needs to stand "
        "(a canopy hanging from one beam) is equilibrium torsion."
    )
    return combo


def slenderness_combo(current: str) -> QComboBox:
    """Whether the columns get their second-order moments."""
    combo = QComboBox()
    combo.addItem(tr("Magnify the column moments (6.6.4)"), "magnified")
    combo.addItem(tr("Neglect"), "neglected")
    combo.setCurrentIndex(max(0, combo.findData(current)))
    combo.setToolTip(
        "Magnified: the loads that sway a storey by 1 / (1 - Q), and each slender column along "
        "its length. Cases with P-Delta already carry the sway."
    )
    return combo


class ConcreteDesignDialog(FittedDialog):
    """Stirrups, λ and the transverse type; Check fills the table."""

    def __init__(
        self, project: Any, results: dict[int, Any], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        stored_code = ((project.design or DesignSettings()).concrete or ConcreteDesign()).code
        self.setWindowTitle(tr("Concrete Frame Check ({code})").format(code=stored_code))
        self.setProperty(TOPIC_PROPERTY, "design.concrete_check")
        self._project = project
        self._results = results
        self._report: ConcreteReport | None = None
        self.show_ratios_requested = False
        units = project.meta.units
        labels = labels_for(units)
        mm = length_scale(UnitSystem.SI_MM_N, units)
        mpa = stress_scale(UnitSystem.SI_MM_N, units)
        stored = (project.design or DesignSettings()).concrete or ConcreteDesign()
        self._stored = stored
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Every frame member whose section is a fibre section of concrete and bars (or the "
            "elastic twin the Concrete Section Wizard made) is checked at 25 stations over the "
            "load sets of Design → Steel Frame Check: axial force and bending by strain "
            "compatibility, biaxial bending, shear, torsion, slenderness, minimum steel and "
            "the tension-controlled limit of beams."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QFormLayout()
        self._code = QComboBox()
        self._code.addItems(["ACI 318-19", "ACI 318-25"])
        self._code.setCurrentText(stored.code)
        self._code.setToolTip(
            "Edition of ACI 318 for all the concrete design of the project. 318-25 lowers φ of "
            "members with axial force below the balanced point, and asks for wider beams in a "
            "special moment frame."
        )
        form.addRow("Edition:", self._code)
        self._av = self._field(stored.stirrup_area or 157.0 * mm * mm)
        form.addRow(f"Stirrup legs area Av [{labels.length}²]:", self._av)
        self._s = self._field(stored.stirrup_spacing or 150.0 * mm)
        form.addRow(f"Stirrup spacing s [{labels.length}]:", self._s)
        self._fyt = self._field(stored.fyt or 420.0 * mpa)
        form.addRow(f"Stirrup yield fyt [{labels.stress}]:", self._fyt)
        self._lam = self._field(stored.lam)
        self._lam.setRange(0.5, 1.0)
        form.addRow("Lightweight factor λ:", self._lam)
        self._transverse = QComboBox()
        self._transverse.addItem(tr("Tied (φ = 0.65)"), "tied")
        self._transverse.addItem(tr("Spiral (φ = 0.75)"), "spiral")
        self._transverse.setCurrentIndex(max(0, self._transverse.findData(stored.transverse)))
        form.addRow("Transverse reinforcement:", self._transverse)
        self._system = frame_system_combo(stored.frame_system)
        form.addRow("Frame system:", self._system)
        self._torsion = torsion_combo(stored.torsion)
        form.addRow("Torsion:", self._torsion)
        self._slenderness = slenderness_combo(stored.slenderness)
        form.addRow("Slenderness:", self._slenderness)
        self._sustained = self._field(stored.sustained_ratio)
        self._sustained.setRange(0.0, 1.0)
        self._sustained.setToolTip(
            "Sustained over total factored axial force: it lowers the stiffness of a slender "
            "column. 0.6 is the value ACI 318 suggests (R6.6.4.4.4)."
        )
        form.addRow("Sustained load ratio βdns:", self._sustained)
        layout.addLayout(form)
        self._shown = {id(f): f.value() for f in (self._av, self._s, self._fyt)}
        run = QPushButton("Check")
        run.clicked.connect(self.run)
        layout.addWidget(run)
        self._table = QTableWidget(0, len(COLUMNS))
        self._table.setHorizontalHeaderLabels(
            [stored.code if name == "ACI 318-19" else name for name in COLUMNS]
        )
        # Each column as wide as its title and values, the last one taking what is left;
        # a table wider than the dialog scrolls sideways. Seven equal columns cut the
        # titles ("verning che"), and a stretched governing check its sentences.
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self._table.setMinimumHeight(200)
        layout.addWidget(self._table)
        self._message = MessageArea()
        layout.addWidget(self._message)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._ratios = QPushButton("Show ratios on model")
        self._ratios.setEnabled(False)
        self._ratios.clicked.connect(self._show_ratios)
        buttons.addButton(self._ratios, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @staticmethod
    def _field(value: float) -> FloatField:
        field = FloatField()
        field.setRange(1e-12, 1e18)
        field.setValue(value)
        return field

    def settings(self) -> DesignSettings:
        base = self._project.design or DesignSettings()

        def kept(field: FloatField, stored: float | None) -> float | None:
            # A value left unset keeps meaning "the default in the project's units",
            # so an OK without an edit stores nothing new.
            unchanged = field.value() == self._shown[id(field)]
            return None if stored is None and unchanged else field.value()

        # What other windows keep here (bars, walls, coupling beams, piles) stays.
        concrete = (base.concrete or ConcreteDesign()).model_copy(
            update={
                "code": "ACI 318-25" if self._code.currentText() == "ACI 318-25" else "ACI 318-19",
                "stirrup_area": kept(self._av, self._stored.stirrup_area),
                "stirrup_spacing": kept(self._s, self._stored.stirrup_spacing),
                "fyt": kept(self._fyt, self._stored.fyt),
                "lam": self._lam.value(),
                "transverse": self._transverse.currentData(),
                "frame_system": self._system.currentData(),
                "torsion": self._torsion.currentData(),
                "slenderness": self._slenderness.currentData(),
                "sustained_ratio": self._sustained.value(),
            }
        )
        if base.concrete is None and concrete == ConcreteDesign():
            return base
        return base.model_copy(update={"concrete": concrete})

    def report(self) -> ConcreteReport | None:
        return self._report

    def run(self) -> None:
        settings = self.settings()
        self._report = report = concrete_frame_report(self._project, self._results, settings)
        designed = [m for m in report.members if m.status != "not designed"]
        self._table.setRowCount(len(report.members))
        enable_full_copy(self._table)
        for row, member in enumerate(sorted(report.members, key=lambda m: -m.ratio)):
            cells = (
                str(member.element_id),
                member.section,
                rounded("{:.3f}", member.ratio) if member.status != "not designed" else "—",
                member.check or "; ".join(member.notes),
                member.clause,
                member.load_set,
                rounded("{:.2f}", member.station),
            )
            for column, text in enumerate(cells):
                self._table.setItem(row, column, table_item(text))
        fit_to_contents(self._table, stretch_last=True)
        level = "error" if report.failing else "info" if designed else "warning"
        self._message.show_message(" ".join([report.summary(), *report.notes]), level)
        self._ratios.setEnabled(bool(designed))

    def _show_ratios(self) -> None:
        self.show_ratios_requested = True
        self.accept()
