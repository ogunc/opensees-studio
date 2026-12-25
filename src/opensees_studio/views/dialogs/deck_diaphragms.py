"""Design → Deck Diaphragms (ASCE 7-16 12.10, SDI DDM4): floor diaphragms of steel deck.

The numbers are in :mod:`core.design.deck_diaphragm`; the storey forces and
weights come from the results in memory through :mod:`services.diaphragm_check`.
The dialog edits ``DesignSettings.diaphragms``: each row is a storey of the
model loaded along X or Y, with what the model cannot tell (the span between
the lines of resistance, the depth, the collector length, the deck and its
fasteners), and shows the check of what is on screen. OK hands the settings
back; the controller stores them in one undo step.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.aisc import SOURCE_UNITS
from opensees_studio.core.design.diaphragm_model import DeckDiaphragm, DiaphragmSettings
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.number_format import shown_number
from opensees_studio.core.units import labels_for, length_scale
from opensees_studio.services.design_i18n import translate_design
from opensees_studio.services.diaphragm_check import DiaphragmReport, diaphragm_check
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.stored_values import edited
from opensees_studio.views.table_copy import table_item

_FAIL = QColor("#f8d7da")
_HEADERS = (
    "Name",
    "Storey",
    "Direction",
    "Span L",
    "Depth D",
    "Collector Lc",
    "Gauge",
    "Deck span Lv",
    "Spans",
    "End pattern",
    "Interior pattern",
    "Support fastener",
    "Sidelap fastener",
    "Sidelaps per span",
)
_RESULT_HEADERS = (
    "Diaphragm",
    "Fx",
    "wpx",
    "Fpx",
    "v",
    "Chord",
    "Collector force",
    "v [kip/ft]",
    "φSn or Sn/Ω [kip/ft]",
    "Ratio",
    "G' [kip/in]",
    "Status",
)
_GAUGES = ("22", "20", "18", "16")
_PATTERNS = ("36/9", "36/7", "36/5", "36/4")
_SUPPORTS = (
    ("weld_5/8", "5/8 in arc spot weld"),
    ("weld_3/4", "3/4 in arc spot weld"),
    ("screw_#12", "#12 screw"),
    ("screw_#14", "#14 screw"),
)
_SIDELAPS = (
    ("screw_#10", "#10 screw"),
    ("screw_#12", "#12 screw"),
    ("weld_5/8", "5/8 in arc spot weld"),
    ("button_punch", "Button punch"),
    ("none", "None"),
)


def _field(value: float, low: float = 0.0) -> FloatField:
    field = FloatField()
    field.setRange(low, 1e15)
    field.setValue(value)
    return field


def _combo(items: tuple[tuple[str, str], ...], current: str, translate: bool = True) -> QComboBox:
    box = QComboBox()
    for data, text in items:
        box.addItem(tr(text) if translate else text, data)
    index = box.findData(current)
    box.setCurrentIndex(max(index, 0))
    return box


class DeckDiaphragmsDialog(FittedDialog):
    """Steel deck floor diaphragms, what the model cannot tell about them and their check."""

    def __init__(
        self, project: Any, case_results: Mapping[int, Any], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Deck Diaphragms (ASCE 7 12.10, SDI)"))
        self._project = project
        self._results = case_results
        self._design = project.design or DesignSettings()
        settings = self._design.diaphragms or DiaphragmSettings()
        self._labels = labels_for(project.meta.units)
        self._storeys = [(s.id, s.name) for s in sorted(project.storeys, key=lambda s: s.elevation)]
        self._report: DiaphragmReport | None = None

        root = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Each diaphragm is the floor of one storey, loaded along X or Y and spanning "
                "between two lines of resistance. Fpx comes from the ELF case of that direction "
                "and the weight of the level; the deck is wide rib (WR) roof deck."
            )
        )
        intro.setWordWrap(True)
        root.addWidget(intro)
        form = QFormLayout()
        self.ie = _field(settings.ie, 0.01)
        form.addRow(tr("Importance factor Ie"), self.ie)
        root.addLayout(form)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self._build_diaphragms(settings)
        self._build_results()
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.check()

    # ── diaphragms ──────────────────────────────────────────────────
    def _build_diaphragms(self, settings: DiaphragmSettings) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.table_in = QTableWidget(0, len(_HEADERS))
        length = self._labels.length
        units = {3: length, 4: length, 5: length, 7: length}
        self.table_in.setHorizontalHeaderLabels(
            [f"{tr(h)} [{units[i]}]" if i in units else tr(h) for i, h in enumerate(_HEADERS)]
        )
        layout.addWidget(self.table_in, 1)
        row = QHBoxLayout()
        add = QPushButton(tr("Add Every Storey"))
        add.setEnabled(bool(self._storeys))
        add.clicked.connect(self._on_add_storeys)
        remove = QPushButton(tr("Remove Diaphragm"))
        remove.clicked.connect(lambda: self.table_in.removeRow(self.table_in.currentRow()))
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch(1)
        layout.addLayout(row)
        for diaphragm in settings.diaphragms:
            self._add_row(diaphragm)
        self.tabs.addTab(page, tr("Diaphragms"))

    def _add_row(self, d: DeckDiaphragm) -> None:
        r = self.table_in.rowCount()
        self.table_in.insertRow(r)
        t = self.table_in
        name = QLineEdit(d.name)
        name.setProperty("stored", d)  # the values the table has no column for
        t.setCellWidget(r, 0, name)
        storeys = tuple((str(i), name) for i, name in self._storeys)
        t.setCellWidget(r, 1, _combo(storeys, str(d.storey_id), translate=False))
        t.setCellWidget(r, 2, _combo((("X", "X"), ("Y", "Y")), d.direction, translate=False))
        t.setCellWidget(r, 3, _field(d.span))
        t.setCellWidget(r, 4, _field(d.depth))
        t.setCellWidget(r, 5, _field(d.collector))
        t.setCellWidget(r, 6, _combo(tuple((g, g) for g in _GAUGES), d.gauge, translate=False))
        t.setCellWidget(r, 7, _field(d.deck_span))
        t.setCellWidget(r, 8, _field(float(d.spans), 1.0))
        patterns = tuple((p, p) for p in _PATTERNS)
        t.setCellWidget(r, 9, _combo(patterns, d.end_pattern, translate=False))
        t.setCellWidget(r, 10, _combo(patterns, d.interior_pattern, translate=False))
        t.setCellWidget(r, 11, _combo(_SUPPORTS, d.support))
        t.setCellWidget(r, 12, _combo(_SIDELAPS, d.sidelap))
        t.setCellWidget(r, 13, _field(d.sidelaps_per_span))

    def _on_add_storeys(self) -> None:
        """One diaphragm along X per storey, with the extent of its floor and a 6 ft deck span."""
        feet = 12.0 * length_scale(SOURCE_UNITS, self._project.meta.units)
        coords = {n.id: n.coords for n in self._project.nodes}
        xs = [c[0] for c in coords.values()] or [0.0]
        ys = [c[1] for c in coords.values()] or [0.0]
        span = max(max(xs) - min(xs), feet)
        depth = max(max(ys) - min(ys), feet)
        for storey_id, _name in self._storeys:
            self._add_row(
                DeckDiaphragm(storey_id=storey_id, span=span, depth=depth, deck_span=6.0 * feet)
            )

    def diaphragm_list(self) -> list[DeckDiaphragm]:
        out: list[DeckDiaphragm] = []
        t = self.table_in
        for r in range(t.rowCount()):

            def w(c: int) -> Any:
                return t.cellWidget(r, c)  # noqa: B023

            values = [w(c).value() for c in (3, 4, 5, 7, 8, 13)]
            if min(values[0], values[1], values[3]) <= 0.0:
                continue
            out.append(
                edited(
                    w(0).property("stored"),
                    name=w(0).text(),
                    storey_id=int(w(1).currentData()),
                    direction=w(2).currentData(),
                    span=values[0],
                    depth=values[1],
                    collector=values[2],
                    gauge=w(6).currentData(),
                    deck_span=values[3],
                    spans=max(round(values[4]), 1),
                    end_pattern=w(9).currentData(),
                    interior_pattern=w(10).currentData(),
                    support=w(11).currentData(),
                    sidelap=w(12).currentData(),
                    sidelaps_per_span=values[5],
                )
            )
        return out

    def settings(self) -> DesignSettings:
        """The project's design settings with what the dialog holds."""
        rows = self.diaphragm_list()
        old = self._design.diaphragms or DiaphragmSettings()
        new = old.model_copy(update={"diaphragms": rows, "ie": self.ie.value() or 1.0})
        return self._design.model_copy(update={"diaphragms": new if rows else None})

    def report(self) -> DiaphragmReport | None:
        return self._report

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

    def check(self) -> None:
        """Run the check on what the dialog holds now."""
        self._report = diaphragm_check(self._project, self._results, self.settings())
        report = self._report
        language = current_language()
        self.summary.setText(translate_design(report.summary(), language) if report.rows else "")
        self.table.setRowCount(len(report.rows))
        f = shown_number
        for r, row in enumerate(report.rows):
            values = (
                row.name,
                f(row.force),
                f(row.weight),
                f(row.fpx),
                f(row.unit_shear),
                f(row.chord),
                f(row.collector),
                f(row.v_deck),
                f(row.available),
                f(row.ratio),
                f(row.g_prime),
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
        lines = [f"<b>{row.name}</b> ({t(row.case) if row.case else '-'})"]
        if row.fpx > 0.0:
            lines.append(
                f"Fpx = ΣFi/Σwi × wpx = {f(row.fpx_formula)}; 0.2 SDS Ie wpx = {f(row.fpx_min)}, "
                f"0.4 SDS Ie wpx = {f(row.fpx_max)} → Fpx = {f(row.fpx)} (ASCE 7-16 12.10.1.1)"
            )
            lines.append(
                f"V = Fpx/2 = {f(row.shear)}, v = V/D = {f(row.unit_shear)}, "
                f"T = Fpx L/(8D) = {f(row.chord)}; Fc = {f(row.collector_level)}, "
                f"Fc/Fpx v Lc = {f(row.collector)} (12.10.2.1)"
            )
            lines.append(
                f"Pnf = {f(row.pnf)}, Pns = {f(row.pns)} kip; Sne = {f(row.sne)}, "
                f"Sni = {f(row.sni)}, Snc = {f(row.snc)}, Snb = {f(row.snb)} kip/ft (SDI DDM4 2.3, 2.5)"
            )
            lines.append(
                f"v = {f(row.v_deck)} / {f(row.available)} = {f(row.ratio)} ({t(row.governs)}); "
                f"G' = {f(row.g_prime)} kip/in"
            )
        lines += [t(note) for note in row.notes]
        self.detail.setHtml("<br>".join(lines))


__all__ = ["DeckDiaphragmsDialog"]
