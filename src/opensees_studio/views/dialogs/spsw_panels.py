"""Design → SPSW Panels (AISC 341-22 F5): the web plates of special plate shear walls.

The numbers are in :mod:`core.design.spsw`; the forces come from the results in
memory through :mod:`services.spsw_check`. The dialog edits
``DesignSettings.spsw``: each panel is the strips (truss elements) selected in
the model and what the model cannot tell (plate thickness, Fy, Ry, the angle,
the perforations), and shows the check of what is on screen. OK hands the
settings back; the controller stores them in one undo step.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.aisc import SOURCE_UNITS
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.spsw_model import SpswPanel, SpswSettings
from opensees_studio.core.number_format import shown_number
from opensees_studio.core.units import labels_for, length_scale
from opensees_studio.services.design_i18n import translate_design
from opensees_studio.services.spsw_check import SpswReport, spsw_check
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import table_item

_FAIL = QColor("#f8d7da")
_PANEL_HEADERS = ("Panel", "Strips", "tw", "Fy", "Ry", "α", "Hole D", "Sdiag")
_RESULT_HEADERS = (
    "Panel",
    "L",
    "h",
    "Lcf",
    "α",
    "Vu",
    "φVn or Vn/Ω",
    "Ratio",
    "Ic min",
    "HBE w",
    "2Ms/φMp",
    "Status",
)


def _field(value: float, low: float = 0.0) -> FloatField:
    field = FloatField()
    field.setRange(low, 1e15)
    field.setValue(value)
    return field


class SpswPanelsDialog(FittedDialog):
    """SPSW web plates, what the model cannot tell about them and the AISC 341-22 F5 check."""

    def __init__(
        self,
        project: Any,
        case_results: Mapping[int, Any],
        selected_elements: Collection[int] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("SPSW Panels (AISC 341-22 F5)"))
        self.resize(1050, 600)
        self._project = project
        self._results = case_results
        self._design: DesignSettings = project.design or DesignSettings()
        spsw = self._design.spsw or SpswSettings()
        self._labels = labels_for(project.meta.units)
        ids = {e.id for e in project.elements if len(e.nodes) == 2}
        self._offered = sorted(e for e in selected_elements if e in ids)
        self._report: SpswReport | None = None

        root = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Each panel is one web plate modelled as tension strips (truss elements): "
                "select the strips of a panel and add them. The boundary elements are the "
                "frame members on the four sides of the strips. α = 0: from the boundary "
                "elements (45° with perforations); Fy = 0: 36 ksi."
            )
        )
        intro.setWordWrap(True)
        root.addWidget(intro)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self._build_panels(spsw)
        self._build_results()
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.check()

    # ── panels ──────────────────────────────────────────────────────
    def _build_panels(self, spsw: SpswSettings) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.panels = QTableWidget(0, len(_PANEL_HEADERS))
        length, stress = self._labels.length, self._labels.stress
        units = ("", "", length, stress, "", "°", length, length)
        self.panels.setHorizontalHeaderLabels(
            [f"{tr(h)} [{u}]" if u else tr(h) for h, u in zip(_PANEL_HEADERS, units, strict=True)]
        )
        layout.addWidget(self.panels, 1)
        row = QHBoxLayout()
        self.add_selected = QPushButton(tr("Add Panel From Selected Strips"))
        self.add_selected.setEnabled(bool(self._offered))
        self.add_selected.clicked.connect(self._on_add_selected)
        remove = QPushButton(tr("Remove Panel"))
        remove.clicked.connect(lambda: self.panels.removeRow(self.panels.currentRow()))
        row.addWidget(self.add_selected)
        row.addWidget(remove)
        row.addStretch(1)
        layout.addLayout(row)
        for panel in spsw.panels:
            self._add_panel(panel)
        self.tabs.addTab(page, tr("Panels"))

    def _add_panel(self, panel: SpswPanel) -> None:
        r = self.panels.rowCount()
        self.panels.insertRow(r)
        name = QLineEdit(panel.name)
        self.panels.setCellWidget(r, 0, name)
        item = QTableWidgetItem(str(len(panel.strip_ids)))
        item.setData(Qt.ItemDataRole.UserRole, list(panel.strip_ids))
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.panels.setItem(r, 1, item)
        values = (
            panel.tw,
            panel.fy or 0.0,
            panel.ry,
            panel.alpha or 0.0,
            panel.hole_diameter,
            panel.hole_spacing,
        )
        for c, value in enumerate(values, start=2):
            self.panels.setCellWidget(r, c, _field(value))

    def _on_add_selected(self) -> None:
        if self._offered:
            n = self.panels.rowCount() + 1
            self._add_panel(
                SpswPanel(name=f"Panel {n}", strip_ids=self._offered, tw=self._default_tw())
            )

    def _default_tw(self) -> float:
        """1/8 in in the project's length unit."""
        return 0.125 * length_scale(SOURCE_UNITS, self._project.meta.units)

    def panel_list(self) -> list[SpswPanel]:
        out: list[SpswPanel] = []
        for r in range(self.panels.rowCount()):
            item = self.panels.item(r, 1)
            name = self.panels.cellWidget(r, 0)
            if item is None:
                continue
            v = [self.panels.cellWidget(r, c).value() for c in range(2, 8)]  # type: ignore[attr-defined]
            if v[0] <= 0.0:
                continue
            out.append(
                SpswPanel(
                    name=name.text() if isinstance(name, QLineEdit) else "",
                    strip_ids=[int(i) for i in item.data(Qt.ItemDataRole.UserRole)],
                    tw=v[0],
                    fy=v[1] if v[1] > 0.0 else None,
                    ry=v[2] if v[2] > 0.0 else 1.3,
                    alpha=v[3] if v[3] > 0.0 else None,
                    hole_diameter=v[4],
                    hole_spacing=v[5],
                )
            )
        return out

    # ── results ─────────────────────────────────────────────────────
    def _build_results(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        top = QHBoxLayout()
        run = QPushButton(tr("Check"))
        run.clicked.connect(self.check)
        top.addWidget(run)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        top.addWidget(self.summary, 1)
        layout.addLayout(top)
        self.table = QTableWidget(0, len(_RESULT_HEADERS))
        self.table.setHorizontalHeaderLabels([tr(h) for h in _RESULT_HEADERS])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.currentCellChanged.connect(lambda r, *_: self._show_detail(r))
        layout.addWidget(self.table, 1)
        self.detail = QTextBrowser()
        layout.addWidget(self.detail, 1)
        self.tabs.addTab(page, tr("Check"))

    def settings(self) -> DesignSettings:
        """The project's design settings with what the dialog holds."""
        panels = self.panel_list()
        return self._design.model_copy(
            update={"spsw": SpswSettings(panels=panels) if panels else None}
        )

    def report(self) -> SpswReport | None:
        return self._report

    def check(self) -> None:
        """Run the check on what the dialog holds now."""
        self._report = spsw_check(self._project, self._results, self.settings())
        report = self._report
        language = current_language()
        self.summary.setText(translate_design(report.summary(), language) if report.rows else "")
        self.table.setRowCount(len(report.rows))
        f = shown_number
        for r, row in enumerate(report.rows):
            values = (
                row.name,
                f(row.length),
                f(row.height),
                f(row.lcf),
                f(math.degrees(row.alpha)),
                f(row.vu),
                f(row.available),
                f(row.ratio),
                f(row.vbe_inertia_min),
                f(row.hbe_w),
                f(row.hbe_ratio),
                tr(row.status),
            )
            for c, text in enumerate(values):
                item = table_item(text)
                if row.status == "NG":
                    item.setBackground(_FAIL)
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()
        self.detail.setPlainText("\n".join(translate_design(n, language) for n in report.notes))
        if report.rows:
            self.table.setCurrentCell(0, 0)
            self._show_detail(0)

    def _show_detail(self, r: int) -> None:
        if self._report is None or not 0 <= r < len(self._report.rows):
            return
        row = self._report.rows[r]
        language = current_language()

        def t(text: str) -> str:
            return translate_design(text, language)

        f = shown_number
        lines = [
            f"<b>{row.name}</b> VBE {', '.join(row.vbe)}; HBE {row.hbe_bottom} / {row.hbe_top}"
        ]
        lines.append(
            f"L = {f(row.length)}, h = {f(row.height)}, Lcf = {f(row.lcf)}, tw = {f(row.tw)}, "
            f"α = {f(math.degrees(row.alpha))}° ({t(row.alpha_source)})"
        )
        if row.available > 0.0:
            perforated = f" × {f(row.perforation)}" if row.perforation < 1.0 else ""
            lines.append(
                f"Vn = 0.42 Fy tw Lcf sin 2α{perforated} = {f(row.vn)}; Vu = {f(row.vu)} "
                f"({t(row.load_set)}, {t(row.demand_source)}) / {f(row.available)} = "
                f"{f(row.ratio)} (F5.5b)"
            )
            lines.append(
                f"Ic = {f(row.vbe_inertia)} ≥ {f(row.vbe_inertia_min)}"
                + (
                    f"; Ib = {f(row.hbe_inertia)} ≥ {f(row.hbe_inertia_min)}"
                    if row.hbe_inertia is not None and row.hbe_inertia_min is not None
                    else ""
                )
                + " (F5.4a)"
            )
            lines.append(
                f"HBE: w = {f(row.hbe_w)}, P(VBE) = {f(row.hbe_p_vbe)}, P(web) = "
                f"{f(row.hbe_p_web)}, 2 w Lh²/8 = {f(2.0 * row.hbe_simple_moment)} / φMp "
                f"{f(row.hbe_phi_mp)} (F5.5c a)"
            )
            lines.append(
                f"VBE: Ry Fy tw sin²α = {f(row.vbe_horizontal)}, M(web) = {f(row.vbe_moment)}, "
                f"V(web) = {f(row.vbe_shear)}, Σ vertical = {f(row.vbe_axial)} (F5.3b)"
            )
            lines.append(
                f"{row.strips} strips at {f(math.degrees(row.strip_angle))}° (Design Guide 20)"
            )
        lines += [t(note) for note in row.notes]
        self.detail.setHtml("<br>".join(lines))


__all__ = ["SpswPanelsDialog"]
