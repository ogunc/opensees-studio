"""Design → Bar Bending Schedule: every bar of the designed concrete, ready to cut and bend."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPalette, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QApplication,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.design.bar_shapes import SKETCHES
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.services.bar_schedule import (
    METRIC_STOCK,
    US_STOCK,
    BarSchedule,
    bar_schedule,
    stock_length,
)
from opensees_studio.services.bar_schedule_tables import SHAPE_COLUMN, bending_table, steel_table
from opensees_studio.services.result_tables import ResultTable
from opensees_studio.views.docks.results_panel import ResultTableModel
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog

ICON = QSize(80, 32)
"""Logical size of a shape's sketch."""


def shape_icon(kind: str) -> QIcon:
    """The sketch of a bar shape with its dimension letters, in the text colour."""
    ratio = 2.0
    pixmap = QPixmap(ICON * ratio)
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    drawn = SKETCHES[kind]
    k = ICON.width() / 100.0

    def at(x: float, y: float) -> QPointF:
        return QPointF(x * k, ICON.height() - y * k)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QApplication.palette().color(QPalette.ColorRole.Text), 1.4))
    for line in drawn.lines:
        painter.drawPolyline(QPolygonF([at(*p) for p in line]))
    font = painter.font()
    font.setPixelSize(9)
    painter.setFont(font)
    for letter, x, y in drawn.labels:
        centre = at(x, y)
        box = QRectF(centre.x() - 6.0, centre.y() - 6.0, 12.0, 12.0)
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, letter)
    painter.end()
    return QIcon(pixmap)


class _BendingModel(ResultTableModel):
    """The schedule's table with the sketch of each shape beside its name."""

    def __init__(self, table: ResultTable, schedule: BarSchedule) -> None:
        super().__init__(table)
        self._kinds = [row.shape.kind for row in schedule.rows]
        self._icons = {kind: shape_icon(kind) for kind in set(self._kinds)}

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if (
            role == Qt.ItemDataRole.DecorationRole
            and index.isValid()
            and index.column() == SHAPE_COLUMN
        ):
            return self._icons[self._kinds[index.row()]]
        return super().data(index, role)


class BarScheduleDialog(FittedDialog):
    """The bending schedule and the steel by size; OK keeps the commercial bar length.

    ``export`` writes the two tables it is given to a spreadsheet.
    """

    def __init__(
        self,
        project: Any,
        export: Callable[[list[tuple[str, ResultTable]]], Any] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Bar Bending Schedule"))
        self.setProperty(TOPIC_PROPERTY, "design.bar_schedule")
        self.resize(1080, 620)
        self._project = project
        self._export = export
        self._us = project.meta.units.name.startswith("US_")
        self._factor = 304.8 if self._us else 1000.0
        """mm in the unit of the length field."""
        self.schedule = BarSchedule()

        layout = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Every bar of the designed beams, columns and footings: mark, shape, out-to-out "
                "dimensions, length to cut and mass. File → Export → Drawings prints it with "
                "the same marks on the beam, column and footing sheets."
            )
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        row = QHBoxLayout()
        label = tr("Commercial bar length [ft]:") if self._us else tr("Commercial bar length [m]:")
        row.addWidget(QLabel(label))
        self.stock = FloatField()
        self.stock.setRange(*((10.0, 100.0) if self._us else (3.0, 30.0)))
        self.stock.setValue(stock_length(project) / self._factor)
        self._opened = self.stock.value()
        self.stock.setToolTip(tr("Longer bars are lapped, and the bars to buy are counted in it."))
        self.stock.valueChanged.connect(self._refresh)
        row.addWidget(self.stock)
        self.summary = QLabel()
        row.addWidget(self.summary, 1)
        layout.addLayout(row)

        self.tabs = QTabWidget()
        self.bars_view, self.steel_view = QTableView(), QTableView()
        self.bars_view.setIconSize(ICON)
        self.bars_view.verticalHeader().setDefaultSectionSize(ICON.height() + 4)
        for view in (self.bars_view, self.steel_view):
            view.verticalHeader().setVisible(False)
        self.tabs.addTab(self.bars_view, tr("Bending schedule"))
        self.tabs.addTab(self.steel_view, tr("Steel by bar size"))
        layout.addWidget(self.tabs, 1)
        self.notes = QLabel()
        self.notes.setWordWrap(True)
        layout.addWidget(self.notes)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.export_button = QPushButton(tr("Export Spreadsheet…"))
        self.export_button.setToolTip(tr("Both tables to an XLSX or ODS file."))
        self.export_button.clicked.connect(self._on_export)
        buttons.addButton(self.export_button, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._refresh()

    def _refresh(self) -> None:
        self.schedule = bar_schedule(self._project, self.stock.value() * self._factor)
        self._bars = bending_table(self.schedule, tr)
        self._steel = steel_table(self.schedule, tr)
        self._models = (_BendingModel(self._bars, self.schedule), ResultTableModel(self._steel))
        for view, model in zip((self.bars_view, self.steel_view), self._models, strict=True):
            view.setModel(model)
            view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        found = bool(self.schedule.rows)
        self.export_button.setEnabled(found and self._export is not None)
        if found:
            self.summary.setText(
                tr("{marks} marks, {pieces} bars, {mass} kg").format(
                    marks=len(self.schedule.rows),
                    pieces=sum(r.total for r in self.schedule.rows),
                    mass=f"{self.schedule.mass:,.0f}",
                )
            )
            self.notes.setText("\n".join([*self._bars.notes, *self._steel.notes]))
        else:
            self.summary.setText("")
            self.notes.setText(
                tr(
                    "No designed bars yet: run Design → Concrete Reinforcement Design or "
                    "Design → Footings and accept the result."
                )
            )

    def _on_export(self) -> None:
        if self._export is not None:
            self._export(
                [(tr("Bending schedule"), self._bars), (tr("Steel by bar size"), self._steel)]
            )

    def settings(self) -> DesignSettings:
        """The project's design settings with the commercial bar length."""
        settings = self._project.design or DesignSettings()
        if self.stock.value() == self._opened:
            return settings
        length = self.stock.value() * self._factor
        if abs(length - stock_length(self._project)) < 1e-6:
            return settings
        default = US_STOCK if self._us else METRIC_STOCK
        value = (
            None
            if abs(length - default) < 1e-6
            else length * length_scale(UnitSystem.SI_MM_N, self._project.meta.units)
        )
        return settings.model_copy(update={"bar_stock_length": value})


__all__ = ["BarScheduleDialog", "shape_icon"]
