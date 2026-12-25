"""Design → BRB Braces (AISC 341-22 F4): buckling-restrained braces and their check.

The numbers are in :mod:`core.design.brbf`; the forces and deformations come
from the results in memory through :mod:`services.brbf_check`. The dialog
edits ``DesignSettings.brbf``: the braces (the two-node elements selected in the
model are offered), the manufacturer's data of each one, the deflection
amplification and the design earthquake cases, and shows the check of what is
on screen. OK hands the settings back; the controller stores them in one undo
step.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import ResponseSpectrumCase, StaticCase
from opensees_studio.core.design.brbf_model import BrbBrace, BrbfSettings
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.labels import element_label
from opensees_studio.core.number_format import format_number, shown_number
from opensees_studio.core.units import labels_for
from opensees_studio.services.brbf_check import BrbfReport, brbf_check
from opensees_studio.services.design_i18n import translate_design
from opensees_studio.services.member_steel import project_steel
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import rounded, table_item

_FAIL = QColor("#f8d7da")
_BRACE_HEADERS = (
    "Brace",
    "Asc",
    "Fysc",
    "Ry Fysc",
    "Keff",
    "Lysc / Lwp",
    "ω",
    "β",
    "Tested strain %",
)
_RESULT_HEADERS = (
    "Brace",
    "Pu",
    "φPysc or Pysc/Ω",
    "Ratio",
    "ωRyPysc",
    "βωRyPysc",
    "2Δbm",
    "Core strain %",
    "Status",
)


TESTED_STRAIN = Qt.ItemDataRole.UserRole + 1
"""Where a row keeps the tested strain of its brace as it was stored."""


def _from_percent(shown: float, stored: float | None) -> float:
    """The fraction of a percentage; the stored one, to the last digit, when it was not edited."""
    if stored is not None and shown == 100.0 * stored:
        return stored
    return shown / 100.0


def _field(value: float, low: float = 0.0) -> FloatField:
    field = FloatField()
    field.setRange(low, 1e15)
    field.setValue(value)
    return field


class BrbBracesDialog(FittedDialog):
    """Buckling-restrained braces, their manufacturer data and the AISC 341-22 F4 check."""

    def __init__(
        self,
        project: Any,
        case_results: Mapping[int, Any],
        selected_elements: Collection[int] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("BRB Braces (AISC 341-22 F4)"))
        self.resize(1000, 600)
        self._project = project
        self._results = case_results
        self._design: DesignSettings = project.design or DesignSettings()
        brbf = self._design.brbf or BrbfSettings()
        self._labels = labels_for(project.meta.units)
        self._elements = {e.id: e for e in project.elements if len(e.nodes) == 2}
        self._offered = sorted(e for e in selected_elements if e in self._elements)
        self._report: BrbfReport | None = None
        self.select_failing_requested = False

        root = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Each brace is one element from work point to work point, usually a truss of "
                "area Keff Asc. Asc, Fysc, the yielding length, ω and β come from the "
                "manufacturer's qualification tests; Ry Fysc is the upper bound of the core's "
                "yield stress (0 = Ry Fysc with the steel check's Ry)."
            )
        )
        intro.setWordWrap(True)
        root.addWidget(intro)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self._build_braces(brbf)
        self._build_deformation(brbf)
        self._build_results()
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.select_failing = QPushButton(tr("Select Failing Braces"))
        self.select_failing.setEnabled(False)
        self.select_failing.clicked.connect(self._on_select_failing)
        buttons.addButton(self.select_failing, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.check()

    # ── braces ──────────────────────────────────────────────────────
    def _build_braces(self, brbf: BrbfSettings) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.braces = QTableWidget(0, len(_BRACE_HEADERS))
        area, stress = f"{self._labels.length}²", self._labels.stress
        units = ("", area, stress, stress, "", "", "", "", "")
        self.braces.setHorizontalHeaderLabels(
            [f"{tr(h)} [{u}]" if u else tr(h) for h, u in zip(_BRACE_HEADERS, units, strict=True)]
        )
        layout.addWidget(self.braces, 1)
        row = QHBoxLayout()
        self.add_selected = QPushButton(tr("Add Selected Elements"))
        self.add_selected.setEnabled(bool(self._offered))
        self.add_selected.clicked.connect(self._on_add_selected)
        remove = QPushButton(tr("Remove Brace"))
        remove.clicked.connect(lambda: self.braces.removeRow(self.braces.currentRow()))
        row.addWidget(self.add_selected)
        row.addWidget(remove)
        row.addStretch(1)
        layout.addLayout(row)
        for brace in brbf.braces:
            self._add_brace(brace)
        self.tabs.addTab(page, tr("Braces"))

    def _add_brace(self, brace: BrbBrace) -> None:
        r = self.braces.rowCount()
        self.braces.insertRow(r)
        element = self._elements.get(brace.element_id)
        item = QTableWidgetItem(element_label(element) if element else str(brace.element_id))
        item.setData(Qt.ItemDataRole.UserRole, brace.element_id)
        item.setData(TESTED_STRAIN, brace.tested_strain)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.braces.setItem(r, 0, item)
        values = (
            brace.asc,
            brace.fysc,
            brace.fysc_max or 0.0,
            brace.keff,
            brace.yield_ratio,
            brace.omega,
            brace.beta,
            100.0 * (brace.tested_strain or 0.0),
        )
        for c, value in enumerate(values, start=1):
            self.braces.setCellWidget(r, c, _field(value))

    def _analysis_area(self, element: Any) -> float:
        area = getattr(element, "area", None)
        if area is not None:
            return float(area)
        section = next(
            (s for s in self._project.sections if s.id == getattr(element, "section_id", -1)),
            None,
        )
        return float(getattr(section, "A", 0.0) or 0.0)

    def _on_add_selected(self) -> None:
        listed = {b.element_id for b in self.brace_list()}
        last = self.brace_list()[-1] if self.brace_list() else None
        fy, _fu = project_steel(self._design, self._project.meta.units)
        for eid in self._offered:
            if eid in listed:
                continue
            keff = last.keff if last else 1.0
            area = self._analysis_area(self._elements[eid]) / keff
            self._add_brace(
                BrbBrace(
                    element_id=eid,
                    asc=area if area > 0.0 else 1.0,
                    fysc=last.fysc if last else fy,
                    fysc_max=last.fysc_max if last else None,
                    keff=keff,
                    yield_ratio=last.yield_ratio if last else 0.7,
                    omega=last.omega if last else 1.0,
                    beta=last.beta if last else 1.0,
                    tested_strain=last.tested_strain if last else None,
                )
            )

    def brace_list(self) -> list[BrbBrace]:
        out: list[BrbBrace] = []
        for r in range(self.braces.rowCount()):
            item = self.braces.item(r, 0)
            if item is None:
                continue
            v = [self.braces.cellWidget(r, c).value() for c in range(1, 9)]  # type: ignore[attr-defined]
            if v[0] <= 0.0 or v[1] <= 0.0 or v[3] <= 0.0 or not 0.0 < v[4] <= 1.0:
                continue
            out.append(
                BrbBrace(
                    element_id=int(item.data(Qt.ItemDataRole.UserRole)),
                    asc=v[0],
                    fysc=v[1],
                    fysc_max=v[2] if v[2] > 0.0 else None,
                    keff=v[3],
                    yield_ratio=v[4],
                    omega=max(v[5], 1.0),
                    beta=max(v[6], 1.0),
                    tested_strain=_from_percent(v[7], item.data(TESTED_STRAIN))
                    if v[7] > 0.0
                    else None,
                )
            )
        return out

    # ── deformation ─────────────────────────────────────────────────
    def _build_deformation(self, brbf: BrbfSettings) -> None:
        page = QWidget()
        form = QFormLayout(page)
        self.cd = _field(brbf.cd, 0.1)
        form.addRow(tr("Deflection amplification Cd:"), self.cd)
        self.ie = _field(brbf.ie, 0.1)
        form.addRow(tr("Importance factor Ie:"), self.ie)
        self._min_drift = brbf.min_drift
        self.min_drift = _field(100.0 * brbf.min_drift, 0.1)
        form.addRow(tr("Minimum storey drift %:"), self.min_drift)
        note = QLabel(
            tr(
                "Design earthquake cases (ρ = 1) the brace deformation is read from; none "
                "ticked = every case named as an earthquake."
            )
        )
        note.setWordWrap(True)
        form.addRow(note)
        self.cases = QListWidget()
        chosen = {name.strip().upper() for name in brbf.drift_cases}
        for case in self._project.analyses:
            if not isinstance(case, StaticCase | ResponseSpectrumCase):
                continue
            item = QListWidgetItem(case.name or f"#{case.id}")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            ticked = (case.name or "").strip().upper() in chosen
            item.setCheckState(Qt.CheckState.Checked if ticked else Qt.CheckState.Unchecked)
            self.cases.addItem(item)
        form.addRow(self.cases)
        self.tabs.addTab(page, tr("Deformation"))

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
        brbf = BrbfSettings(
            braces=self.brace_list(),
            cd=self.cd.value(),
            ie=self.ie.value(),
            min_drift=_from_percent(min(self.min_drift.value(), 99.0), self._min_drift),
            drift_cases=[
                self.cases.item(k).text()
                for k in range(self.cases.count())
                if self.cases.item(k).checkState() == Qt.CheckState.Checked
            ],
        )
        empty = brbf == BrbfSettings()
        return self._design.model_copy(update={"brbf": None if empty else brbf})

    def report(self) -> BrbfReport | None:
        return self._report

    def failing_elements(self) -> set[int]:
        if self._report is None:
            return set()
        return {r.element_id for r in self._report.failing}

    def _on_select_failing(self) -> None:
        self.select_failing_requested = True
        self.accept()

    def check(self) -> None:
        """Run the check on what the dialog holds now."""
        self._report = brbf_check(self._project, self._results, self.settings())
        report = self._report
        language = current_language()
        self.summary.setText(translate_design(report.summary(), language) if report.rows else "")
        self.select_failing.setEnabled(bool(report.failing))
        self.table.setRowCount(len(report.rows))
        for r, row in enumerate(report.rows):
            d = row.deformation
            values = (
                row.label,
                shown_number(row.pu),
                shown_number(row.strength),
                shown_number(row.ratio),
                shown_number(row.tension),
                shown_number(row.compression),
                shown_number(d.two_delta_bm) if d else "",
                rounded("{:.2f}", 100.0 * d.strain) if d else "",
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

        f = format_number
        lines = [f"<b>{row.label}</b>"]
        if row.strength > 0.0:
            lines.append(
                f"Lwp = {f(row.length)}, Lysc = {f(row.lysc)}, Pysc = Fysc Asc = {f(row.pysc)} "
                f"(F4-1)"
            )
            lines.append(
                f"Pu = {f(row.pu)} ({t(row.load_set)}) / {f(row.strength)} = {f(row.ratio)}"
            )
            lines.append(f"ωRyPysc = {f(row.tension)}, βωRyPysc = {f(row.compression)} (F4.2a)")
        d = row.deformation
        if d is not None:
            lines.append(
                f"{t(row.drift_case)}: Δb = {f(d.delta_b)}, 2Cdδxe/(Ie h) = {f(d.drift_ratio)}, "
                f"{tr('scale')} {f(d.scale)}, 2Δbm = {f(d.two_delta_bm)}, "
                f"ε = 2Δbm / Lysc = {100.0 * d.strain:.2f} %"
            )
        lines += [t(note) for note in row.notes]
        self.detail.setHtml("<br>".join(lines))


__all__ = ["BrbBracesDialog"]
