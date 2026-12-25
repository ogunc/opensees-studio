"""Define → Ribbed Slab Wizard: ribbed, waffle and joist-and-block slabs as a shell section.

The numbers are in :mod:`core.ribbed_slab`; this dialog collects the geometry and
the concrete in the project's units, draws two ribs, lists the stiffness each way
and says whether the slab is within the limits of joist construction. OK hands
back the materials, the section, the solid section of the same depth and the ribs
to remember; the controller adds them in one undo step.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.design.slab_model import RibbedSlab
from opensees_studio.core.number_format import format_number, shown_number
from opensees_studio.core.ribbed_slab import (
    RibbedMaterial,
    build_ribbed_model,
    joist_limits,
    solid_section,
)
from opensees_studio.core.sections.geometry import PolygonRegion
from opensees_studio.core.steel_deck import DeckModel, mm_in_units
from opensees_studio.core.units import UnitSystem, gravity, labels_for, stress_scale
from opensees_studio.views.dialogs.section_preview import SectionPreview
from opensees_studio.views.dialogs.steel_deck import DEFAULT_CONCRETE, _elastic_materials
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog, MessageArea, scroll_area

#: What each kind starts with, mm: topping, rib depth, rib width bottom and top, spacing.
DEFAULTS_MM = {
    "one_way": (60.0, 250.0, 120.0, 120.0, 700.0),
    "waffle": (75.0, 300.0, 125.0, 175.0, 750.0),
    "joist_block": (50.0, 200.0, 120.0, 120.0, 600.0),
}
#: Mean unit weight of hollow concrete blocks over the space they fill, N/m³.
BLOCK_WEIGHT = 8000.0


class RibbedSlabDialog(FittedDialog):
    """Geometry, concrete, a drawing, the stiffness each way and the code's limits."""

    def __init__(self, project: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Ribbed Slab Wizard")
        self.resize(1200, 700)
        self._project = project
        self._units: UnitSystem = project.meta.units
        self._result: DeckModel | None = None
        self._loading = True
        self._build_ui()
        self._on_kind()

    # ── building ────────────────────────────────────────────────────
    def _float(self) -> FloatField:
        field = FloatField()
        field.setRange(0.0, 1e15)
        field.valueChanged.connect(self.refresh)
        return field

    def _build_ui(self) -> None:
        labels = labels_for(self._units)
        length = labels.length
        root = QHBoxLayout(self)
        left = QWidget()
        column = QVBoxLayout(left)

        box = QGroupBox("Slab")
        form = QFormLayout(box)
        self.kind = QComboBox()
        for text, data in (
            (tr("Ribbed, one way"), "one_way"),
            (tr("Waffle, ribs both ways"), "waffle"),
            (tr("Joist and block"), "joist_block"),
        ):
            self.kind.addItem(text, data)
        self.kind.currentIndexChanged.connect(self._on_kind)
        form.addRow("Type:", self.kind)
        self.topping = self._float()
        form.addRow(f"{tr('Topping thickness')} [{length}]:", self.topping)
        self.rib_depth = self._float()
        form.addRow(f"{tr('Rib depth below the topping')} [{length}]:", self.rib_depth)
        self.rib_width = self._float()
        form.addRow(f"{tr('Rib width, bottom')} [{length}]:", self.rib_width)
        self.rib_width_top = self._float()
        form.addRow(f"{tr('Rib width, under the topping')} [{length}]:", self.rib_width_top)
        self.spacing = self._float()
        form.addRow(f"{tr('Rib spacing, centre to centre')} [{length}]:", self.spacing)
        self.rib_width_2 = self._float()
        form.addRow(f"{tr('Rib width of the other direction')} [{length}]:", self.rib_width_2)
        self.spacing_2 = self._float()
        form.addRow(f"{tr('Rib spacing of the other direction')} [{length}]:", self.spacing_2)
        self.along = QComboBox()
        self.along.addItem(tr("Local 1 (first edge of each shell)"), "x")
        self.along.addItem(tr("Local 2"), "y")
        self.along.currentIndexChanged.connect(self.refresh)
        form.addRow("Ribs run along:", self.along)
        column.addWidget(box)

        box = QGroupBox("Materials")
        form = QFormLayout(box)
        self.concrete = QComboBox()
        for k, (label, material) in enumerate(_elastic_materials(self._project)):
            self.concrete.addItem(label, material)
            if material.name == DEFAULT_CONCRETE:
                self.concrete.setCurrentIndex(k)
        self.concrete.currentIndexChanged.connect(self.refresh)
        form.addRow("Concrete:", self.concrete)
        self.filler = self._float()
        self.filler.setToolTip(
            "Mean weight of the blocks or formers that stay in the slab, over the whole space "
            "they fill. Zero when the forms are removed."
        )
        form.addRow(f"{tr('Filler unit weight')} [{labels.force}/{length}³]:", self.filler)
        self.structural = QCheckBox(tr("Blocks of concrete or clay as strong as the joists"))
        self.structural.setToolTip(
            "ACI 318-19 8.8.2 and 9.8.2: with structural fillers the topping can be thinner."
        )
        self.structural.toggled.connect(self.refresh)
        form.addRow(self.structural)
        column.addWidget(box)

        box = QGroupBox("Add to the project")
        form = QFormLayout(box)
        self.name = QLineEdit()
        self.name.setPlaceholderText(tr("from the type and the depth"))
        self.name.textChanged.connect(self.refresh)
        form.addRow("Section name:", self.name)
        self.solid = QCheckBox(tr("Also a solid section of the same depth, for the column heads"))
        self.solid.setChecked(True)
        self.solid.toggled.connect(self.refresh)
        form.addRow(self.solid)
        column.addWidget(box)
        column.addStretch(1)
        # Translated above, not when shown: the column takes its width from these texts.
        root.addWidget(scroll_area(left, vertical_only=True), 2)

        right = QVBoxLayout()
        self.preview = SectionPreview()
        self.preview.setLabel("bottom", tr("across the ribs"))
        self.preview.setLabel("left", "")
        right.addWidget(self.preview, 1)
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        right.addWidget(self.summary)
        self.message = MessageArea()
        right.addWidget(self.message)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        right.addWidget(self.buttons)
        root.addLayout(right, 3)

    def _on_kind(self) -> None:
        """Start from the usual dimensions of the kind."""
        self._loading = True
        kind = self.kind.currentData()
        fields = (self.topping, self.rib_depth, self.rib_width, self.rib_width_top, self.spacing)
        for field, value in zip(fields, DEFAULTS_MM[kind], strict=True):
            # 0.175, not 0.17500000000000002.
            field.setValue(float(f"{mm_in_units(value, self._units):.12g}"))
        self.rib_width_2.setValue(self.rib_width.value())
        self.spacing_2.setValue(self.spacing.value())
        self.rib_width_2.setEnabled(kind == "waffle")
        self.spacing_2.setEnabled(kind == "waffle")
        self.structural.setEnabled(kind == "joist_block")
        self.structural.setChecked(False)
        weight = BLOCK_WEIGHT * stress_scale(UnitSystem.SI_M_N, self._units)
        weight /= mm_in_units(1000.0, self._units)
        self.filler.setValue(float(f"{weight:.4g}") if kind == "joist_block" else 0.0)
        self._loading = False
        self.refresh()

    # ── what it gives ───────────────────────────────────────────────
    def section_name(self) -> str:
        depth = format_number(self.topping.value() + self.rib_depth.value())
        kinds = {
            "one_way": tr("Ribbed slab"),
            "waffle": tr("Waffle slab"),
            "joist_block": tr("Joist and block slab"),
        }
        automatic = f"{kinds[self.kind.currentData()]} {depth} {labels_for(self._units).length}"
        return self.name.text().strip() or automatic

    def ribs(self) -> RibbedSlab:
        """The slab as the dialog shows it; ``ValueError`` while a dimension is missing."""
        dimensions = [
            self.topping,
            self.rib_depth,
            self.rib_width,
            self.rib_width_top,
            self.spacing,
        ]
        waffle = self.kind.currentData() == "waffle"
        if waffle:
            dimensions += [self.rib_width_2, self.spacing_2]
        if any(field.value() <= 0.0 for field in dimensions):
            raise ValueError("Every dimension of the slab must be positive.")
        return RibbedSlab(
            section_id=self._project.next_section_id(),
            name=self.section_name(),
            kind=self.kind.currentData(),
            topping=self.topping.value(),
            rib_depth=self.rib_depth.value(),
            rib_width=self.rib_width.value(),
            rib_width_top=self.rib_width_top.value(),
            spacing=self.spacing.value(),
            rib_width_2=self.rib_width_2.value() if waffle else None,
            spacing_2=self.spacing_2.value() if waffle else None,
            structural_filler=self.structural.isEnabled() and self.structural.isChecked(),
            ribs_along=self.along.currentData(),
        )

    def material(self) -> RibbedMaterial:
        concrete = self.concrete.currentData()
        rho = self.filler.value() / gravity(self._units)
        return RibbedMaterial(concrete.E, concrete.nu, concrete.rho, rho)

    def built(self) -> DeckModel | None:
        """The materials and the section; None while the slab cannot be built."""
        return self._result

    def sections(self) -> list[Any]:
        """The ribbed section and, when asked for, the solid one."""
        if self._result is None:
            return []
        out: list[Any] = [self._result.section]
        if self.solid.isChecked():
            slab = self.ribs()
            out.append(
                solid_section(
                    slab,
                    self.material(),
                    section_id=slab.section_id + 1,
                    units=self._units,
                    word=tr("solid"),
                )
            )
        return out

    # ── reactions ───────────────────────────────────────────────────
    def refresh(self) -> None:
        """Work the slab out again and draw it."""
        if self._loading:
            return
        ok_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.preview.clear()
        self._result = None
        try:
            slab = self.ribs()
            self._result = build_ribbed_model(
                slab,
                self.material(),
                first_material_id=self._project.next_material_id(),
                units=self._units,
            )
        except ValueError as exc:
            self.summary.setText("")
            self.message.show_message(tr(str(exc).splitlines()[-1]), "error")
            ok_button.setEnabled(False)
            return
        self.preview.draw_regions([PolygonRegion(tuple(_outline(slab)), False)])
        self.preview.draw_centroid(self._result.properties.centroid, slab.spacing)
        self.preview.fit()
        self.summary.setText(self._describe(slab, self._result))
        self._show_limits(slab)
        ok_button.setEnabled(True)

    def _show_limits(self, slab: RibbedSlab) -> None:
        length = labels_for(self._units).length
        broken = [limit for limit in joist_limits(slab, self._units) if not limit.ok]
        if not broken:
            text = tr("Within the limits of joist construction of ACI 318-19 8.8 and 9.8.")
            self.message.show_message(text, "info")
            return
        lines = [
            f"{limit.clause} {tr(limit.what)}: {format_number(limit.value)} "
            f"{'<' if limit.minimum else '>'} {format_number(limit.limit)} {length}"
            for limit in broken
        ]
        text = tr(
            "Not joist construction (ACI 318-19 8.8, 9.8): design it as slabs and beams, "
            "without the 10 % more of Vc."
        )
        self.message.show_message("\n".join([text, *lines]), "warning")

    def _describe(self, slab: RibbedSlab, result: DeckModel) -> str:
        labels = labels_for(self._units)
        length, force = labels.length, labels.force
        p = result.properties
        weight = result.section.unit_weight * result.section.h
        across = tr("Across the ribs") if slab.across is None else tr("Along the other ribs")
        rows = [
            ("", tr("Along the ribs"), across),
            (f"EA [{force}/{length}]", shown_number(p.EA_strong), shown_number(p.EA_weak)),
            (
                f"EI [{force}·{length}²/{length}]",
                shown_number(p.EI_strong),
                shown_number(p.EI_weak),
            ),
            (
                f"{tr('Equivalent bending thickness')} [{length}]",
                shown_number(p.bending_thickness_strong),
                shown_number(p.bending_thickness_weak),
            ),
        ]
        cells = ("".join(f"<td>{cell}</td>" for cell in row) for row in rows)
        table = "".join(f"<tr>{row}</tr>" for row in cells)
        totals = tr("Concrete: {volume}. Self weight: {weight}. Total depth: {depth}.").format(
            volume=f"{shown_number(p.concrete_area)} {length}³/{length}²",
            weight=f"{format_number(weight)} {force}/{length}²",
            depth=f"{format_number(slab.depth)} {length}",
        )
        added = f"{tr('Adds')}: " + ", ".join(f"#{s.id} {s.name}" for s in self.sections())
        return f"<table cellspacing='6'>{table}</table>{totals}<br>{added}"


def _outline(slab: RibbedSlab, ribs: int = 2) -> list[tuple[float, float]]:
    """The concrete of ``ribs`` spacings as ``(up, across)`` points, from the ribs' bottom."""
    s, hr, h = slab.spacing, slab.rib_depth, slab.depth
    points = [(hr, 0.0)]
    for k in range(ribs):
        middle = (k + 0.5) * s
        bottom, top = slab.rib_width / 2.0, slab.rib_width_top / 2.0
        points += [
            (hr, middle - top),
            (0.0, middle - bottom),
            (0.0, middle + bottom),
            (hr, middle + top),
        ]
    return [*points, (hr, ribs * s), (h, ribs * s), (h, 0.0)]


__all__ = ["RibbedSlabDialog"]
