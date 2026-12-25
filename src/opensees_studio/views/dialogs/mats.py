"""Design → Mat Foundations: a mat of shells on area springs, ACI 318 13.3.4 and the soil.

The numbers are in :mod:`services.mat_design`; the dialog edits one entry of
``DesignSettings.mats`` per elevation with shells on area springs: the section
and the soil, the strips and the columns (Generate lays both out from the
column grid), and shows the checks. The load sets are those of Design →
Footings. OK hands the settings back; the controller stores them in one undo
step.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from functools import partial
from typing import Any

from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.design.mat_model import MatColumnSpec, MatDesign
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.slab_model import SlabStripSpec
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.labels import node_label
from opensees_studio.core.number_format import format_number, with_copy_text
from opensees_studio.core.units import UnitSystem, labels_for, length_scale
from opensees_studio.services.mat_design import (
    PUNCHING_HEADERS,
    SHEAR_HEADERS,
    SOIL_HEADERS,
    STRIP_HEADERS,
    MatReport,
    check_mat,
    default_mat,
    mat_layout,
    mat_levels,
    needed_thickness,
    punching_rows,
    shear_rows,
    soil_rows,
    strip_rows,
)
from opensees_studio.services.report_i18n import translate
from opensees_studio.views.dialogs.design_basis import _ok_cancel
from opensees_studio.views.float_field import FloatField, format_float
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import table_item
from opensees_studio.views.theme import tone

_LENGTH, _STRESS = "length", "stress"
_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("thickness", "Thickness h", _LENGTH),
    ("fc", "Concrete f'c", _STRESS),
    ("fy", "Reinforcement fy", _STRESS),
    ("cover_bottom", "Clear cover, bottom", _LENGTH),
    ("cover_top", "Clear cover, top", _LENGTH),
    ("bar_bottom", "Bottom bars: diameter", _LENGTH),
    ("bar_top", "Top bars: diameter", _LENGTH),
    ("allowable_pressure", "Allowable soil pressure qa (gross)", _STRESS),
    ("settlement_limit", "Allowable settlement (0 = not checked)", _LENGTH),
)
_STRIPS = ("Name", "X start", "Y start", "X end", "Y end", "Width left", "Width right")
_COLUMNS = ("Joint", "Column side X", "Column side Y")


def _say(text: str) -> str:
    return translate(text, current_language())


def _number(table: QTableWidget, row: int, column: int) -> float:
    item = table.item(row, column)
    return float(item.text()) if item is not None and item.text().strip() else 0.0


def _copied(rows: Callable[..., list[list[str]]], *args: Any) -> list[list[str]]:
    """``rows(*args)``, each text with what Copy writes for it."""
    return with_copy_text(partial(rows, *args))


class MatsDialog(FittedDialog):
    """The mats of the project, one per elevation, and their checks."""

    def __init__(
        self, project: Any, results: Mapping[int, Any], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Mat Foundations (ACI 318)"))
        self.setProperty(TOPIC_PROPERTY, "design.mats")
        self.resize(1080, 680)
        self._project = project
        self._results = results
        self._settings = project.design or DesignSettings()
        self._lab = labels_for(project.meta.units)
        saved = list(self._settings.mats)
        self._mats = saved + [
            default_mat(project, z)
            for z in mat_levels(project)
            if not any(abs(m.elevation - z) <= 1e-6 * max(1.0, abs(z)) for m in saved)
        ]
        self._shown = 0
        self._reports: dict[int, MatReport] = {}
        self._fields: dict[str, FloatField] = {}

        layout = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "A mat is the flat shells on area springs (Assign → Area Springs) at one "
                "elevation. The soil is checked with the service load sets and the concrete with "
                "the strength ones, those of Design → Footings."
            )
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self._picker = QComboBox()
        for mat in self._mats:
            level = f"{format_number(mat.elevation)} {self._lab.length}"
            self._picker.addItem(f"{mat.name} (z = {level})")
        self._picker.activated.connect(self._pick)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Mat") + ":"))
        row.addWidget(self._picker, 1)
        layout.addLayout(row)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._mat_page(), tr("Mat and soil"))
        self._strips = self._table(_STRIPS, 1)
        self.tabs.addTab(
            self._table_page(self._strips, ("Add Strip", self._add_empty_strip), "Remove Strip"),
            tr("Strips"),
        )
        self._columns = self._table(_COLUMNS, 1)
        self.tabs.addTab(self._table_page(self._columns, None, "Remove Column"), tr("Columns"))
        self.tabs.addTab(self._results_page(), tr("Results"))
        layout.addWidget(self.tabs, 1)
        self._summary = QLabel()
        self._summary.setWordWrap(True)
        layout.addWidget(self._summary)
        buttons = QHBoxLayout()
        for text, slot in (
            (tr("Check"), self.check),
            (tr("Needed Thickness"), self.find_thickness),
        ):
            button = QPushButton(text)
            button.clicked.connect(lambda _checked=False, run=slot: run())
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        layout.addWidget(_ok_cancel(self))
        if self._mats:
            self._show(self._mats[0])
            self.check()
        else:
            self.tabs.setEnabled(False)
            self._summary.setText(
                tr("No flat shells on area springs: assign them with Assign → Area Springs.")
            )

    # ── building ─────────────────────────────────────────────────────
    def _mat_page(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self._name = QLineEdit()
        form.addRow(tr("Name") + ":", self._name)
        for key, label, kind in _FIELDS:
            field = FloatField()
            field.setRange(0.0 if key == "settlement_limit" else 1e-12, 1e18)
            self._fields[key] = field
            unit = self._lab.length if kind == _LENGTH else self._lab.stress
            form.addRow(f"{tr(label)} [{unit}]:", field)
        self._size_effect = QCheckBox(
            tr("Keep the size effect λs in shear (13.2.6.2 lets a mat leave it out)")
        )
        form.addRow(self._size_effect)
        return page

    def _table(self, headers: Sequence[str], plain: int) -> QTableWidget:
        """An editable table: the first ``plain`` headers have no length unit."""
        table = QTableWidget(0, len(headers))
        unit = self._lab.length
        table.setHorizontalHeaderLabels(
            [tr(h) if k < plain else f"{tr(h)} [{unit}]" for k, h in enumerate(headers)]
        )
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        return table

    def _table_page(self, table: QTableWidget, add: Any, remove: str) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(table, 1)
        row = QHBoxLayout()
        generate = QPushButton(tr("Generate from Column Grid"))
        generate.clicked.connect(lambda: self.generate())
        row.addWidget(generate)
        if add is not None:
            button = QPushButton(tr(add[0]))
            button.clicked.connect(lambda: add[1]())
            row.addWidget(button)
        drop = QPushButton(tr(remove))
        drop.clicked.connect(lambda: table.removeRow(table.currentRow()))
        row.addWidget(drop)
        row.addStretch(1)
        layout.addLayout(row)
        return page

    def _results_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        inner = QTabWidget()
        self.soil_table = self._result_table(SOIL_HEADERS)
        self.strip_table = self._result_table(STRIP_HEADERS)
        self.shear_table = self._result_table(SHEAR_HEADERS)
        self.punching_table = self._result_table(PUNCHING_HEADERS)
        inner.addTab(self.soil_table, tr("Soil"))
        inner.addTab(self.strip_table, tr("Strip Reinforcement"))
        inner.addTab(self.shear_table, tr("One-Way Shear"))
        inner.addTab(self.punching_table, tr("Two-Way Shear"))
        layout.addWidget(inner, 1)
        self._notes = QLabel()
        self._notes.setWordWrap(True)
        layout.addWidget(self._notes)
        return page

    @staticmethod
    def _result_table(headers: Sequence[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels([_say(h) for h in headers])
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        return table

    # ── the form ─────────────────────────────────────────────────────
    def _pick(self, index: int) -> None:
        if index == self._shown or not self._keep():
            self._picker.setCurrentIndex(self._shown)
            return
        self._shown = index
        self._show(self._mats[index])
        self.check()

    def _show(self, mat: MatDesign) -> None:
        self._name.setText(mat.name)
        for key, field in self._fields.items():
            field.setValue(float(getattr(mat, key)))
        self._size_effect.setChecked(mat.size_effect)
        self._fill_layout(mat.strips, mat.columns)

    def _fill_layout(
        self, strips: Sequence[SlabStripSpec], columns: Sequence[MatColumnSpec]
    ) -> None:
        self._strips.setRowCount(0)
        for strip in strips:
            numbers = (*strip.start, *strip.end, strip.width_left, strip.width_right)
            self._add_row(self._strips, [strip.name, *map(format_float, numbers)])
        self._columns.setRowCount(0)
        joints = {n.id for n in self._project.nodes}
        for column in columns:
            if column.node_id not in joints:
                continue
            label = node_label(self._project.node(column.node_id))
            self._add_row(
                self._columns, [label, format_float(column.c_x), format_float(column.c_y)]
            )
            item = self._columns.item(self._columns.rowCount() - 1, 0)
            if item is not None:
                item.setData(0x0100, column.node_id)

    @staticmethod
    def _add_row(table: QTableWidget, texts: Sequence[str]) -> None:
        row = table.rowCount()
        table.insertRow(row)
        for column, text in enumerate(texts):
            table.setItem(row, column, table_item(text))

    def _add_empty_strip(self) -> None:
        self._add_row(self._strips, [f"S{self._strips.rowCount() + 1}", *["0"] * 6])

    def generate(self) -> None:
        """Strips and columns from the joints of the mat that take load."""
        mat = self._mats[self._shown]
        size = 400.0 * length_scale(UnitSystem.SI_MM_N, self._project.meta.units)
        if self._columns.rowCount():
            size = _number(self._columns, 0, 1) or size
        self._fill_layout(*mat_layout(self._project, mat.elevation, size))

    def mat(self) -> MatDesign:
        """The mat on show, as the form says. ValueError when a cell is not a number."""
        strips = []
        for row in range(self._strips.rowCount()):
            x0, y0, x1, y1, left, right = (_number(self._strips, row, c) for c in range(1, 7))
            if (x0, y0) == (x1, y1) or left + right <= 0.0:
                continue
            item = self._strips.item(row, 0)
            name = item.text() if item is not None else ""
            strips.append(
                SlabStripSpec(
                    name=name, start=(x0, y0), end=(x1, y1), width_left=left, width_right=right,
                    kind="middle" if name.startswith("MS") else "column",
                )
            )  # fmt: skip
        columns = []
        for row in range(self._columns.rowCount()):
            item = self._columns.item(row, 0)
            node = item.data(0x0100) if item is not None else None
            if node is not None:
                columns.append(
                    MatColumnSpec(
                        node_id=node,
                        c_x=_number(self._columns, row, 1),
                        c_y=_number(self._columns, row, 2),
                    )
                )
        data = {
            **self._mats[self._shown].model_dump(),
            **{key: field.value() for key, field in self._fields.items()},
            "name": self._name.text().strip() or "Mat",
            "size_effect": self._size_effect.isChecked(),
            "strips": strips,
            "columns": columns,
        }
        return MatDesign.model_validate(data)

    def _keep(self) -> bool:
        """The form into the mat on show; False (and said) when it cannot be read."""
        if not self._mats:
            return False
        try:
            self._mats[self._shown] = self.mat()
        except ValueError:
            self._summary.setText(
                tr("A strip or a column has a value that is not a positive number.")
            )
            return False
        return True

    def accept(self) -> None:
        if not self._mats or self._keep():
            super().accept()

    # ── checks ───────────────────────────────────────────────────────
    def check(self) -> MatReport | None:
        """Check the mat on show and fill the tables."""
        if not self._keep():
            return None
        report = check_mat(self._project, self._results, self._settings, self._mats[self._shown])
        self._reports[self._shown] = report
        units = self._project.meta.units
        for table, rows, headers in (
            (self.soil_table, _copied(soil_rows, report, units), SOIL_HEADERS),
            (self.strip_table, _copied(strip_rows, report, units), STRIP_HEADERS),
            (self.shear_table, _copied(shear_rows, report, units), SHEAR_HEADERS),
            (self.punching_table, _copied(punching_rows, report, units), PUNCHING_HEADERS),
        ):
            table.setRowCount(0)
            ratio = headers.index("Ratio")
            for values in rows:
                self._add_row(table, [_say(v) for v in values])
                if float(values[ratio]) > self._settings.ratio_limit:
                    for column in range(len(values)):
                        item = table.item(table.rowCount() - 1, column)
                        if item is not None:
                            item.setForeground(QBrush(QColor(tone("error"))))
            table.resizeColumnsToContents()
        self._notes.setText("\n".join(_say(n) for n in report.notes))
        self._summary.setText(
            tr("Largest ratio: {ratio}").format(ratio=format_number(report.worst))
            if report.worst
            else tr("Nothing was checked.") + " " + " ".join(_say(n) for n in report.notes)
        )
        return report

    def find_thickness(self) -> None:
        """Put the thinnest mat that passes in the form."""
        if not self._keep():
            return
        h = needed_thickness(
            self._project, self._results, self._settings, self._mats[self._shown]
        )  # fmt: skip
        if h is None:
            self._summary.setText(
                tr("No thickness up to 4 m passes, or there are no results: run the cases first.")
            )
            return
        self._fields["thickness"].setValue(h)
        self.check()
        self._summary.setText(
            tr(
                "The concrete passes with h = {thickness} under the forces in memory. They change "
                "with the stiffness: give the shells that thickness and run again."
            ).format(thickness=f"{format_number(h)} {self._lab.length}")
        )

    # ── results ──────────────────────────────────────────────────────
    def report(self) -> MatReport | None:
        return self._reports.get(self._shown)

    def settings(self) -> DesignSettings:
        """The design settings with every mat."""
        return self._settings.model_copy(update={"mats": list(self._mats)})


__all__ = ["MatsDialog"]
