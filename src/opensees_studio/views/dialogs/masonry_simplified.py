"""Masonry → Simplified Check: the quick check of the walls with the NTC-M 2023 method.

The left side holds the data (``SimplifiedCheckSettings``: the masonry, the
floor loads, the earthquake); every change runs the check again
(``core.masonry.simplified``). The right side shows the seismic coefficient and
base shear, one row per storey with the ratio of each direction, every wall
with its effective area, load, demand and strength, and the conditions of the
method with their clause. With Propose Horizontal Reinforcement ticked, a wall
whose masonry falls short gets bars in its joints (NTC-M 12.4.3.3,
``core.masonry.joint_reinforcement``), shown in its row with VsR. Save Report writes the memory (Markdown) in the
interface language. OK keeps the data in the project.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import ValidationError
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QSplitter,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import Project
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.masonry.joint_reinforcement import TEMPLATES as JOINT_TEMPLATES
from opensees_studio.core.masonry.simplified import (
    REDUCED_CODES,
    SimplifiedCheck,
    SimplifiedCheckError,
    SimplifiedCheckSettings,
    simplified_check,
)
from opensees_studio.core.masonry.simplified_report import build_simplified_report
from opensees_studio.core.number_format import fill, format_number
from opensees_studio.core.seismic_codes import SEISMIC_CODES, ElfError, seismic_code
from opensees_studio.core.units import labels_for
from opensees_studio.views.float_field import FloatField, format_float, parse_float
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.screen_fit import FittedDialog, MessageArea
from opensees_studio.views.table_copy import enable_full_copy, rounded, table_item

#: Save Report's file types, and the suffix each one gives a name without one.
REPORT_FILTERS = ("PDF (*.pdf)", "HTML (*.html)", "Markdown (*.md)")
REPORT_SUFFIXES = dict(zip(REPORT_FILTERS, (".pdf", ".html", ".md"), strict=True))
STATUS_COLOURS = {"ok": "#2ca02c", "fails": "#d62728", "confirm": "#ff7f0e"}


def _status_text(status: str) -> str:
    return {"ok": tr("Met"), "fails": tr("Not met"), "confirm": tr("Confirm")}[status]


def _table(columns: list[str]) -> QTableWidget:
    table = QTableWidget(0, len(columns))
    table.setHorizontalHeaderLabels(columns)
    table.verticalHeader().setVisible(False)
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    return table


def _fill(table: QTableWidget, rows: list[list[str]]) -> None:
    table.setRowCount(0)
    enable_full_copy(table)
    for r, values in enumerate(rows):
        table.insertRow(r)
        for c, text in enumerate(values):
            table.setItem(r, c, table_item(text))


class SimplifiedCheckDialog(FittedDialog):
    """The data and the result of the masonry simplified check."""

    def __init__(self, project: Project, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Masonry Simplified Check")
        self.setProperty(TOPIC_PROPERTY, "masonry.simplified_check")
        self._project = project
        self._loading = True
        self._result: SimplifiedCheck | None = None
        settings = project.masonry_check or SimplifiedCheckSettings()
        self._initial = settings
        labels = labels_for(project.meta.units)
        self._length, self._force = labels.length, labels.force

        root = QVBoxLayout(self)
        splitter = QSplitter()
        # ── the data ──
        data = QWidget()
        data_box = QVBoxLayout(data)
        data_box.setContentsMargins(0, 0, 0, 0)
        masonry = QGroupBox("Masonry and loads")
        form = QFormLayout(masonry)

        def field(value: float, suffix: str, low: float = 1e-9) -> FloatField:
            box = FloatField()
            box.setRange(low, 1e9)
            box.setSuffix(f" {suffix}" if suffix else "")
            box.setValue(value)
            box.valueChanged.connect(self._refresh)
            return box

        self.vm_field = field(settings.vm_mpa, "MPa")
        self.vm_field.setToolTip("NTC-M Table 12.2.3.2.2: 0.2 MPa for the usual pieces.")
        self.fr_field = field(settings.fr, "")
        self.gamma_field = field(settings.unit_weight_kn_m3, "kN/m³")
        self.dead_field = field(settings.floor_dead_kpa, "kPa", 0.0)
        self.live_field = field(settings.floor_live_kpa, "kPa", 0.0)
        self.roof_live_field = field(settings.roof_live_kpa, "kPa", 0.0)
        self.factor_field = field(settings.load_factor, "")
        self.areas_edit = QLineEdit("; ".join(format_float(a) for a in settings.floor_areas_m2))
        self.areas_edit.setPlaceholderText("Plan rectangle of the walls")
        self.areas_edit.setToolTip("Floor area of each storey in m², lowest first, separated by ;")
        self.areas_edit.textChanged.connect(self._refresh)
        self.rigid_check = QCheckBox("Floors and roof are rigid slabs")
        self.rigid_check.setChecked(settings.rigid_floors)
        self.rigid_check.toggled.connect(self._refresh)
        form.addRow("v'm:", self.vm_field)
        form.addRow("FR:", self.fr_field)
        form.addRow("Masonry unit weight:", self.gamma_field)
        form.addRow("Floor dead load:", self.dead_field)
        form.addRow("Floor live load with earthquake:", self.live_field)
        form.addRow("Roof live load with earthquake:", self.roof_live_field)
        form.addRow("Floor areas [m²]:", self.areas_edit)
        form.addRow("Seismic load factor:", self.factor_field)
        form.addRow(self.rigid_check)
        data_box.addWidget(masonry)

        quake = QGroupBox("Earthquake")
        qform = QFormLayout(quake)
        self.code_combo = QComboBox()
        for key, code in SEISMIC_CODES.items():
            self.code_combo.addItem(code.label, key)
        self.code_combo.setCurrentIndex(max(self.code_combo.findData(settings.seismic_code), 0))
        self.code_combo.currentIndexChanged.connect(self._refresh)
        self.reduced_check = QCheckBox("Reduced coefficient of the simplified method")
        self.reduced_check.setToolTip(
            "RNC-07 Art. 31, Table 3: c_R by zone, soil, height and kind of piece; it "
            "already holds the reductions for ductility and overstrength."
        )
        self.reduced_check.setChecked(settings.reduced_coefficient)
        self.reduced_check.toggled.connect(self._refresh)
        self.hollow_check = QCheckBox("Hollow pieces")
        self.hollow_check.setChecked(settings.hollow_pieces)
        self.hollow_check.toggled.connect(self._refresh)
        self.a0_field = field(settings.a0, "g")
        self.soil_edit = QLineEdit(settings.soil)
        self.soil_edit.textChanged.connect(self._refresh)
        self.group_edit = QLineEdit(settings.importance_class)
        self.group_edit.textChanged.connect(self._refresh)
        self.r_field = field(settings.r, "")
        self.period_field = field(settings.period, "s")
        self.sds_field = field(settings.sds, "g", 0.0)
        self.sd1_field = field(settings.sd1, "g", 0.0)
        self.manual_check = QCheckBox("Give the seismic coefficient c:")
        self.manual_check.setChecked(settings.coefficient is not None)
        self.manual_check.toggled.connect(self._refresh)
        self.c_field = field(settings.coefficient or 0.3, "")
        qform.addRow("Seismic code:", self.code_combo)
        qform.addRow(self.reduced_check)
        qform.addRow(self.hollow_check)
        qform.addRow("a0:", self.a0_field)
        qform.addRow("Soil:", self.soil_edit)
        qform.addRow("Group / category:", self.group_edit)
        qform.addRow("Q or R:", self.r_field)
        qform.addRow("Period T:", self.period_field)
        qform.addRow("SDS:", self.sds_field)
        qform.addRow("SD1:", self.sd1_field)
        manual = QHBoxLayout()
        manual.addWidget(self.manual_check)
        manual.addWidget(self.c_field, 1)
        qform.addRow(manual)
        data_box.addWidget(quake)

        steel = QGroupBox("Horizontal reinforcement")
        sform = QFormLayout(steel)
        self.reinforce_check = QCheckBox(
            "Propose horizontal reinforcement where the masonry falls short"
        )
        self.reinforce_check.setToolTip(
            "NTC-M 2023 12.4.3.3: the minimum bars in the joints (ph fyh ≥ 0.3 MPa, "
            "6.5.3.3) add VsR = 0.1 FR AT with solid pieces or 0.05 FR AT with hollow ones."
        )
        self.reinforce_check.setChecked(settings.horizontal_reinforcement)
        self.reinforce_check.toggled.connect(self._refresh)
        self.fyh_field = field(settings.fyh_mpa, "MPa")
        self.fyh_field.setToolTip("Corrugated bars or wires, at most 600 MPa (6.5.3.1.3).")
        self.bar_field = field(settings.bar_diameter_mm, "mm")
        self.bar_field.setToolTip("From 3.5 mm to three quarters of the joint (4.2.2.2).")
        self.course_field = field(settings.course_mm, "mm")
        self.course_field.setToolTip("Height of one course: the piece plus its joint.")
        self.joint_field = field(settings.joint_mm, "mm")
        sform.addRow(self.reinforce_check)
        sform.addRow("Bar yield stress fyh:", self.fyh_field)
        sform.addRow("Bar diameter:", self.bar_field)
        sform.addRow("Course height:", self.course_field)
        sform.addRow("Joint thickness:", self.joint_field)
        data_box.addWidget(steel)
        data_box.addStretch(1)
        splitter.addWidget(data)

        # ── the result ──
        result = QWidget()
        result_box = QVBoxLayout(result)
        result_box.setContentsMargins(0, 0, 0, 0)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        result_box.addWidget(self.summary)
        self.storeys = _table(
            [
                "Storey",
                f"Floor [{self._length}]",
                f"W [{self._force}]",
                f"Vu [{self._force}]",
                "Ratio X",
                "Ratio Y",
            ]
        )
        result_box.addWidget(self.storeys)
        self.walls_columns = [
            "Storey",
            "Direction",
            "Wall",
            f"L [{self._length}]",
            f"H [{self._length}]",
            "FAE",
            f"AE [{self._length}²]",
            f"P [{self._force}]",
            f"Vu [{self._force}]",
            f"VmR [{self._force}]",
            f"VsR [{self._force}]",
            "Ratio",
            "Horizontal reinforcement",
        ]
        self.walls = _table(self.walls_columns)
        result_box.addWidget(self.walls, 2)
        self.conditions = _table(["Status", "Clause", "Condition"])
        self.conditions.horizontalHeader().setStretchLastSection(True)
        result_box.addWidget(self.conditions, 1)
        splitter.addWidget(result)
        splitter.setStretchFactor(1, 2)
        root.addWidget(splitter, 1)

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
        self._loading = False
        self._refresh()

    # ── the data ────────────────────────────────────────────────────
    def settings(self) -> SimplifiedCheckSettings:
        """The data as the form says (``ValueError`` when it cannot be)."""
        text = self.areas_edit.text()
        try:
            areas = [parse_float(part) for part in text.split(";") if part.strip()]
        except ValueError as exc:
            raise ValueError(tr("Floor areas: write numbers separated by ;")) from exc
        try:
            return SimplifiedCheckSettings(
                vm_mpa=self.vm_field.value(),
                fr=self.fr_field.value(),
                unit_weight_kn_m3=self.gamma_field.value(),
                floor_dead_kpa=self.dead_field.value(),
                floor_live_kpa=self.live_field.value(),
                roof_live_kpa=self.roof_live_field.value(),
                floor_areas_m2=areas,
                load_factor=self.factor_field.value(),
                rigid_floors=self.rigid_check.isChecked(),
                seismic_code=self.code_combo.currentData(),
                coefficient=self.c_field.value() if self.manual_check.isChecked() else None,
                reduced_coefficient=self.reduced_check.isChecked(),
                hollow_pieces=self.hollow_check.isChecked(),
                a0=self.a0_field.value(),
                soil=self.soil_edit.text().strip(),
                importance_class=self.group_edit.text().strip(),
                r=self.r_field.value(),
                period=self.period_field.value(),
                sds=self.sds_field.value(),
                sd1=self.sd1_field.value(),
                regularity=self._initial.regularity,
                horizontal_reinforcement=self.reinforce_check.isChecked(),
                fyh_mpa=self.fyh_field.value(),
                bar_diameter_mm=self.bar_field.value(),
                course_mm=self.course_field.value(),
                joint_mm=self.joint_field.value(),
            )
        except ValidationError as exc:
            raise ValueError("; ".join(str(e["msg"]) for e in exc.errors())) from exc

    def check(self) -> SimplifiedCheck | None:
        """The result for the data on screen, or None when it cannot be computed."""
        return self._result

    # ── the check ───────────────────────────────────────────────────
    def _sync_fields(self) -> None:
        key = self.code_combo.currentData()
        a0 = seismic_code(key).hazard == "a0"
        manual = self.manual_check.isChecked()
        has_table = key in REDUCED_CODES and not manual
        self.reduced_check.setEnabled(has_table)
        reduced = has_table and self.reduced_check.isChecked()
        self.hollow_check.setEnabled(reduced)
        for widget in (self.a0_field, self.soil_edit):
            widget.setEnabled(a0 and not manual)
        for widget in (self.sds_field, self.sd1_field):
            widget.setEnabled(not a0 and not manual)
        self.group_edit.setEnabled(not manual)
        for widget in (self.r_field, self.period_field):
            widget.setEnabled(not manual and not reduced)
        self.c_field.setEnabled(manual)
        reinforce = self.reinforce_check.isChecked()
        for widget in (self.fyh_field, self.bar_field, self.course_field, self.joint_field):
            widget.setEnabled(reinforce)

    def _refresh(self, *_args: object) -> None:
        if self._loading:
            return
        self._sync_fields()
        self._result = None
        try:
            settings = self.settings()
        except ValueError as exc:
            self._show_error(str(exc), keep=False)
            return
        try:
            result = simplified_check(
                self._project.masonry_walls, settings, self._project.meta.units
            )
        except (SimplifiedCheckError, ElfError) as exc:
            self._show_error(str(exc), keep=True)
            return
        self._result = result
        self.ok_button.setEnabled(True)
        self.report_button.setEnabled(True)
        f = self._force
        self.summary.setText(
            tr("c = {c} ({note}); W = {w} {f}; c·W = {v} {f}.").format(
                c=f"{format_number(result.coefficient)}",
                note=result.code_note,
                w=f"{format_number(result.total_weight)}",
                v=f"{format_number(result.base_shear)}",
                f=f,
            )
        )
        _fill(
            self.storeys,
            [
                [
                    str(s.index),
                    rounded("{}", s.floor),
                    rounded("{}", s.weight),
                    rounded("{}", s.shear),
                    rounded("{:.3f}", s.ratio(0)),
                    rounded("{:.3f}", s.ratio(1)),
                ]
                for s in result.storeys
            ],
        )
        rows = [
            [
                str(s.index),
                "XY"[w.direction],
                w.name,
                rounded("{}", w.length),
                rounded("{}", w.height),
                rounded("{:.3f}", w.fae),
                rounded("{}", w.ae),
                rounded("{}", w.p),
                rounded("{}", w.demand),
                rounded("{}", w.vmr),
                rounded("{}", w.vsr),
                rounded("{:.3f}", w.ratio),
                ""
                if w.reinforcement is None
                else w.reinforcement.describe(tr("every"), tr("course(s)")),
            ]
            for s in result.storeys
            for w in s.walls
        ]
        _fill(self.walls, rows)
        ratio_column = len(self.walls_columns) - 2
        for r, row in enumerate(rows):
            # The ratio itself, not its text: 1.0004 shows 1.000 and still fails.
            if float(getattr(row[ratio_column], "full", row[ratio_column])) > 1.0:
                item = self.walls.item(r, ratio_column)
                if item is not None:
                    item.setForeground(QColor(STATUS_COLOURS["fails"]))
        _fill(
            self.conditions,
            [
                [
                    _status_text(c.status),
                    c.clause,
                    fill(tr(c.template), **dict(c.values)),
                ]
                for c in result.conditions
            ],
        )
        for r, c in enumerate(result.conditions):
            item = self.conditions.item(r, 0)
            if item is not None:
                item.setForeground(QColor(STATUS_COLOURS[c.status]))
        error = result.reinforcement_error
        if error is not None:
            self.message.show_message(
                tr("No horizontal reinforcement could be proposed: {error}").format(
                    error=tr(JOINT_TEMPLATES[error.key]).format(**error.values)
                ),
                "error",
            )
        elif result.insufficient:
            self.message.show_message(
                tr(
                    "The horizontal reinforcement is not enough in {walls}: make the wall "
                    "thicker or longer, or the masonry better."
                ).format(walls=", ".join(sorted({w.name for _, w in result.insufficient}))),
                "warning",
            )
        elif not result.method_applies:
            self.message.show_message(
                tr(
                    "The structure does not meet the conditions of the simplified method: "
                    "use the general method (NTC-M 12.3.2.4.1)."
                ),
                "warning",
            )
        elif not result.passes:
            self.message.show_message(
                tr("Some walls have a demand over strength ratio above 1."), "warning"
            )
        else:
            self.message.show_message(tr("Every wall resists the shear of its storey."))

    def _show_error(self, text: str, *, keep: bool) -> None:
        """No result; ``keep`` is whether OK may still keep the data."""
        for table in (self.storeys, self.walls, self.conditions):
            table.setRowCount(0)
        self.summary.setText("")
        self.message.show_message(text, "error")
        self.report_button.setEnabled(False)
        self.ok_button.setEnabled(keep)

    def _on_report(self) -> None:
        if self._result is None:
            return
        path, chosen = QFileDialog.getSaveFileName(
            self,
            tr("Save Report"),
            "masonry-simplified-check.pdf",
            ";;".join(REPORT_FILTERS),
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

    def save_report(self, path: Path) -> list[Path]:
        """Write the memory to ``path`` (PDF, HTML or Markdown by its suffix).

        The memory is in the interface language, with the project's data, the
        plan of every storey and the summary of the walls. Markdown saves each
        plan as an SVG beside it (``<stem>-plan-<n>.svg``). Returns every file
        written.
        """
        assert self._result is not None
        language = "es" if current_language() == "es" else "en"
        report = build_simplified_report(
            self._result,
            self.settings(),
            self._project.meta.units,
            language,
            walls=self._project.masonry_walls,
            meta=self._project.meta,
        )
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            from opensees_studio.views.report_pdf import write_pdf

            return [write_pdf(report.html(), path)]
        if suffix in (".html", ".htm"):
            path.write_text(report.html(), encoding="utf-8")
            return [path]
        prefix = f"{path.stem}-"
        written = [path]
        for figure in report.figures:
            image = path.with_name(prefix + figure.name)
            image.write_text(figure.svg, encoding="utf-8")
            written.append(image)
        path.write_text(report.markdown(prefix), encoding="utf-8")
        return written


__all__ = ["SimplifiedCheckDialog"]
