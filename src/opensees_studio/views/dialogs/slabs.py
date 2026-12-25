"""Design → Slabs: two-way slabs modelled with shells, ACI 318-19 Chapters 8, 22 and 24.

The numbers are in :mod:`core.design.slab` and :mod:`core.design.two_way_shear`;
the strip moments, the column forces and the deflections come from the results
in memory through :mod:`services.slab_design`. The dialog edits the first
``DesignSettings.slabs`` entry: the slab's level and section, its strips (laid
out from the column grid with Generate, then edited), its columns and the
service load sets, and shows the check. OK hands the settings back; the
controller stores them in one undo step.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping
from functools import partial
from typing import Any

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.settings_base import DesignLoadSet
from opensees_studio.core.design.slab_model import SlabColumnSpec, SlabDesign, SlabStripSpec
from opensees_studio.core.number_format import format_number, with_copy_text
from opensees_studio.core.ribbed_slab import ribbed_of
from opensees_studio.core.units import UnitSystem, labels_for, length_scale, stress_scale
from opensees_studio.services.slab_design import (
    DEFLECTION_HEADERS,
    PUNCHING_HEADERS,
    RIB_SHEAR_HEADERS,
    STRIP_HEADERS,
    SlabReport,
    check_slab,
    deflection_rows,
    punching_rows,
    rib_shear_rows,
    strip_rows,
)
from opensees_studio.services.slab_layout import auto_layout
from opensees_studio.services.slab_opening_checks import OPENING_HEADERS, opening_table
from opensees_studio.views.float_field import FloatField, format_float
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.stored_values import STORED, edited, keep_stored
from opensees_studio.views.table_copy import table_item

_FAIL = QColor("#f8d7da")
_STRIP_HEADERS = ("Name", "X start", "Y start", "X end", "Y end", "Width left", "Width right")
_COLUMN_HEADERS = ("Joint", "Column side X", "Column side Y", "Position")
_POSITIONS = (
    ("interior", "Interior"),
    ("edge_x", "Edge (free edge across X)"),
    ("edge_y", "Edge (free edge across Y)"),
    ("corner", "Corner"),
)
_LIMITS = (
    ("sensitive", "Supports elements likely to be damaged (L/480)"),
    ("insensitive", "Supports elements not likely to be damaged (L/240)"),
    ("floor_live", "Floor, immediate live (L/360)"),
    ("roof_live", "Flat roof, immediate live (L/180)"),
)


def _field(value: float, low: float = 0.0) -> FloatField:
    field = FloatField()
    field.setRange(low, 1e15)
    field.setValue(value)
    return field


def _cell(text: str) -> QTableWidgetItem:
    return table_item(text)


def _float(table: QTableWidget, row: int, column: int) -> float:
    item = table.item(row, column)
    return float(item.text()) if item is not None and item.text().strip() else 0.0


def default_slab(project: Any) -> SlabDesign:
    """A slab at the level with the most shell joints, with the section of one of its shells."""
    units: UnitSystem = project.meta.units
    metre = length_scale(UnitSystem.SI_M_N, units)
    mpa = stress_scale(UnitSystem.SI_MM_N, units)
    coords = {n.id: n.coords for n in project.nodes}
    shells = [e for e in project.elements if len(e.nodes) == 4]
    levels = Counter(round(float(coords[n][2]), 6) for e in shells for n in e.nodes)
    elevation = levels.most_common(1)[0][0] if levels else 0.0
    sections = {s.id: s for s in project.sections}
    thickness = 0.2 * metre
    for shell in shells:
        section_id = getattr(shell, "section_id", -1)
        ribs = ribbed_of(project, section_id)
        h = ribs.depth if ribs is not None else getattr(sections.get(section_id), "h", None)
        if h:
            thickness = float(h)
            break
    return SlabDesign(
        elevation=elevation,
        thickness=thickness,
        cover=0.03 * metre,
        bar_diameter=0.012 * metre,
        fc=28.0 * mpa,
        fy=420.0 * mpa,
    )


def _copied(rows: Callable[..., list[list[str]]], *args: Any) -> list[list[str]]:
    """``rows(*args)``, each text with what Copy writes for it."""
    return with_copy_text(partial(rows, *args))


class SlabsDialog(FittedDialog):
    """A slab's strips and columns, and its ACI 318-19 check."""

    def __init__(
        self, project: Any, case_results: Mapping[int, Any], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Slabs (ACI 318-19)"))
        self.resize(1050, 620)
        self._project = project
        self._results = case_results
        self._design: DesignSettings = project.design or DesignSettings()
        slab = self._design.slabs[0] if self._design.slabs else default_slab(project)
        self._slab = slab
        self._labels = labels_for(project.meta.units)
        self._report: SlabReport | None = None

        root = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "The slab is the shells at its elevation. Its strips integrate the shell "
                "moments across their width; the columns are checked for two-way shear with "
                "the moment they take from the slab. Generate lays the strips out from the "
                "column grid (ACI 318-19 8.4.1.5)."
            )
        )
        intro.setWordWrap(True)
        root.addWidget(intro)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self._build_slab(slab)
        self._build_strips(slab)
        self._build_columns(slab)
        self._build_results()
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        check = QPushButton(tr("Check"))
        check.clicked.connect(self.check)
        buttons.addButton(check, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.check()

    # ── slab ────────────────────────────────────────────────────────
    def _build_slab(self, slab: SlabDesign) -> None:
        page = QWidget()
        form = QFormLayout(page)
        length, stress = self._labels.length, self._labels.stress
        self.elevation = _field(slab.elevation, -1e15)
        self.thickness = _field(slab.thickness, 1e-12)
        self.cover = _field(slab.cover, 1e-12)
        self.bar = _field(slab.bar_diameter, 1e-12)
        self.fc = _field(slab.fc, 1e-12)
        self.fy = _field(slab.fy, 1e-12)
        form.addRow(f"{tr('Elevation')} [{length}]:", self.elevation)
        form.addRow(f"{tr('Thickness')} [{length}]:", self.thickness)
        form.addRow(f"{tr('Cover to bar centre')} [{length}]:", self.cover)
        form.addRow(f"{tr('Bar diameter')} [{length}]:", self.bar)
        form.addRow(f"f'c [{stress}]:", self.fc)
        form.addRow(f"fy [{stress}]:", self.fy)
        self.service = self._load_set_combo(slab.service_set)
        self.sustained = self._load_set_combo(slab.sustained_set)
        form.addRow(tr("Service load (D + L)") + ":", self.service)
        form.addRow(tr("Sustained load") + ":", self.sustained)
        self.limit = QComboBox()
        for key, text in _LIMITS:
            self.limit.addItem(tr(text), key)
        self.limit.setCurrentIndex(max(0, self.limit.findData(slab.deflection_limit)))
        form.addRow(tr("Deflection limit") + ":", self.limit)
        self._strength = list(slab.strength_sets)
        self.tabs.addTab(page, tr("Slab"))

    def _load_set_combo(self, current: DesignLoadSet | None) -> QComboBox:
        combo = QComboBox()
        combo.addItem(tr("(none)"), None)
        for case in self._project.analyses:
            combo.addItem(f"{tr('Case')} {case.name or case.id}", f"case:{case.id}")
        for combination in self._project.combinations:
            combo.addItem(
                f"{tr('Combination')} {combination.name or combination.id}",
                f"combination:{combination.id}",
            )
        if current is not None:
            combo.setCurrentIndex(max(0, combo.findData(f"{current.source}:{current.ref_id}")))
        return combo

    @staticmethod
    def _load_set(combo: QComboBox) -> DesignLoadSet | None:
        data = combo.currentData()
        if not data:
            return None
        source, ref_id = str(data).split(":")
        return DesignLoadSet(source=source, ref_id=int(ref_id))  # type: ignore[arg-type]

    # ── strips ──────────────────────────────────────────────────────
    def _build_strips(self, slab: SlabDesign) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.strips = QTableWidget(0, len(_STRIP_HEADERS))
        length = self._labels.length
        self.strips.setHorizontalHeaderLabels(
            [tr(h) if k == 0 else f"{tr(h)} [{length}]" for k, h in enumerate(_STRIP_HEADERS)]
        )
        layout.addWidget(self.strips, 1)
        row = QHBoxLayout()
        generate = QPushButton(tr("Generate from Column Grid"))
        generate.clicked.connect(self.generate)
        add = QPushButton(tr("Add Strip"))
        add.clicked.connect(lambda: self._add_strip(None))
        remove = QPushButton(tr("Remove Strip"))
        remove.clicked.connect(lambda: self.strips.removeRow(self.strips.currentRow()))
        for button in (generate, add, remove):
            row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)
        for strip in slab.strips:
            self._add_strip(strip)
        self.tabs.addTab(page, tr("Strips"))

    def _add_strip(self, strip: SlabStripSpec | None) -> None:
        row = self.strips.rowCount()
        self.strips.insertRow(row)
        name = strip.name if strip is not None else f"S{row + 1}"
        numbers: tuple[float, ...] = (
            (*strip.start, *strip.end, strip.width_left, strip.width_right)
            if strip is not None
            else (0.0,) * 6
        )
        cell = _cell(name)
        keep_stored(cell, strip)
        self.strips.setItem(row, 0, cell)
        for column, value in enumerate(numbers, start=1):
            self.strips.setItem(row, column, _cell(format_float(value)))

    # ── columns ─────────────────────────────────────────────────────
    def _build_columns(self, slab: SlabDesign) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.columns = QTableWidget(0, len(_COLUMN_HEADERS))
        length = self._labels.length
        self.columns.setHorizontalHeaderLabels(
            [tr(h) if k in (0, 3) else f"{tr(h)} [{length}]" for k, h in enumerate(_COLUMN_HEADERS)]
        )
        layout.addWidget(self.columns, 1)
        remove = QPushButton(tr("Remove Column"))
        remove.clicked.connect(lambda: self.columns.removeRow(self.columns.currentRow()))
        row = QHBoxLayout()
        row.addWidget(remove)
        row.addStretch(1)
        layout.addLayout(row)
        for column in slab.columns:
            self._add_column(column)
        self.tabs.addTab(page, tr("Columns"))

    def _add_column(self, column: SlabColumnSpec) -> None:
        row = self.columns.rowCount()
        self.columns.insertRow(row)
        self.columns.setItem(row, 0, _cell(str(column.node_id)))
        self.columns.setItem(row, 1, _cell(format_float(column.c_x)))
        self.columns.setItem(row, 2, _cell(format_float(column.c_y)))
        combo = QComboBox()
        for key, text in _POSITIONS:
            combo.addItem(tr(text), key)
        combo.setCurrentIndex(max(0, combo.findData(column.position)))
        self.columns.setCellWidget(row, 3, combo)

    def generate(self) -> None:
        """Strips and columns from the column grid at the slab's elevation."""
        size = 0.4 * length_scale(UnitSystem.SI_M_N, self._project.meta.units)
        strips, columns = auto_layout(self._project, self.elevation.value(), size)
        self.strips.setRowCount(0)
        for strip in strips:
            self._add_strip(strip)
        self.columns.setRowCount(0)
        for column in columns:
            self._add_column(column)

    # ── results ─────────────────────────────────────────────────────
    def _build_results(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.result_tabs = QTabWidget()
        self.strip_table = QTableWidget(0, len(STRIP_HEADERS))
        self.punching_table = QTableWidget(0, len(PUNCHING_HEADERS))
        self.deflection_table = QTableWidget(0, len(DEFLECTION_HEADERS))
        self.rib_table = QTableWidget(0, len(RIB_SHEAR_HEADERS))
        self.opening_table = QTableWidget(0, len(OPENING_HEADERS))
        for table, headers, title in (
            (self.strip_table, STRIP_HEADERS, "Strip Reinforcement"),
            (self.punching_table, PUNCHING_HEADERS, "Two-Way Shear"),
            (self.deflection_table, DEFLECTION_HEADERS, "Deflection"),
            (self.rib_table, RIB_SHEAR_HEADERS, "Shear of the Ribs"),
            (self.opening_table, OPENING_HEADERS, "Openings"),
        ):
            table.setHorizontalHeaderLabels([tr(h) for h in headers])
            self.result_tabs.addTab(table, tr(title))
        layout.addWidget(self.result_tabs, 1)
        self.notes = QLabel()
        self.notes.setWordWrap(True)
        layout.addWidget(self.notes)
        self.tabs.addTab(page, tr("Results"))

    def slab(self) -> SlabDesign:
        """The slab as the dialog shows it."""
        strips = []
        for row in range(self.strips.rowCount()):
            name_item = self.strips.item(row, 0)
            start = (_float(self.strips, row, 1), _float(self.strips, row, 2))
            end = (_float(self.strips, row, 3), _float(self.strips, row, 4))
            if start == end:
                continue
            name = name_item.text() if name_item is not None else ""
            before = name_item.data(STORED) if name_item is not None else None
            strips.append(
                SlabStripSpec(
                    name=name,
                    start=start,
                    end=end,
                    width_left=abs(_float(self.strips, row, 5)),
                    width_right=abs(_float(self.strips, row, 6)),
                    kind=before.kind
                    if before is not None and before.name == name
                    else ("middle" if name.startswith("MS") else "column"),
                )
            )
        columns = []
        node_ids = {n.id for n in self._project.nodes}
        for row in range(self.columns.rowCount()):
            try:
                node_id = int(_float(self.columns, row, 0))
            except ValueError:
                continue
            combo = self.columns.cellWidget(row, 3)
            if node_id not in node_ids or not isinstance(combo, QComboBox):
                continue
            cx, cy = _float(self.columns, row, 1), _float(self.columns, row, 2)
            if cx <= 0.0 or cy <= 0.0:
                continue
            columns.append(
                SlabColumnSpec(node_id=node_id, c_x=cx, c_y=cy, position=combo.currentData())
            )
        return edited(
            self._slab,
            elevation=self.elevation.value(),
            thickness=self.thickness.value(),
            cover=self.cover.value(),
            bar_diameter=self.bar.value(),
            fc=self.fc.value(),
            fy=self.fy.value(),
            strips=strips,
            columns=columns,
            strength_sets=self._strength,
            service_set=self._load_set(self.service),
            sustained_set=self._load_set(self.sustained),
            deflection_limit=self.limit.currentData(),
        )

    def settings(self) -> DesignSettings:
        others = self._design.slabs[1:]
        return self._design.model_copy(update={"slabs": [self.slab(), *others]})

    def report(self) -> SlabReport | None:
        return self._report

    def check(self) -> None:
        """Run the check on the results in memory and fill the tables."""
        try:
            slab = self.slab()
        except ValueError as exc:
            self.summary.setText(str(exc))
            return
        if not self._results:
            self.summary.setText(tr("Run the analysis first: the check reads its results."))
            self._report = None
            return
        self._report = check_slab(self._project, self._results, slab)
        units = self._project.meta.units
        for table, rows in (
            (self.strip_table, _copied(strip_rows, self._report, units)),
            (self.punching_table, _copied(punching_rows, self._report, units)),
            (self.deflection_table, _copied(deflection_rows, self._report, units)),
            (self.rib_table, _copied(rib_shear_rows, self._report, units)),
        ):
            table.setRowCount(len(rows))
            ratio_column = table.columnCount() - (2 if table is not self.deflection_table else 1)
            for r, values in enumerate(rows):
                for c, text in enumerate(values):
                    item = _cell(text)
                    table.setItem(r, c, item)
                ratio = table.item(r, ratio_column)
                if ratio is not None and float(ratio.text() or 0) > 1.0:
                    for c in range(table.columnCount()):
                        cell = table.item(r, c)
                        if cell is not None:
                            cell.setBackground(_FAIL)
            table.resizeColumnsToContents()
        openings = _copied(opening_table, self._report.openings)
        self.opening_table.setRowCount(len(openings))
        for r, values in enumerate(openings):
            for c, text in enumerate(values):
                self.opening_table.setItem(r, c, _cell(text))
        self.opening_table.resizeColumnsToContents()
        worst = self._report.worst
        self.summary.setText(
            tr("Largest ratio: {ratio}").format(ratio=format_number(worst))
            if worst
            else tr("Nothing was checked.")
        )
        self.notes.setText("\n".join(self._report.notes))


__all__ = ["SlabsDialog", "default_slab"]
