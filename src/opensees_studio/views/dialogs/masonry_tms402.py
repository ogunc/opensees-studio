"""Masonry → Reinforced Walls: the TMS 402 strength design of the reinforced walls.

The top holds the masonry and the class of the walls
(``core.masonry.tms402_model.Tms402Settings``); the table below it the bars of
each reinforced wall, editable in place. Every change runs the check again
(``core.masonry.tms402_check``) with the storey forces of the simplified check
(Masonry → Simplified Check, whose data this dialog does not change). The
result shows one row per wall, storey and direction. Save Report writes the
memory in the interface language. OK keeps the data in the project.
"""

from __future__ import annotations

import math
from pathlib import Path

from pydantic import ValidationError
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import Project
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.masonry.simplified import (
    SimplifiedCheckError,
    SimplifiedCheckSettings,
)
from opensees_studio.core.masonry.tms402_check import Tms402Check, Tms402Error, tms402_check
from opensees_studio.core.masonry.tms402_model import Tms402Settings, WallReinforcement
from opensees_studio.core.masonry.tms402_report import build_tms402_report
from opensees_studio.core.number_format import format_number, shown_number
from opensees_studio.core.seismic_codes import ElfError
from opensees_studio.core.units import labels_for
from opensees_studio.views.dialogs.masonry_simplified import REPORT_FILTERS, REPORT_SUFFIXES
from opensees_studio.views.float_field import FloatField, format_float, parse_float
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.screen_fit import FittedDialog, MessageArea
from opensees_studio.views.table_copy import table_item

#: Columns of the bars table, after the wall's name: the WallReinforcement fields.
BAR_FIELDS = (
    "vertical_area_mm2",
    "vertical_spacing_mm",
    "end_area_mm2",
    "horizontal_area_mm2",
    "horizontal_spacing_mm",
    "cover_mm",
)


class ReinforcedWallsDialog(FittedDialog):
    """The data and the result of the TMS 402 design of the reinforced walls."""

    def __init__(self, project: Project, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Reinforced Masonry Walls (TMS 402)")
        self.setProperty(TOPIC_PROPERTY, "masonry.reinforced_walls")
        self._project = project
        self._loading = True
        self._result: Tms402Check | None = None
        self._base = project.masonry_check or SimplifiedCheckSettings()
        settings = self._base.tms402 or Tms402Settings()
        self._walls = [w for w in project.masonry_walls if w.kind == "reinforced"]
        labels = labels_for(project.meta.units)
        self._length, self._force = labels.length, labels.force

        root = QVBoxLayout(self)
        data = QGroupBox("Masonry")
        form = QFormLayout(data)
        self.unit = QComboBox()
        self.unit.addItem(tr("Concrete masonry units"), "concrete")
        self.unit.addItem(tr("Clay masonry units"), "clay")
        self.unit.setCurrentIndex(max(self.unit.findData(settings.unit), 0))
        form.addRow("Units:", self.unit)
        self.fm = _field(settings.fm_mpa, "MPa")
        form.addRow("f'm:", self.fm)
        self.fy = _field(settings.fy_mpa, "MPa")
        form.addRow("fy:", self.fy)
        self.wall_class = QComboBox()
        self.wall_class.addItem(tr("Ordinary reinforced"), "ordinary")
        self.wall_class.addItem(tr("Intermediate reinforced"), "intermediate")
        self.wall_class.addItem(tr("Special reinforced"), "special")
        self.wall_class.setCurrentIndex(max(self.wall_class.findData(settings.wall_class), 0))
        form.addRow("Shear wall class:", self.wall_class)
        self.grouting = QComboBox()
        self.grouting.addItem(tr("Grouted solid"), "full")
        self.grouting.addItem(tr("Partially grouted"), "partial")
        self.grouting.setCurrentIndex(max(self.grouting.findData(settings.grouting), 0))
        form.addRow("Grouting:", self.grouting)
        self.live_factor = _field(settings.live_factor, "")
        form.addRow("Live load factor with E:", self.live_factor)
        self.compression_steel = QCheckBox("Count bars in compression")
        self.compression_steel.setChecked(settings.compression_steel)
        form.addRow(self.compression_steel)
        root.addWidget(data)

        bars = QGroupBox("Bars of each wall")
        bars_box = QVBoxLayout(bars)
        self.bars = QTableWidget(len(self._walls), 1 + len(BAR_FIELDS))
        self.bars.setHorizontalHeaderLabels(
            [
                tr("Wall"),
                tr("Vertical bar [mm²]"),
                tr("Vertical spacing [mm]"),
                tr("End bar [mm²]"),
                tr("Horizontal bar [mm²]"),
                tr("Horizontal spacing [mm]"),
                tr("Cover [mm]"),
            ]
        )
        self.bars.verticalHeader().setVisible(False)
        self.bars.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        for r, wall in enumerate(self._walls):
            name = QTableWidgetItem(wall.name or f"Wall {wall.id}")
            name.setFlags(name.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.bars.setItem(r, 0, name)
            spec = settings.reinforcement(wall.id)
            for c, key in enumerate(BAR_FIELDS, start=1):
                self.bars.setItem(r, c, QTableWidgetItem(format_float(getattr(spec, key))))
        bars_box.addWidget(self.bars)
        root.addWidget(bars)

        self.results = QTableWidget(0, 12)
        f, m = self._force, f"{self._force}·{self._length}"
        self.results.setHorizontalHeaderLabels(
            [
                tr("Wall"),
                tr("Storey"),
                tr("Dir."),
                f"0.9D [{f}]",
                f"Mu [{m}]",
                f"φMn [{m}]",
                "Mu/φMn",
                "Pu/φPn",
                f"Vu,d [{f}]",
                f"φVn [{f}]",
                "Vu,d/φVn",
                tr("Status"),
            ]
        )
        self.results.verticalHeader().setVisible(False)
        self.results.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.results.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        root.addWidget(self.results, 1)

        self.message = MessageArea()
        root.addWidget(self.message)
        box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.report_button = box.addButton("Save Report…", QDialogButtonBox.ButtonRole.ActionRole)
        self.report_button.clicked.connect(self._on_report)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        root.addWidget(box)
        self.ok_button = box.button(QDialogButtonBox.StandardButton.Ok)

        for combo in (self.unit, self.wall_class, self.grouting):
            combo.currentIndexChanged.connect(self._refresh)
        for field in (self.fm, self.fy, self.live_factor):
            field.valueChanged.connect(self._refresh)
        self.compression_steel.toggled.connect(self._refresh)
        self.bars.itemChanged.connect(self._refresh)
        self._loading = False
        self._refresh()

    # ── the data ────────────────────────────────────────────────────
    def tms402(self) -> Tms402Settings:
        """The data as the form says (``ValueError`` when it cannot be)."""
        walls: list[WallReinforcement] = []
        default = WallReinforcement()
        for r, wall in enumerate(self._walls):
            values: dict[str, float] = {}
            for c, key in enumerate(BAR_FIELDS, start=1):
                item = self.bars.item(r, c)
                values[key] = parse_float(item.text() if item is not None else "")
            spec = WallReinforcement(wall_id=wall.id, **values)
            if spec.model_copy(update={"wall_id": None}) != default:
                walls.append(spec)
        try:
            return Tms402Settings(
                unit=self.unit.currentData(),
                fm_mpa=self.fm.value(),
                fy_mpa=self.fy.value(),
                wall_class=self.wall_class.currentData(),
                grouting=self.grouting.currentData(),
                compression_steel=self.compression_steel.isChecked(),
                live_factor=self.live_factor.value(),
                walls=walls,
            )
        except ValidationError as exc:
            raise ValueError(str(exc)) from exc

    def settings(self) -> SimplifiedCheckSettings:
        """The masonry check settings with this dialog's data in them."""
        return self._base.model_copy(update={"tms402": self.tms402()})

    def check(self) -> Tms402Check | None:
        return self._result

    def _refresh(self, *_args: object) -> None:
        if self._loading:
            return
        try:
            settings = self.settings()
            self._result = tms402_check(
                self._project.masonry_walls, settings, self._project.meta.units
            )
        except (ValueError, SimplifiedCheckError, Tms402Error, ElfError) as exc:
            self._result = None
            self.results.setRowCount(0)
            self.message.show_message(str(exc), "error")
            self.report_button.setEnabled(False)
            self.ok_button.setEnabled(not isinstance(exc, ValueError) or bool(self._walls))
            return
        self.message.clear_message()
        self.report_button.setEnabled(True)
        self.ok_button.setEnabled(True)
        self.results.setRowCount(0)
        for r, w in enumerate(self._result.walls):
            self.results.insertRow(r)
            cells = [
                w.name,
                str(w.storey),
                "XY"[w.direction],
                shown_number(w.pu_min),
                shown_number(w.mu),
                shown_number(w.phi_mn),
                _ratio(w.ratio_flexure),
                _ratio(w.ratio_axial),
                shown_number(w.vu_design),
                shown_number(w.phi_vn),
                _ratio(w.ratio_shear),
                tr("Met") if w.passes else tr("Not met"),
            ]
            for c, text in enumerate(cells):
                item = table_item(text)
                if c == 11:
                    item.setForeground(QColor("#2ca02c" if w.passes else "#d62728"))
                self.results.setItem(r, c, item)
        failing = [w.name for w in self._result.walls if not w.passes]
        if failing:
            self.message.show_message(
                tr("Walls that fail: {walls}.").format(walls=", ".join(dict.fromkeys(failing))),
                "warning",
            )

    # ── the report ──────────────────────────────────────────────────
    def _on_report(self) -> None:
        if self._result is None:
            return
        path, chosen = QFileDialog.getSaveFileName(
            self, tr("Save Report"), "reinforced-masonry-walls.pdf", ";;".join(REPORT_FILTERS)
        )
        if not path:
            return
        target = Path(path)
        if target.suffix.lower() not in (".pdf", ".html", ".htm", ".md"):
            target = target.with_suffix(REPORT_SUFFIXES.get(chosen, ".pdf"))
        try:
            self.save_report(target)
        except OSError as exc:
            self.message.show_message(str(exc), "error")
            return
        self.message.show_message(tr("Report saved: {path}").format(path=str(target)))

    def save_report(self, path: Path) -> Path:
        """Write the memory to ``path`` (PDF, HTML or Markdown by its suffix)."""
        assert self._result is not None
        language = "es" if current_language() == "es" else "en"
        report = build_tms402_report(
            self._result,
            self._project.meta.units,
            language,
            project_name=self._project.meta.name,
        )
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            from opensees_studio.views.report_pdf import write_pdf

            return write_pdf(report.html(), path)
        if suffix in (".html", ".htm"):
            path.write_text(report.html(), encoding="utf-8")
        else:
            path.write_text(report.markdown(), encoding="utf-8")
        return path


def _field(value: float, suffix: str) -> FloatField:
    box = FloatField()
    box.setRange(1e-9, 1e9)
    box.setSuffix(f" {suffix}" if suffix else "")
    box.setValue(value)
    return box


def _ratio(value: float) -> str:
    return "∞" if math.isinf(value) else format_number(value)


__all__ = ["ReinforcedWallsDialog"]
