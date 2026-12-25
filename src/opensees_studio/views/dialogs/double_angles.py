"""Design → Double Angles: two AISC angles back to back, with or without a gap.

One row per double angle: its name, the angle of each side, which legs stand
back to back (long or short, for unequal legs), the gap s between the backs
(0 = in contact; the gusset plate's thickness otherwise), the stitch
connectors (welded or pretensioned bolts, or snug-tight bolts) and their
spacing a (0 = not given). The area, the inertias and the radii of gyration of
the pair, and ri of one angle, follow as you type. A section or a member
override that names a double angle is checked with it (E4, E6, F9).

OK stores the pairs in ``Project.design`` and, when asked, adds an elastic
analysis section for every pair no section is named after yet — one undo step.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.aisc import shapes_of
from opensees_studio.core.default_materials import find_default_material
from opensees_studio.core.design.double_angle import (
    analysis_section,
    angle_name,
    default_name,
    double_angle_shape,
)
from opensees_studio.core.design.double_angle_model import DoubleAngle
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.number_format import shown_number
from opensees_studio.core.section_materials import linked
from opensees_studio.core.sections import ElasticSection
from opensees_studio.core.units import UnitSystem, labels_for, stress_scale
from opensees_studio.views.dialogs.design_basis import _ok_cancel
from opensees_studio.views.float_field import format_float
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import table_item

#: Columns of the table.
NAME, ANGLE, LEGS, GAP, CONNECTORS, SPACING = range(6)
_INPUTS = 6
#: Item role of the name cell: the name is the proposed one and follows the angle.
_PROPOSED = Qt.ItemDataRole.UserRole + 1
_ANGLE_AS_STORED = Qt.ItemDataRole.UserRole + 2
_OUTPUTS = ("A", "Ix", "Iy", "rx", "ry", "ri")


def _angle_label(name: str) -> str:
    """``L2_1_2X2X1_4`` as AISC prints it: ``L2-1/2X2X1/4``."""
    return default_name(name, 0.0)[1:]


class DoubleAnglesDialog(FittedDialog):
    """Define, edit and remove the project's double angles."""

    def __init__(self, project: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._project = project
        self._settings = project.design or DesignSettings()
        self._angles = [shape.name for shape in shapes_of("L")]
        self.setWindowTitle("Double Angles")
        self.setProperty(TOPIC_PROPERTY, "design.double_angles")
        lab = labels_for(project.meta.units)
        layout = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Two equal angles back to back, with a gap s between them (the gusset "
                "plate; s = 0: in contact). Name a section after one (or give it as a "
                "member's shape override) and the steel check uses it: E3 and E4 with the "
                "slenderness about y modified for the stitch connectors spaced a (E6; a = 0: "
                "not given), F9 in the plane of symmetry, G3 on the legs."
            )
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        headers = [
            "Name",
            "Angle",
            "Legs back to back",
            f"s [{lab.length}]",
            "Connectors",
            f"a [{lab.length}]",
            f"A [{lab.length}²]",
            f"Ix [{lab.length}⁴]",
            f"Iy [{lab.length}⁴]",
            f"rx [{lab.length}]",
            f"ry [{lab.length}]",
            f"ri [{lab.length}]",
        ]
        self._table = QTableWidget(0, len(headers))
        self._table.setHorizontalHeaderLabels(headers)
        self._table.itemChanged.connect(self._on_item)
        layout.addWidget(self._table)
        row = QHBoxLayout()
        add = QPushButton("Add")
        add.clicked.connect(lambda: self.add_pair())
        remove = QPushButton("Remove")
        remove.clicked.connect(self.remove_selected)
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch(1)
        layout.addLayout(row)
        self._create = QCheckBox(
            "Add an analysis section for each double angle no section is named after"
        )
        self._create.setChecked(True)
        layout.addWidget(self._create)
        self._message = QLabel()
        self._message.setWordWrap(True)
        layout.addWidget(self._message)
        self._buttons = _ok_cancel(self)
        layout.addWidget(self._buttons)
        for pair in self._settings.double_angles:
            self.add_pair(pair)

    # ── rows ─────────────────────────────────────────────────────────
    def add_pair(self, pair: DoubleAngle | None = None) -> None:
        if pair is None:
            angle = "L3X3X1_4"
            pair = DoubleAngle(name=default_name(angle, 0.0), angle=angle)
        r = self._table.rowCount()
        self._table.blockSignals(True)
        self._table.insertRow(r)
        self._table.setItem(r, NAME, self._name_item(pair.name, pair))
        angles = QComboBox()
        for name in self._angles:
            angles.addItem(_angle_label(name), name)
        angles.setCurrentIndex(max(0, angles.findData(angle_name(pair.angle) or pair.angle)))
        self._table.setCellWidget(r, ANGLE, angles)
        legs = QComboBox()
        legs.addItem(tr("Long legs (LLBB)"), "long")
        legs.addItem(tr("Short legs (SLBB)"), "short")
        legs.setCurrentIndex(max(0, legs.findData(pair.legs)))
        self._table.setCellWidget(r, LEGS, legs)
        self._table.setItem(r, GAP, QTableWidgetItem(format_float(pair.gap)))
        connectors = QComboBox()
        connectors.addItem(tr("Welded or pretensioned bolts"), "welded")
        connectors.addItem(tr("Snug-tight bolts"), "snug")
        connectors.setCurrentIndex(max(0, connectors.findData(pair.connectors)))
        self._table.setCellWidget(r, CONNECTORS, connectors)
        self._table.setItem(
            r, SPACING, QTableWidgetItem(format_float(pair.connector_spacing or 0.0))
        )
        self._table.blockSignals(False)
        for combo in (angles, legs, connectors):
            combo.currentIndexChanged.connect(lambda _i, c=combo: self._on_combo(c))
        self._refresh_row(r)

    @staticmethod
    def _name_item(name: str, pair: DoubleAngle) -> QTableWidgetItem:
        """The name cell; it remembers whether the name is the proposed one, which follows."""
        item = QTableWidgetItem(name)
        item.setData(_ANGLE_AS_STORED, pair.angle)
        item.setData(_PROPOSED, name == default_name(pair.angle, pair.gap, pair.legs))
        return item

    def remove_selected(self) -> None:
        for r in sorted({i.row() for i in self._table.selectedIndexes()}, reverse=True):
            self._table.removeRow(r)
        self._validate()

    def _combo(self, r: int, column: int) -> QComboBox:
        widget = self._table.cellWidget(r, column)
        assert isinstance(widget, QComboBox)
        return widget

    def _number(self, r: int, column: int) -> float:
        item = self._table.item(r, column)
        text = item.text().strip() if item is not None else ""
        return float(text) if text else 0.0

    def pair_at(self, r: int) -> DoubleAngle:
        item = self._table.item(r, NAME)
        spacing = self._number(r, SPACING)
        angle = str(self._combo(r, ANGLE).currentData())
        written = item.data(_ANGLE_AS_STORED) if item is not None else None
        if written and angle_name(written) == angle:
            angle = written  # L4X4X3/8 and L4X4X3_8 are the same angle
        return DoubleAngle(
            name=(item.text() if item is not None else "").strip(),
            angle=angle,
            legs=self._combo(r, LEGS).currentData(),
            gap=self._number(r, GAP),
            connectors=self._combo(r, CONNECTORS).currentData(),
            connector_spacing=spacing if spacing > 0.0 else None,
        )

    def _row_of(self, combo: QComboBox) -> int:
        for r in range(self._table.rowCount()):
            for column in (ANGLE, LEGS, CONNECTORS):
                if self._table.cellWidget(r, column) is combo:
                    return r
        return -1

    def _on_combo(self, combo: QComboBox) -> None:
        r = self._row_of(combo)
        if r >= 0:
            self._follow_name(r)
            self._refresh_row(r)

    def _on_item(self, item: QTableWidgetItem) -> None:
        if item.column() == NAME:
            self._remember_name(item.row())
        elif item.column() == GAP:
            self._follow_name(item.row())
        if item.column() < _INPUTS:
            self._refresh_row(item.row())

    def _remember_name(self, r: int) -> None:
        """A name the user typed stays; the proposed one follows the angle and the gap."""
        try:
            pair = self.pair_at(r)
        except ValueError:
            return
        item = self._table.item(r, NAME)
        if item is not None:
            self._table.blockSignals(True)
            item.setData(_PROPOSED, pair.name == default_name(pair.angle, pair.gap, pair.legs))
            self._table.blockSignals(False)

    def _follow_name(self, r: int) -> None:
        item = self._table.item(r, NAME)
        if item is None or not item.data(_PROPOSED):
            return
        try:
            pair = self.pair_at(r)
        except ValueError:
            return
        self._table.blockSignals(True)
        item.setText(default_name(pair.angle, pair.gap, pair.legs))
        self._table.blockSignals(False)

    def _refresh_row(self, r: int) -> None:
        self._table.blockSignals(True)
        try:
            props = double_angle_shape(self.pair_at(r), self._project.meta.units)
            values: list[str] = [
                shown_number(v) for v in (props.A, props.Ix, props.Iy, props.rx, props.ry, props.ri)
            ]
        except (KeyError, ValueError, ZeroDivisionError):
            values = ["-"] * len(_OUTPUTS)
        for k, text in enumerate(values):
            cell = table_item(text)
            cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self._table.setItem(r, _INPUTS + k, cell)
        self._table.blockSignals(False)
        self._validate()

    def _validate(self) -> None:
        try:
            pairs = self.pairs()
        except ValueError as exc:
            self._message.setText(f"<b>{exc}</b>")
            self._buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)
            return
        names = [p.name.upper() for p in pairs]
        duplicate = next((n for n in names if names.count(n) > 1), None)
        built_up = {s.name.strip().upper() for s in self._settings.built_up}
        clash = next((n for n in names if n in built_up), None)
        if duplicate is not None:
            text = tr("The name {name} is used twice.").format(name=duplicate)
        elif clash is not None:
            text = tr("The name {name} is a built-up shape.").format(name=clash)
        else:
            text = ""
        self._message.setText(f"<b>{text}</b>" if text else "")
        self._buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(not text)

    # ── results ──────────────────────────────────────────────────────
    def pairs(self) -> list[DoubleAngle]:
        """The pairs in the table. Raises ValueError for an incomplete row."""
        out: list[DoubleAngle] = []
        for r in range(self._table.rowCount()):
            try:
                out.append(self.pair_at(r))
            except (ValueError, TypeError) as exc:
                raise ValueError(f"Row {r + 1}: {exc}") from None
        return out

    def settings(self) -> DesignSettings:
        return self._settings.model_copy(update={"double_angles": self.pairs()})

    def new_sections(self) -> list[ElasticSection]:
        """An elastic section for every pair no section is named after (when asked)."""
        if not self._create.isChecked():
            return []
        units = self._project.meta.units
        ksi = stress_scale(UnitSystem.US_IN_KIP, units)
        taken = {(s.name or "").strip().upper() for s in self._project.sections}
        next_id = self._project.next_section_id()
        out: list[ElasticSection] = []
        material = find_default_material(self._project)
        for pair in self.pairs():
            if pair.name.strip().upper() in taken:
                continue
            section = analysis_section(
                pair,
                units,
                section_id=next_id,
                elastic_modulus=29000.0 * ksi,
                shear_modulus=11200.0 * ksi,
                ndm=self._project.ndm,
            )
            if material is not None:
                section = linked(section, material, units)
            out.append(section)
            taken.add(pair.name.strip().upper())
            next_id += 1
        return out
