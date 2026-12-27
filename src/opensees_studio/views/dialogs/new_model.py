"""File → New Model: pick the units and a template, as SAP2000's New Model does.

Blank, Grid Only, Beam, 2D Truss, 2D Frame, 3D Frame, Warehouse and Building.
The Beam and 3D Frame ask their numbers here; the others open their wizard
after the model is created, so this dialog only collects the choice.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.soil_block import SoilBlockSpec
from opensees_studio.core.templates import TEMPLATES
from opensees_studio.core.units import UnitSystem, labels_for, unit_system_label
from opensees_studio.core.unverified import MODULES
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.unverified_mark import add_mark

#: What each template does after the model is created.
_HINTS = {
    "blank": "An empty 3D model (ndm 3, ndf 6) with the Dead load case.",
    "grid": "An empty 3D model, then the Grid Wizard to lay out its grid lines.",
    "beam": "A continuous 2D beam: equal spans on a pin and rollers, with its grid.",
    "truss2d": "A 2D truss model (two translations per joint), then the Truss Wizard.",
    "frame2d": "A 2D frame model, then the Portal Frame Wizard and its grid.",
    "frame3d": "A 3D frame: fixed column bases and beams both ways on every floor.",
    "warehouse": (
        "A 3D model, then the Warehouse Wizard: portal frames, purlins, girts, bracing, "
        "roof loads and the combinations of a design code."
    ),
    "building": (
        "A 3D model, then the Building Wizard: a multi-storey frame with its storeys, "
        "rigid diaphragms, floor loads, the earthquake and the combinations of a design code."
    ),
    "soil": (
        "A block of soil of brick elements (ndm 3, ndf 3) on a fixed base, its sides on "
        "rollers and its own weight as a body force; 0 elements along Y gives a 2D "
        "plane-strain mesh."
    ),
}


def _count(value: int, maximum: int = 100) -> QSpinBox:
    box = QSpinBox()
    box.setRange(1, maximum)
    box.setValue(value)
    return box


def _length(value: float) -> FloatField:
    field = FloatField()
    field.setRange(1e-9, 1e9)
    field.setValue(value)
    return field


class NewModelDialog(FittedDialog):
    """Units, template and, for the Beam and 3D Frame, their numbers."""

    def __init__(self, units: UnitSystem = UnitSystem.SI_M_N, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("New Model")
        root = QVBoxLayout(self)

        form = QFormLayout()
        self.units_combo = QComboBox()
        systems = list(UnitSystem.__members__.values())
        for system in systems:
            self.units_combo.addItem(unit_system_label(system), system)
        self.units_combo.setCurrentIndex(systems.index(units))
        form.addRow("Units:", self.units_combo)
        root.addLayout(form)

        templates = QGroupBox("Template")
        layout = QVBoxLayout(templates)
        self.template_list = QListWidget()
        for key, name in TEMPLATES.items():
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setToolTip(_HINTS[key])
            self.template_list.addItem(item)
        self.template_list.setCurrentRow(0)
        layout.addWidget(self.template_list)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        root.addWidget(templates)

        self.pages = QStackedWidget()
        self.pages.addWidget(QWidget())  # nothing to ask
        beam = QWidget()
        beam_form = QFormLayout(beam)
        self.beam_spans = _count(3)
        self.beam_span = _length(6.0)
        beam_form.addRow("Number of spans:", self.beam_spans)
        self._beam_span_label = QLabel()
        beam_form.addRow(self._beam_span_label, self.beam_span)
        self.pages.addWidget(beam)
        frame = QWidget()
        frame_form = QFormLayout(frame)
        self.bays_x = _count(3)
        self.bays_y = _count(2)
        self.storeys = _count(3)
        self.spacing_x = _length(6.0)
        self.spacing_y = _length(6.0)
        self.storey_height = _length(3.0)
        self._frame_labels = [QLabel(), QLabel(), QLabel()]
        frame_form.addRow("Bays along X:", self.bays_x)
        frame_form.addRow("Bays along Y:", self.bays_y)
        frame_form.addRow("Storeys:", self.storeys)
        frame_form.addRow(self._frame_labels[0], self.spacing_x)
        frame_form.addRow(self._frame_labels[1], self.spacing_y)
        frame_form.addRow(self._frame_labels[2], self.storey_height)
        self.pages.addWidget(frame)
        soil = QWidget()
        soil_form = QFormLayout(soil)
        self.soil_nx = _count(10)
        self.soil_ny = _count(10)
        self.soil_ny.setMinimum(0)
        self.soil_nz = _count(5)
        self.soil_lx = _length(20.0)
        self.soil_ly = _length(20.0)
        self.soil_depth = _length(10.0)
        self.soil_variant = QComboBox()
        for name in ("stdBrick", "bbarBrick", "SSPbrick"):
            self.soil_variant.addItem(name, name)
        self.soil_sides = QComboBox()
        self.soil_sides.addItem(tr("Rollers"), "rollers")
        self.soil_sides.addItem(tr("Free"), "free")
        self._soil_labels = [QLabel(), QLabel(), QLabel()]
        soil_form.addRow("Elements along X:", self.soil_nx)
        soil_form.addRow("Elements along Y:", self.soil_ny)
        soil_form.addRow("Elements in depth:", self.soil_nz)
        soil_form.addRow(self._soil_labels[0], self.soil_lx)
        soil_form.addRow(self._soil_labels[1], self.soil_ly)
        soil_form.addRow(self._soil_labels[2], self.soil_depth)
        soil_form.addRow("Brick:", self.soil_variant)
        soil_form.addRow("Sides:", self.soil_sides)
        add_mark(soil, tuple(m for m in MODULES if m.key == "solids"))
        self.pages.addWidget(soil)
        root.addWidget(self.pages)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.template_list.currentRowChanged.connect(self._on_template)
        self.template_list.itemDoubleClicked.connect(lambda _item: self.accept())
        self.units_combo.currentIndexChanged.connect(self._on_units)
        self._on_template()
        self._on_units()

    def _on_template(self, _row: int = 0) -> None:
        key = self.template()
        self.hint.setText(_HINTS[key])
        self.pages.setCurrentIndex({"beam": 1, "frame3d": 2, "soil": 3}.get(key, 0))

    def _on_units(self, _index: int = 0) -> None:
        unit = labels_for(self.units()).length
        self._beam_span_label.setText(f"Span length ({unit}):")
        for label, text in zip(
            self._frame_labels, ("Bay width X", "Bay width Y", "Storey height"), strict=True
        ):
            label.setText(f"{text} ({unit}):")
        for label, text in zip(self._soil_labels, ("Length X", "Length Y", "Depth"), strict=True):
            label.setText(f"{text} ({unit}):")

    # ── answers ──────────────────────────────────────────────────────
    def template(self) -> str:
        item = self.template_list.currentItem()
        return "blank" if item is None else str(item.data(Qt.ItemDataRole.UserRole))

    def select_template(self, key: str) -> None:
        self.template_list.setCurrentRow(list(TEMPLATES).index(key))

    def units(self) -> UnitSystem:
        return UnitSystem(self.units_combo.currentData())

    def beam_numbers(self) -> tuple[int, float]:
        return self.beam_spans.value(), self.beam_span.value()

    def frame_numbers(self) -> tuple[int, int, int, float, float, float]:
        return (
            self.bays_x.value(),
            self.bays_y.value(),
            self.storeys.value(),
            self.spacing_x.value(),
            self.spacing_y.value(),
            self.storey_height.value(),
        )

    def soil_spec(self) -> SoilBlockSpec:
        return SoilBlockSpec(
            length_x=self.soil_lx.value(),
            length_y=self.soil_ly.value(),
            depth=self.soil_depth.value(),
            nx=self.soil_nx.value(),
            ny=self.soil_ny.value(),
            nz=self.soil_nz.value(),
            variant=str(self.soil_variant.currentData()),
            sides=str(self.soil_sides.currentData()),
        )
