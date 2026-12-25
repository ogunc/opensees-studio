"""Design → Pile Caps: the piles and the cap under each support, ACI 318.

One row per support (:mod:`services.pile_caps`), with a box that says whether it
stands on a pile cap. The selected rows' cap is edited in the form: a standard
arrangement of piles or a table of positions, the piles' allowable forces, the
cap and its bars. **Size** finds the fewest piles, the thinnest cap and its bars
that pass. The right side draws the plan with the service force of each pile and
lists every check. The load sets are those of Design → Footings. Nothing is
stored until OK, which keeps the caps in ``Project.design`` with one undoable
command; a support with a cap loses its spread footing.
"""

from __future__ import annotations

import html
from typing import Any

import pyqtgraph as pg
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGraphicsEllipseItem,
    QGraphicsRectItem,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.design.pile_cap import arrangement
from opensees_studio.core.design.pile_cap_model import PileCapDesign
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.labels import node_label
from opensees_studio.core.number_format import format_number, shown_number
from opensees_studio.core.units import labels_for
from opensees_studio.services.footings import STATUS_REQUIRES_VERIFICATION
from opensees_studio.services.pile_caps import (
    PileCapReport,
    cap_supports,
    check_pile_caps,
    default_pile_cap,
    size_cap_design,
)
from opensees_studio.services.report_i18n import translate
from opensees_studio.views.dialogs.design_basis import _ok_cancel
from opensees_studio.views.float_field import FloatField, format_float
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import rounded, table_item
from opensees_studio.views.theme import tone

_COLUMNS = ("Cap", "Joint", "Piles", "Thickness", "Ratio", "Governing", "Load set")
_LENGTH, _FORCE, _STRESS, _WEIGHT = "length", "force", "stress", "weight"
#: ``(group, ((field, label, kind), ...))`` of the form.
_GROUPS: tuple[tuple[str, tuple[tuple[str, str, str], ...]], ...] = (
    (
        "Piles",
        (
            ("spacing", "Pile spacing", _LENGTH),
            ("pile_size", "Pile diameter or side", _LENGTH),
            ("allowable_compression", "Allowable compression per pile (service)", _FORCE),
            ("allowable_tension", "Allowable tension per pile (service)", _FORCE),
            ("allowable_lateral", "Allowable lateral force per pile (0 = not checked)", _FORCE),
        ),
    ),
    (
        "Cap",
        (
            ("edge", "Pile centre to the edge of the cap", _LENGTH),
            ("thickness", "Thickness h", _LENGTH),
            ("embedment", "Pile embedment in the cap", _LENGTH),
            ("offset_x", "Support offset from the group's centre, X", _LENGTH),
            ("offset_y", "Support offset from the group's centre, Y", _LENGTH),
            ("column_x", "Pedestal / column / plate, X", _LENGTH),
            ("column_y", "Pedestal / column / plate, Y", _LENGTH),
            ("pedestal_height", "Pedestal height (0 = none)", _LENGTH),
            ("soil_cover", "Fill above the cap", _LENGTH),
            ("concrete_weight", "Concrete unit weight", _WEIGHT),
            ("soil_weight", "Fill unit weight", _WEIGHT),
        ),
    ),
    (
        "Concrete and bars",
        (
            ("fc", "Concrete f'c", _STRESS),
            ("fy", "Reinforcement fy", _STRESS),
            ("bar_clearance", "Pile head to the bottom bars", _LENGTH),
            ("side_cover", "Clear cover at the sides and the top", _LENGTH),
            ("bar_x_diameter", "X bars: diameter", _LENGTH),
            ("bar_x_spacing", "X bars: spacing", _LENGTH),
            ("bar_y_diameter", "Y bars: diameter", _LENGTH),
            ("bar_y_spacing", "Y bars: spacing", _LENGTH),
            ("top_bar_diameter", "Top bars (both ways): diameter, 0 = none", _LENGTH),
            ("top_bar_spacing", "Top bars: spacing", _LENGTH),
        ),
    ),
)
_SIGNED = {"offset_x", "offset_y"}
_ZERO_OK = {
    "allowable_tension", "allowable_lateral", "embedment", "pedestal_height", "soil_cover",
    "bar_clearance", "top_bar_diameter",
}  # fmt: skip
_CUSTOM = 0


def _say(text: str) -> str:
    """A check's own words in the interface's language."""
    return translate(text, current_language())


class PileCapsDialog(FittedDialog):
    """The supports, the cap of each and its checks."""

    def __init__(
        self, project: Any, results: dict[int, Any], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._results = results
        self._settings = project.design or DesignSettings()
        self.setWindowTitle(tr("Pile Caps (ACI 318)"))
        self.setProperty(TOPIC_PROPERTY, "design.pile_caps")
        self.resize(1250, 760)
        self._lab = labels_for(project.meta.units)
        self._supports = cap_supports(project, self._settings)
        saved = {d.node_id: d for d in self._settings.pile_caps}
        self._designs = {
            s.node_id: saved.get(s.node_id)
            or default_pile_cap(s, project.meta.units, self._settings)
            for s in self._supports
        }
        self._enabled = {n for n in saved if n in self._designs}
        self._reports: dict[int, PileCapReport] = {}
        self._fields: dict[str, FloatField] = {}

        layout = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Tick the supports that stand on piles. The piles are checked with the service "
                "load sets and the cap with the strength ones, those of Design → Footings. "
                "Capacities are allowable forces of one pile, from the soil report."
            )
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._left())
        splitter.addWidget(self._right())
        splitter.setSizes([700, 550])
        layout.addWidget(splitter, 1)
        self._summary = QLabel()
        self._summary.setWordWrap(True)
        layout.addWidget(self._summary)
        layout.addWidget(_ok_cancel(self))
        self.run_check()
        if self._supports:
            rows = [r for r, s in enumerate(self._supports) if s.node_id in self._enabled]
            self._table.selectRow(rows[0] if rows else 0)

    # ── building ─────────────────────────────────────────────────────
    def _left(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        self._table = QTableWidget(len(self._supports), len(_COLUMNS))
        self._table.setHorizontalHeaderLabels([tr(c) for c in _COLUMNS])
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.itemSelectionChanged.connect(self._show_selected)
        self._table.itemChanged.connect(self._on_item_changed)
        self._table.setMinimumHeight(130)
        layout.addWidget(self._table, 1)

        inner = QWidget()
        groups = QVBoxLayout(inner)
        for title, fields in _GROUPS:
            box = QGroupBox(tr(title))
            form = QFormLayout(box)
            if title == "Piles":
                self._arrangement = QComboBox()
                self._arrangement.addItem(tr("Positions of the table"), _CUSTOM)
                for count in range(2, 13):
                    self._arrangement.addItem(tr("{n} piles").format(n=count), count)
                self._arrangement.activated.connect(lambda _i: self._arrange())
                form.addRow(tr("Arrangement") + ":", self._arrangement)
                self._shape = QComboBox()
                self._shape.addItem(tr("Round"), "round")
                self._shape.addItem(tr("Square"), "square")
                form.addRow(tr("Pile section") + ":", self._shape)
            for key, label, kind in fields:
                field = FloatField()
                low = -1e18 if key in _SIGNED else (0.0 if key in _ZERO_OK else 1e-12)
                field.setRange(low, 1e18)
                self._fields[key] = field
                form.addRow(f"{tr(label)} [{self._unit(kind)}]:", field)
            if title == "Piles":
                form.addRow(tr("Positions from the group's centre") + ":", self._positions())
            elif title == "Cap":
                self._outline = QComboBox()
                self._outline.addItem(tr("Rectangle"), "rectangle")
                self._outline.addItem(tr("Follows the piles"), "hull")
                form.addRow(tr("Outline") + ":", self._outline)
                self._at_base = QCheckBox(
                    tr("Support at the underside of the cap (the pedestal is in the model)")
                )
                form.addRow(self._at_base)
            else:
                self._hooked = QCheckBox(tr("Bottom bars end in 90° hooks"))
                form.addRow(self._hooked)
                self._method = QComboBox()
                self._method.addItem(
                    tr("Sections, and strut-and-tie when piles are close to the column"), "auto"
                )
                self._method.addItem(tr("Sections only"), "sectional")
                self._method.addItem(
                    tr("Strut-and-tie instead of the shear sections"), "strut_and_tie"
                )
                form.addRow(tr("Method") + ":", self._method)
                self._confinement = QCheckBox(
                    tr("Strut-and-tie: count the confinement of the concrete (βc, Table 23.4.3(b))")
                )
                form.addRow(self._confinement)
                self._with_weight = QCheckBox(
                    tr("Count the weight of the cap and the fill in the strength loads")
                )
                form.addRow(self._with_weight)
            groups.addWidget(box)
        for combo in (self._method, self._arrangement, self._outline, self._shape):
            # A long choice must not push the form out of its half of the window.
            combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(inner)
        layout.addWidget(area, 3)
        buttons = QHBoxLayout()
        for text, slot in (
            (tr("Apply to the selected supports"), self.apply_to_selected),
            (tr("Size piles and cap"), self.size_selected),
            (tr("Size the cap, keep the piles"), lambda: self.size_selected(keep_piles=True)),
        ):
            button = QPushButton(text)
            button.clicked.connect(lambda _checked=False, run=slot: run())
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        return page

    def _positions(self) -> QWidget:
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        self._piles = QTableWidget(0, 2)
        self._piles.setHorizontalHeaderLabels(
            [f"X [{self._lab.length}]", f"Y [{self._lab.length}]"]
        )
        self._piles.setMinimumHeight(150)
        self._piles.itemChanged.connect(lambda _i: self._arrangement.setCurrentIndex(0))
        layout.addWidget(self._piles)
        row = QHBoxLayout()
        add = QPushButton(tr("Add Pile"))
        add.clicked.connect(lambda: self._add_pile(0.0, 0.0))
        remove = QPushButton(tr("Remove Pile"))
        remove.clicked.connect(lambda: self._piles.removeRow(self._piles.currentRow()))
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch(1)
        layout.addLayout(row)
        return box

    def _right(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        self._plot = pg.PlotWidget()
        self._plot.setAspectLocked(True)
        self._plot.setLabel("bottom", f"X [{self._lab.length}]")
        self._plot.setLabel("left", f"Y [{self._lab.length}]")
        layout.addWidget(self._plot, 1)
        self._details = QTextBrowser()
        layout.addWidget(self._details, 1)
        return page

    def _unit(self, kind: str) -> str:
        lab = self._lab
        return {
            _LENGTH: lab.length,
            _FORCE: lab.force,
            _STRESS: lab.stress,
            _WEIGHT: f"{lab.force}/{lab.length}³",
        }[kind]

    # ── the form ─────────────────────────────────────────────────────
    def _add_pile(self, x: float, y: float) -> None:
        row = self._piles.rowCount()
        self._piles.insertRow(row)
        for column, value in enumerate((x, y)):
            self._piles.setItem(row, column, QTableWidgetItem(format_float(value)))

    def _set_piles(self, piles: list[tuple[float, float]]) -> None:
        self._piles.blockSignals(True)
        self._piles.setRowCount(0)
        for x, y in piles:
            self._add_pile(x, y)
        self._piles.blockSignals(False)

    def _arrange(self) -> None:
        """Fill the positions with the chosen standard arrangement."""
        count = self._arrangement.currentData()
        if count != _CUSTOM:
            self._set_piles(arrangement(count, self._fields["spacing"].value()))

    def _pile_values(self) -> list[tuple[float, float]]:
        out = []
        for row in range(self._piles.rowCount()):
            texts = [self._piles.item(row, c) for c in (0, 1)]
            try:
                x, y = (float(item.text()) if item is not None else 0.0 for item in texts)
            except ValueError:
                continue
            out.append((x, y))
        return out

    def _show_selected(self) -> None:
        nodes = self._selected()
        if not nodes:
            return
        design = self._designs[nodes[0]]
        for key, field in self._fields.items():
            field.setValue(float(getattr(design, key)))
        self._set_piles(design.piles)
        for combo, value in (
            (self._shape, design.pile_shape),
            (self._outline, design.outline),
            (self._method, design.method),
            (self._arrangement, self._standard(design)),
        ):
            combo.setCurrentIndex(max(combo.findData(value), 0))
        self._hooked.setChecked(design.hooked)
        self._confinement.setChecked(design.confinement)
        self._with_weight.setChecked(design.with_weight)
        self._at_base.setChecked(design.support_at_base)
        self._show_details()

    @staticmethod
    def _standard(design: PileCapDesign) -> int:
        """The standard arrangement the piles are in, 0 for none."""
        count = len(design.piles)
        if count > 12:
            return _CUSTOM
        tolerance = 1e-6 * design.spacing
        same = all(
            abs(a - b) <= tolerance
            for p, q in zip(design.piles, arrangement(count, design.spacing), strict=True)
            for a, b in zip(p, q, strict=True)
        )
        return count if same else _CUSTOM

    def _form_values(self) -> dict[str, Any]:
        values: dict[str, Any] = {key: field.value() for key, field in self._fields.items()}
        count = self._arrangement.currentData()
        # A standard arrangement follows the spacing typed after it was chosen.
        values["piles"] = (
            arrangement(count, values["spacing"]) if count != _CUSTOM else self._pile_values()
        )
        values["pile_shape"] = self._shape.currentData()
        values["outline"] = self._outline.currentData()
        values["method"] = self._method.currentData()
        values["hooked"] = self._hooked.isChecked()
        values["confinement"] = self._confinement.isChecked()
        values["with_weight"] = self._with_weight.isChecked()
        values["support_at_base"] = self._at_base.isChecked()
        return values

    # ── actions ──────────────────────────────────────────────────────
    def _selected(self) -> list[int]:
        rows = sorted({index.row() for index in self._table.selectedIndexes()})
        return [self._supports[r].node_id for r in rows]

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() != 0:
            return
        node = self._supports[item.row()].node_id
        if item.checkState() == Qt.CheckState.Checked:
            self._enabled.add(node)
        else:
            self._enabled.discard(node)
        self.run_check()

    def _take_form(self) -> bool:
        """The form into the selected supports; False when it does not make a cap."""
        values = self._form_values()
        if len(set(values["piles"])) < max(2, len(values["piles"])):
            self._summary.setText(tr("A cap needs two piles or more, each at its own place."))
            return False
        for node in self._selected():
            data = {**self._designs[node].model_dump(), **values}
            self._designs[node] = PileCapDesign.model_validate(data)
            self._enabled.add(node)
        return True

    def apply_to_selected(self) -> None:
        """Keep the form in the selected supports and check them."""
        if self._take_form():
            self.run_check()
            self._show_selected()

    def size_selected(self, keep_piles: bool = False) -> None:
        """Size the selected caps from what the form says."""
        if not self._take_form():
            return
        missing = []
        for node in self._selected():
            sized = size_cap_design(
                self._project, self._results, self._settings, self._designs[node],
                keep_piles=keep_piles,
            )  # fmt: skip
            if sized is None:
                missing.append(node_label(self._project.node(node)))
            else:
                self._designs[node] = sized
        self.run_check()
        self._show_selected()
        if missing:
            self._summary.setText(
                tr(
                    "No cap with up to 12 piles and 3 m thick passes at {joints} (or there are no "
                    "static results): check the loads, the pile capacity and the edge distance."
                ).format(joints=", ".join(missing))
            )

    # ── checks ───────────────────────────────────────────────────────
    def run_check(self) -> list[PileCapReport]:
        """Check every ticked support and fill the table."""
        designs = [self._designs[s.node_id] for s in self._supports if s.node_id in self._enabled]
        reports = check_pile_caps(self._project, self._results, self._settings, designs=designs)
        self._reports = {r.node_id: r for r in reports}
        self._table.blockSignals(True)
        for row, support in enumerate(self._supports):
            design = self._designs[support.node_id]
            report = self._reports.get(support.node_id)
            values = [
                "",
                node_label(self._project.node(support.node_id)),
                str(len(design.piles)) if report else "-",
                shown_number(design.thickness) if report else "-",
                rounded("{:.3f}", report.ratio) if report and report.governing else "-",
                _say(report.governing or report.status) if report else "",
                report.load_set if report else "",
            ]
            for column, text in enumerate(values):
                item = table_item(text)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if column == 0:
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    ticked = support.node_id in self._enabled
                    item.setCheckState(Qt.CheckState.Checked if ticked else Qt.CheckState.Unchecked)
                if report is not None and report.status == "NG":
                    item.setForeground(QBrush(QColor(tone("error"))))
                elif report is not None and report.status == STATUS_REQUIRES_VERIFICATION:
                    item.setForeground(QBrush(QColor(tone("warning"))))
                self._table.setItem(row, column, item)
        self._table.blockSignals(False)
        self._table.resizeColumnsToContents()
        failing = sum(1 for r in reports if r.status == "NG")
        self._summary.setText(
            tr("{caps} pile cap(s), {failing} over the limit.").format(
                caps=len(reports), failing=failing
            )
            if self._supports
            else tr("No support restrained in Uz.")
        )
        self._show_details()
        return reports

    def _show_details(self) -> None:
        self._plot.clear()
        nodes = self._selected()
        if not nodes:
            return
        design = self._designs[nodes[0]]
        report = self._reports.get(nodes[0])
        self._draw(design, report)
        if report is None:
            self._details.setHtml(f"<p>{html.escape(tr('This support has no pile cap.'))}</p>")
            return
        rows = "".join(
            f"<tr><td>{html.escape(_say(c.name))}</td>"
            f"<td align='right'>{c.ratio:.3f}</td><td>{html.escape(_say(c.value))}</td>"
            f"<td>{html.escape(_say(c.reference))}</td><td>{html.escape(c.load)}</td></tr>"
            for c in sorted(report.checks, key=lambda c: -c.ratio)
        )
        notes = "".join(f"<li>{html.escape(_say(n))}</li>" for n in report.notes)
        headers = "".join(
            f"<th align='left'>{html.escape(tr(h))}</th>"
            for h in ("Limit state", "Ratio", "Values", "Reference", "Load set")
        )
        self._details.setHtml(
            f"<p><b>{html.escape(report.label)}</b>: {html.escape(_say(report.status))}</p>"
            f"<table cellspacing='4'><tr>{headers}</tr>{rows}</table>"
            + (f"<ul>{notes}</ul>" if notes else "")
        )

    def _draw(self, design: PileCapDesign, report: PileCapReport | None) -> None:
        """The plan: outline, column and piles with their largest service compression."""
        ink = self.palette().text().color()
        self._plot.setBackground(self.palette().base().color())
        outline = design.polygon()
        xs, ys = zip(*[*outline, outline[0]], strict=True)
        self._plot.plot(list(xs), list(ys), pen=pg.mkPen(ink, width=2))
        half = design.pile_size / 2.0
        forces = {p.number: p for p in report.piles} if report is not None else {}
        for number, (x, y) in enumerate(design.piles, start=1):
            rect = QRectF(x - half, y - half, 2.0 * half, 2.0 * half)
            item = (
                QGraphicsEllipseItem(rect)
                if design.pile_shape == "round"
                else QGraphicsRectItem(rect)
            )
            force = forces.get(number)
            over = force is not None and (
                force.service_max > design.allowable_compression
                or -force.service_min > design.allowable_tension
            )
            item.setPen(pg.mkPen(QColor(tone("error")) if over else ink, width=2))
            self._plot.addItem(item)
            text = f"<b>{number}</b>"
            if force is not None:
                text += f"<br>{format_number(force.service_max)}"
            style = f"text-align: center; color: {ink.name()}"
            label = pg.TextItem(html=f"<div style='{style}'>{text}</div>", anchor=(0.5, 0.5))
            label.setPos(x, y)
            self._plot.addItem(label)
        column = QGraphicsRectItem(
            QRectF(
                design.offset_x - design.column_x / 2.0, design.offset_y - design.column_y / 2.0,
                design.column_x, design.column_y,
            )
        )  # fmt: skip
        column.setPen(pg.mkPen(ink, width=1, style=Qt.PenStyle.DashLine))
        self._plot.addItem(column)
        title = tr("Largest service compression of each pile")
        self._plot.setTitle(f"{title} [{self._lab.force}]", color=ink)

    # ── results ──────────────────────────────────────────────────────
    def reports(self) -> list[PileCapReport]:
        return list(self._reports.values())

    def settings(self) -> DesignSettings:
        """The design settings with the ticked caps; their supports keep no spread footing."""
        caps = [self._designs[s.node_id] for s in self._supports if s.node_id in self._enabled]
        on_piles = {c.node_id for c in caps}
        return self._settings.model_copy(
            update={
                "pile_caps": caps,
                "footings": [f for f in self._settings.footings if f.node_id not in on_piles],
            }
        )


__all__ = ["PileCapsDialog"]
