"""Design → Moment Connections: AISC 358-22 end plates (Ch. 6) and WUF-W (Ch. 8).

The list on top is the project's ``moment_connections``; the form below adds
or edits one, and Check runs :func:`services.moment_connection_check.moment_connection_results`
over the list as it stands (with the results of this session for the gravity
shear) and shows every limit state of the selected connection.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTableView,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.aisc import SOURCE_UNITS
from opensees_studio.core.design.moment_connections import EndPlateConnection, WufWConnection
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.labels import element_label
from opensees_studio.core.units import length_scale
from opensees_studio.services.moment_connection_check import (
    DETAIL_HEADERS,
    SUMMARY_HEADERS,
    MomentConnectionResult,
    connection_label,
    detail_rows,
    moment_connection_results,
    summary_rows,
)
from opensees_studio.services.result_tables import ResultTable
from opensees_studio.services.steel_design import shape_in_units
from opensees_studio.views.docks.results_panel import ResultTableModel
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import table_item

Connection = EndPlateConnection | WufWConnection


def _field(value: float = 0.0) -> FloatField:
    field = FloatField()
    field.setRange(0.0, 1e12)
    field.setValue(value)
    return field


def _optional(field: FloatField) -> float | None:
    """A field left at 0 means "the default"."""
    value = field.value()
    return value if value > 0.0 else None


class MomentConnectionsDialog(FittedDialog):
    """Lists, adds, edits, removes and checks end-plate and WUF-W connections."""

    def __init__(
        self, project: Any, results: Mapping[int, Any], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._results = results
        self._items: list[Connection] = [c.model_copy() for c in project.moment_connections]
        self._checked: list[MomentConnectionResult] = []
        self._inch = length_scale(SOURCE_UNITS, project.meta.units)
        self.setWindowTitle("Moment Connections (AISC 358-22)")
        self.setProperty(TOPIC_PROPERTY, "design.moment_connections")
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Bolted extended end plates (4E, 4ES, 8ES, AISC 358-22 Chapter 6) and welded "
                "unreinforced flange-welded web connections (WUF-W, Chapter 8). A field left "
                "at 0 takes its default."
            )
        )
        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(["Connection", "Type", "Beam", "Column"])
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.setMinimumHeight(110)
        self._table.itemSelectionChanged.connect(self._load_selected)
        layout.addWidget(self._table)

        top = QFormLayout()
        self._type = QComboBox()
        self._type.addItem(tr("Extended end plate (Chapter 6)"), "end_plate")
        self._type.addItem(tr("WUF-W (Chapter 8)"), "wuf_w")
        top.addRow("Type:", self._type)
        self._beam = QComboBox()
        self._column = QComboBox()
        coords = {n.id: n.coords for n in project.nodes}
        for element in project.elements:
            if isinstance(element, FRAME_ELEMENT_CLASSES):
                self._beam.addItem(element_label(element), element.id)
                self._column.addItem(element_label(element), element.id)
                i, j = (coords.get(n, (0.0, 0.0, 0.0)) for n in element.nodes[:2])
                rise = abs(j[2] - i[2])
                run = abs(j[0] - i[0]) + abs(j[1] - i[1])
                target = self._column if rise > run else self._beam
                if target.property("picked") is None:
                    target.setProperty("picked", True)
                    target.setCurrentIndex(target.count() - 1)
        top.addRow("Beam element:", self._beam)
        top.addRow("Column element:", self._column)
        layout.addLayout(top)

        self._pages = QStackedWidget()
        self._pages.addWidget(self._end_plate_page())
        self._pages.addWidget(self._wuf_page())
        self._type.currentIndexChanged.connect(self._pages.setCurrentIndex)
        layout.addWidget(self._pages)

        row = QHBoxLayout()
        for text, slot in (
            ("Add", self._add),
            ("Update selected", self._update),
            ("Remove selected", self._remove),
            ("&Check", self.check),
        ):
            button = QPushButton(text)
            button.clicked.connect(slot)
            row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)
        self._summary = QTableView()
        self._summary.setMinimumHeight(90)
        layout.addWidget(self._summary)
        self._detail = QTableView()
        self._detail.setMinimumHeight(160)
        layout.addWidget(self._detail, 1)
        self._notes = QLabel()
        self._notes.setWordWrap(True)
        layout.addWidget(self._notes)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._beam.currentIndexChanged.connect(self._prefill)
        self._refresh()
        self._prefill()

    # ── form pages ───────────────────────────────────────────────────
    def _end_plate_page(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self._kind = QComboBox()
        for kind in ("4E", "4ES", "8ES"):
            self._kind.addItem(kind, kind)
        form.addRow("Configuration:", self._kind)
        self._bp = _field()
        form.addRow("End plate width bp:", self._bp)
        self._tp = _field()
        form.addRow("End plate thickness tp:", self._tp)
        self._g = _field()
        form.addRow("Gage g:", self._g)
        self._pfi = _field()
        form.addRow("Inner pitch pfi:", self._pfi)
        self._pfo = _field()
        form.addRow("Outer pitch pfo:", self._pfo)
        self._de = _field()
        form.addRow("Edge distance de:", self._de)
        self._pb = _field()
        form.addRow("Bolt row spacing pb (8ES):", self._pb)
        self._db = _field()
        form.addRow("Bolt diameter db:", self._db)
        self._group = QComboBox()
        self._group.addItem("A490 (Group 150)", "A490")
        self._group.addItem("A325 (Group 120)", "A325")
        form.addRow("Bolts:", self._group)
        self._threads_excluded = QCheckBox("Threads excluded from the shear planes")
        form.addRow(self._threads_excluded)
        self._ts = _field()
        form.addRow("Stiffener thickness ts (4ES, 8ES):", self._ts)
        self._tcp = _field()
        form.addRow("Column continuity plates tcp:", self._tcp)
        self._weld = _field()
        form.addRow("Flange fillet leg w:", self._weld)
        return page

    def _wuf_page(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self._plate_t = _field()
        form.addRow("Single plate thickness:", self._plate_t)
        self._plate_h = _field()
        form.addRow("Single plate height hp:", self._plate_h)
        self._plate_weld = _field()
        form.addRow("Plate-to-column fillet leg:", self._plate_weld)
        return page

    # ── list editing ─────────────────────────────────────────────────
    def _beam_shape(self) -> Any:
        element = next(
            (e for e in self._project.elements if e.id == self._beam.currentData()), None
        )
        section = next(
            (s for s in self._project.sections if s.id == getattr(element, "section_id", -1)),
            None,
        )
        try:
            return shape_in_units(getattr(section, "name", "") or "", self._project.meta.units)
        except (KeyError, ValueError):
            return None

    def _prefill(self) -> None:
        """Suggest a 4E plate inside Table 6.1 for the selected beam (only empty fields)."""
        inch = self._inch
        shape = self._beam_shape()
        bf = float(getattr(shape, "bf", 8.0 * inch))
        defaults = (
            (self._bp, round((bf + inch) / (0.5 * inch)) * 0.5 * inch),
            (self._tp, 1.0 * inch),
            (self._g, 5.5 * inch),
            (self._pfi, 2.0 * inch),
            (self._pfo, 2.0 * inch),
            (self._de, 1.5 * inch),
            (self._db, 1.0 * inch),
        )
        for field, value in defaults:
            if field.value() <= 0.0:
                field.setValue(value)

    def _candidate(self) -> Connection | None:
        beam_id, column_id = self._beam.currentData(), self._column.currentData()
        if beam_id is None or column_id is None or beam_id == column_id:
            QMessageBox.warning(self, "Moment Connections", tr("Pick a beam and a column."))
            return None
        common = {
            "id": max((c.id for c in self._items), default=0) + 1,
            "beam_element_id": beam_id,
            "column_element_id": column_id,
        }
        try:
            if self._type.currentData() == "wuf_w":
                return WufWConnection(
                    **common,
                    plate_thickness=_optional(self._plate_t),
                    plate_height=_optional(self._plate_h),
                    weld_leg=_optional(self._plate_weld),
                )
            return EndPlateConnection(
                **common,
                kind=self._kind.currentData(),
                bp=self._bp.value(),
                tp=self._tp.value(),
                g=self._g.value(),
                pfi=self._pfi.value(),
                pfo=self._pfo.value(),
                de=self._de.value(),
                pb=_optional(self._pb),
                db=self._db.value(),
                bolt_group=self._group.currentData(),
                threads_excluded=self._threads_excluded.isChecked(),
                ts=_optional(self._ts),
                tcp=_optional(self._tcp),
                weld_leg=_optional(self._weld),
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Moment Connections", str(exc))
            return None

    def _add(self) -> None:
        connection = self._candidate()
        if connection is not None:
            self._items.append(connection)
            self._refresh()

    def _update(self) -> None:
        row = self._table.currentRow()
        connection = self._candidate() if row >= 0 else None
        if connection is not None:
            connection.id = self._items[row].id
            connection.name = self._items[row].name
            self._items[row] = connection
            self._refresh()

    def _remove(self) -> None:
        row = self._table.currentRow()
        if row >= 0:
            del self._items[row]
            self._refresh()

    def _refresh(self) -> None:
        labels = {e.id: element_label(e) for e in self._project.elements}
        self._table.setRowCount(len(self._items))
        for row, item in enumerate(self._items):
            kind = item.kind if isinstance(item, EndPlateConnection) else "WUF-W"
            values = (
                connection_label(item),
                kind,
                labels.get(item.beam_element_id, str(item.beam_element_id)),
                labels.get(item.column_element_id, str(item.column_element_id)),
            )
            for column, value in enumerate(values):
                self._table.setItem(row, column, table_item(value))

    def _load_selected(self) -> None:
        row = self._table.currentRow()
        if row < 0 or row >= len(self._items):
            return
        item = self._items[row]
        self._type.setCurrentIndex(self._type.findData(item.type))
        for combo, value in (
            (self._beam, item.beam_element_id),
            (self._column, item.column_element_id),
        ):
            index = combo.findData(value)
            if index >= 0:
                combo.setCurrentIndex(index)
        if isinstance(item, EndPlateConnection):
            self._kind.setCurrentIndex(self._kind.findData(item.kind))
            values: tuple[tuple[FloatField, float], ...] = (
                (self._bp, item.bp),
                (self._tp, item.tp),
                (self._g, item.g),
                (self._pfi, item.pfi),
                (self._pfo, item.pfo),
                (self._de, item.de),
                (self._pb, item.pb or 0.0),
                (self._db, item.db),
                (self._ts, item.ts or 0.0),
                (self._tcp, item.tcp or 0.0),
                (self._weld, item.weld_leg or 0.0),
            )
            for field, amount in values:
                field.setValue(amount)
            self._group.setCurrentIndex(self._group.findData(item.bolt_group))
            self._threads_excluded.setChecked(item.threads_excluded)
        else:
            self._plate_t.setValue(item.plate_thickness or 0.0)
            self._plate_h.setValue(item.plate_height or 0.0)
            self._plate_weld.setValue(item.weld_leg or 0.0)
        self._show_detail(row)

    # ── check ────────────────────────────────────────────────────────
    def check(self) -> list[MomentConnectionResult]:
        """Run the checks over the list as it stands."""
        project = self._project.model_copy(update={"moment_connections": self.connections()})
        self._checked = moment_connection_results(project, self._results)
        table = ResultTable("Moment connections", SUMMARY_HEADERS, summary_rows(self._checked))
        self._summary.setModel(ResultTableModel(table))
        self._show_detail(max(self._table.currentRow(), 0))
        return self._checked

    def _show_detail(self, row: int) -> None:
        if not 0 <= row < len(self._checked):
            return
        result = self._checked[row]
        table = ResultTable(result.label, DETAIL_HEADERS, detail_rows(result))
        self._detail.setModel(ResultTableModel(table))
        self._notes.setText(" ".join(result.notes))

    def connections(self) -> list[Connection]:
        """The connections as the dialog shows them."""
        return [item.model_copy() for item in self._items]
