"""Define → Slab with Openings: outline, openings, zones and the mesh they give.

The geometry and the mesh are :mod:`core.slab_outline`; this dialog edits a
:class:`SlabOutline` (typed, from the selected joints or read back from the
selected shells), draws the mesh as it changes and hands back the plan. The
controller applies it in one undo step.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Sequence
from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.number_format import format_number
from opensees_studio.core.plan_mesh import Point2, polygon_area
from opensees_studio.core.sections import SHELL_SECTION_CLASSES
from opensees_studio.core.slab_outline import (
    SlabOutline,
    SlabOutlineError,
    SlabPlan,
    SlabZone,
    circle,
    plan_slab,
    rectangle,
    with_solid_heads,
)
from opensees_studio.core.units import labels_for
from opensees_studio.views.dialogs.section_preview import SectionPreview
from opensees_studio.views.float_field import FloatField, format_float
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog, MessageArea, scroll_area
from opensees_studio.views.table_copy import table_item

_FORMULATIONS = ("ShellMITC4", "ShellDKGQ", "ShellNLDKGQ")
_RECTANGLE, _CIRCLE, _POLYGON = "rectangle", "circle", "polygon"
_OPENING = 0
_CELL_PEN = "#8fb8de"
_EDGE_PEN = "#e8e8e8"
_ZONE_PEN = "#f0ad4e"
_JOINT_BRUSH = "#e15759"


def _points_text(points: Sequence[Point2]) -> str:
    return "; ".join(f"{format_float(x)}, {format_float(y)}" for x, y in points)


def _read_points(text: str) -> list[Point2]:
    points = []
    for item in text.split(";"):
        if not item.strip():
            continue
        x, _comma, y = item.partition(",")
        points.append((float(x), float(y)))
    return points


def shape_of(points: Sequence[Point2]) -> tuple[str, tuple[float, float, float, float]]:
    """``(kind, (x, y, side x, side y))`` of an outline read back from a mesh."""
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    x, y = (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0
    a, b = max(xs) - min(xs), max(ys) - min(ys)
    area = abs(polygon_area(points))
    if len(points) == 4 and math.isclose(area, a * b, rel_tol=1e-6):
        return _RECTANGLE, (x, y, a, b)
    radii = [math.hypot(px - x, py - y) for px, py in points]
    if len(points) >= 12 and max(radii) - min(radii) <= 1e-3 * max(radii):
        diameter = 2.0 * math.sqrt(area / math.pi)
        return _CIRCLE, (x, y, diameter, diameter)
    return _POLYGON, (x, y, a, b)


class SlabOutlineDialog(FittedDialog):
    """Draw a slab by its outline, with openings and zones of another section."""

    def __init__(
        self,
        project: Any,
        slab: SlabOutline,
        replaced: Collection[int] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Slab with Openings")
        self.resize(1150, 720)
        self._project = project
        self._replaced = tuple(replaced)
        self._sections = [s for s in project.sections if isinstance(s, SHELL_SECTION_CLASSES)]
        self._plan: SlabPlan | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self.refresh)
        self._build_ui(slab)
        self._loading = False
        self.refresh()

    # ── building ────────────────────────────────────────────────────
    def _build_ui(self, slab: SlabOutline) -> None:
        self._loading = True
        length = labels_for(self._project.meta.units).length
        root = QHBoxLayout(self)
        left = QWidget()
        column = QVBoxLayout(left)

        box = QGroupBox("Slab")
        form = QFormLayout(box)
        self.elevation = self._number(slab.elevation, -1e15)
        form.addRow(f"Elevation [{length}]:", self.elevation)
        self.section = self._section_combo(slab.section_id)
        self.section.currentIndexChanged.connect(self._changed)
        form.addRow("Shell section:", self.section)
        self.cell_size = self._number(slab.size, 1e-9)
        form.addRow(f"Maximum cell size [{length}]:", self.cell_size)
        self.formulation = QComboBox()
        for kind in _FORMULATIONS:
            self.formulation.addItem(kind, kind)
        self.formulation.setCurrentIndex(max(0, self.formulation.findData(slab.formulation)))
        form.addRow("Formulation:", self.formulation)
        self.axis_angle = self._number(slab.axis_angle, -360.0)
        self.axis_angle.setToolTip(
            "Direction of the shells' local axis 1, from global X. A ribbed slab or a steel deck "
            "section has its ribs along it."
        )
        form.addRow("Ribs (local axis 1) from X [°]:", self.axis_angle)
        self.supported = QCheckBox("Support new joints between two supported joints of an edge")
        self.supported.setChecked(slab.supported_edges)
        self.supported.toggled.connect(self._changed)
        form.addRow(self.supported)
        self.group_name = QLineEdit(f"Slab z = {format_number(slab.elevation)}")
        if not self._replaced:
            form.addRow("Group:", self.group_name)
        column.addWidget(box)

        box = QGroupBox("Outline (corners in order)")
        layout = QVBoxLayout(box)
        self.outline = QTableWidget(0, 2)
        self.outline.setHorizontalHeaderLabels([f"X [{length}]", f"Y [{length}]"])
        self.outline.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for x, y in slab.outline:
            self._add_corner(x, y)
        self.outline.itemChanged.connect(self._changed)
        layout.addWidget(self.outline)
        row = QHBoxLayout()
        add = QPushButton("Insert Corner")
        add.clicked.connect(self._insert_corner)
        remove = QPushButton("Remove Corner")
        remove.clicked.connect(lambda: self._remove_row(self.outline))
        for button in (add, remove):
            row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)
        column.addWidget(box, 1)

        box = QGroupBox("Openings and zones with another section")
        layout = QVBoxLayout(box)
        self.parts = QTableWidget(0, 7)
        self.parts.setHorizontalHeaderLabels(
            [
                tr("Part"),
                tr("Shape"),
                f"X [{length}]",
                f"Y [{length}]",
                f"{tr('Side X or diameter')} [{length}]",
                f"{tr('Side Y')} [{length}]",
                tr("Polygon corners (x, y; x, y; …)"),
            ]
        )
        self.parts.itemChanged.connect(self._changed)
        layout.addWidget(self.parts)
        for opening in slab.openings:
            self._add_part(_OPENING, opening)
        for zone in slab.zones:
            self._add_part(zone.section_id, zone.outline)
        row = QHBoxLayout()
        self.add_opening = QPushButton("Add Opening")
        self.add_opening.clicked.connect(self._new_opening)
        remove = QPushButton("Remove")
        remove.clicked.connect(lambda: self._remove_row(self.parts))
        for button in (self.add_opening, remove):
            row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel(f"{tr('Solid heads at the columns: side')} [{length}]"))
        self.head_side = FloatField()
        self.head_side.setRange(0.0, 1e15)
        row.addWidget(self.head_side)
        self.head_section = self._section_combo(0)
        row.addWidget(self.head_section)
        add_heads = QPushButton("Add Heads")
        add_heads.clicked.connect(self.add_heads)
        row.addWidget(add_heads)
        layout.addLayout(row)
        column.addWidget(box, 1)
        root.addWidget(scroll_area(left, vertical_only=True), 3)

        right = QVBoxLayout()
        self.preview = SectionPreview()
        self.preview.setLabel("bottom", f"X [{length}]")
        self.preview.setLabel("left", f"Y [{length}]")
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

    def _number(self, value: float, low: float) -> FloatField:
        field = FloatField()
        field.setRange(low, 1e15)
        field.setValue(value)
        field.valueChanged.connect(self._changed)
        return field

    def _section_combo(self, current: int, *, opening: bool = False) -> QComboBox:
        combo = QComboBox()
        if opening:
            combo.addItem(tr("Opening"), _OPENING)
        for section in self._sections:
            combo.addItem(f"{section.name or section.type} (#{section.id})", section.id)
        combo.setCurrentIndex(max(0, combo.findData(current)))
        return combo

    # ── the tables ──────────────────────────────────────────────────
    def _add_corner(self, x: float, y: float, row: int | None = None) -> None:
        row = self.outline.rowCount() if row is None else row
        self.outline.insertRow(row)
        self.outline.setItem(row, 0, QTableWidgetItem(format_float(x)))
        self.outline.setItem(row, 1, QTableWidgetItem(format_float(y)))

    def _insert_corner(self) -> None:
        """A corner in the middle of the edge after the current one, to be moved."""
        corners = self._corners()
        if len(corners) < 2:
            self._add_corner(0.0, 0.0)
            return
        row = self.outline.currentRow()
        row = len(corners) - 1 if row < 0 else row
        a, b = corners[row], corners[(row + 1) % len(corners)]
        self._add_corner((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0, row + 1)
        self.outline.setCurrentCell(row + 1, 0)

    def _remove_row(self, table: QTableWidget) -> None:
        if table.currentRow() >= 0:
            table.removeRow(table.currentRow())
            self._changed()

    def _add_part(self, section_id: int, points: Sequence[Point2]) -> None:
        loading, self._loading = self._loading, True
        row = self.parts.rowCount()
        self.parts.insertRow(row)
        use = self._section_combo(section_id, opening=True)
        kind, numbers = shape_of(points)
        shape = QComboBox()
        for text, data in (
            (tr("Rectangle"), _RECTANGLE),
            (tr("Circle"), _CIRCLE),
            (tr("Polygon"), _POLYGON),
        ):
            shape.addItem(text, data)
        shape.setCurrentIndex(shape.findData(kind))
        for combo in (use, shape):
            combo.currentIndexChanged.connect(self._changed)
        self.parts.setCellWidget(row, 0, use)
        self.parts.setCellWidget(row, 1, shape)
        for column, value in enumerate(numbers, start=2):
            # Read back from joints: 1.6, not 1.5999999999999999.
            text = format_float(float(f"{value:.12g}"))
            self.parts.setItem(row, column, table_item(text))
        self.parts.setItem(row, 6, QTableWidgetItem(_points_text(points)))
        self.parts.resizeColumnsToContents()
        self._loading = loading

    def _new_opening(self) -> None:
        """An opening of a tenth of the slab in its middle, to be moved and sized."""
        corners = self._corners()
        if len(corners) < 3:
            return
        xs, ys = [p[0] for p in corners], [p[1] for p in corners]
        centre = ((min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0)
        side = float(f"{0.2 * min(max(xs) - min(xs), max(ys) - min(ys)):.2g}")
        self._add_part(_OPENING, rectangle(centre, side, side))
        self.parts.setCurrentCell(self.parts.rowCount() - 1, 2)
        self._changed()

    def add_heads(self) -> None:
        """A zone of the chosen section around every column that ends at the slab."""
        try:
            slab = with_solid_heads(
                self._project,
                self.slab(),
                self.head_side.value(),
                int(self.head_section.currentData() or 0),
            )
        except SlabOutlineError as exc:
            self.message.setText(tr(str(exc)))
            return
        self.parts.setRowCount(0)
        for opening in slab.openings:
            self._add_part(_OPENING, opening)
        for zone in slab.zones:
            self._add_part(zone.section_id, zone.outline)
        self._changed()

    def _value(self, table: QTableWidget, row: int, column: int) -> float:
        item = table.item(row, column)
        text = item.text().strip() if item is not None else ""
        try:
            return float(text)
        except ValueError:
            raise SlabOutlineError(tr("'{text}' is not a number.").format(text=text)) from None

    def _corners(self) -> list[Point2]:
        return [
            (self._value(self.outline, r, 0), self._value(self.outline, r, 1))
            for r in range(self.outline.rowCount())
        ]

    def _part(self, row: int) -> tuple[int, tuple[Point2, ...]]:
        use, shape = self.parts.cellWidget(row, 0), self.parts.cellWidget(row, 1)
        assert isinstance(use, QComboBox) and isinstance(shape, QComboBox)
        section_id, kind = int(use.currentData()), shape.currentData()
        if kind == _POLYGON:
            item = self.parts.item(row, 6)
            text = item.text() if item is not None else ""
            try:
                return section_id, tuple(_read_points(text))
            except ValueError:
                raise SlabOutlineError(
                    tr("Write the corners of the polygon as x, y; x, y; x, y.")
                ) from None
        x, y, a = (self._value(self.parts, row, k) for k in (2, 3, 4))
        b = a if kind == _CIRCLE else self._value(self.parts, row, 5)
        if a <= 0.0 or b <= 0.0:
            raise SlabOutlineError(tr("The sides of an opening or a zone must be positive."))
        if kind == _CIRCLE:
            return section_id, tuple(circle((x, y), a, self.cell_size.value()))
        return section_id, tuple(rectangle((x, y), a, b))

    # ── what it gives ───────────────────────────────────────────────
    def slab(self) -> SlabOutline:
        """The slab as the dialog shows it."""
        if self.section.currentData() is None:
            raise SlabOutlineError(tr("Define a shell section first (Define → Section Library)."))
        parts = [self._part(row) for row in range(self.parts.rowCount())]
        return SlabOutline(
            elevation=self.elevation.value(),
            outline=tuple(self._corners()),
            section_id=int(self.section.currentData()),
            size=self.cell_size.value(),
            openings=tuple(points for use, points in parts if use == _OPENING),
            zones=tuple(SlabZone(points, use) for use, points in parts if use != _OPENING),
            formulation=str(self.formulation.currentData()),
            supported_edges=self.supported.isChecked(),
            axis_angle=self.axis_angle.value(),
        )

    def plan(self) -> SlabPlan | None:
        """The mesh of :meth:`slab`; None while it cannot be built."""
        return self._plan

    def _changed(self, *_args: object) -> None:
        if not self._loading:
            self._timer.start()

    def refresh(self) -> None:
        """Mesh the slab again and draw it."""
        self._timer.stop()
        self._plan = None
        try:
            slab = self.slab()
            self._plan = plan_slab(self._project, slab, self._replaced)
        except SlabOutlineError as exc:
            self.message.setText(str(exc))
            self.summary.setText("")
        else:
            self.message.setText(
                tr(
                    "Some shells of a ribbed section are {angle}° away from the ribs: their "
                    "stiffness is turned with them."
                ).format(angle=format_number(self._plan.axis_deviation))
                if self._plan.axis_deviation > 10.0
                else ""
            )
            self._draw(slab, self._plan)
            area = f"{labels_for(self._project.meta.units).length}²"
            self.summary.setText(
                tr("{quads} quadrilateral and {triangles} triangular shells. Net area: {area}.").format(
                    quads=self._plan.quads,
                    triangles=self._plan.triangles,
                    area=f"{format_number(self._plan.area)} {area}",
                )
            )  # fmt: skip
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(self._plan is not None)

    def _draw(self, slab: SlabOutline, plan: SlabPlan) -> None:
        xy = {n.id: n.coords[:2] for n in (*self._project.nodes, *plan.mesh.new_nodes)}
        edges = {
            (min(a, b), max(a, b))
            for e in plan.mesh.new_elements
            for a, b in zip(e.nodes, (*e.nodes[1:], e.nodes[0]), strict=True)
        }
        points = np.array([xy[n] for pair in sorted(edges) for n in pair], dtype=float)
        self.preview.clear()
        self.preview.addItem(
            pg.PlotCurveItem(
                points[:, 0], points[:, 1], pen=pg.mkPen(_CELL_PEN, width=1), connect="pairs"
            )
        )
        rings = [(slab.outline, _EDGE_PEN), *((o, _EDGE_PEN) for o in slab.openings)]
        rings += [(z.outline, _ZONE_PEN) for z in slab.zones]
        for ring, colour in rings:
            closed = np.array([*ring, ring[0]], dtype=float)
            self.preview.addItem(
                pg.PlotCurveItem(closed[:, 0], closed[:, 1], pen=pg.mkPen(colour, width=2))
            )
        new = {n.id for n in plan.mesh.new_nodes} | {
            n for e in self._project.elements if e.id in set(self._replaced) for n in e.nodes
        }
        held = np.array(
            [xy[n] for n in sorted({n for pair in edges for n in pair} - new)], dtype=float
        ).reshape(-1, 2)
        self.preview.addItem(
            pg.ScatterPlotItem(held[:, 0], held[:, 1], size=8, brush=pg.mkBrush(_JOINT_BRUSH))
        )

    def accept(self) -> None:
        if self._timer.isActive():
            self.refresh()
        if self._plan is not None:
            super().accept()


__all__ = ["SlabOutlineDialog", "shape_of"]
