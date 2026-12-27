"""Design → EBF Links (AISC 341-22 F3): the links of eccentrically braced frames.

The numbers are in :mod:`core.design.ebf`; the forces and the storey drift come
from the results in memory through :mod:`services.ebf_check`. The dialog edits
``DesignSettings.ebf``: the links (the frame elements selected in the model are
offered), what the model cannot tell about each one (its clear length, the beam
length, its Fy), the deflection amplification and the design earthquake cases,
and shows the check of what is on screen. OK hands the settings back; the
controller stores them in one undo step.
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

from opensees_studio.core import StaticCase
from opensees_studio.core.design.ebf_model import EbfLink, EbfSettings
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.labels import element_label
from opensees_studio.core.number_format import shown_number
from opensees_studio.core.units import labels_for
from opensees_studio.services.design_i18n import translate_design
from opensees_studio.services.ebf_check import EbfReport, ebf_check
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import table_item

_FAIL = QColor("#f8d7da")
_LINK_HEADERS = ("Link", "Link length e", "Beam length L", "Fy")
_RESULT_HEADERS = (
    "Link",
    "Shape",
    "e / (Mp/Vp)",
    "Vu",
    "φVn or Vn/Ω",
    "Ratio",
    "γp",
    "γp limit",
    "Stiffener spacing",
    "1.25RyVn",
    "α",
    "Status",
)


def _field(value: float, low: float = 0.0) -> FloatField:
    field = FloatField()
    field.setRange(low, 1e15)
    field.setValue(value)
    return field


class EbfLinksDialog(FittedDialog):
    """EBF links, what the model cannot tell about them and the AISC 341-22 F3 check."""

    def __init__(
        self,
        project: Any,
        case_results: Mapping[int, Any],
        selected_elements: Collection[int] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("EBF Links (AISC 341-22 F3)"))
        self.resize(1050, 600)
        self._project = project
        self._results = case_results
        self._design: DesignSettings = project.design or DesignSettings()
        ebf = self._design.ebf or EbfSettings()
        self._labels = labels_for(project.meta.units)
        self._elements = {e.id: e for e in project.elements if len(e.nodes) == 2}
        self._offered = sorted(e for e in selected_elements if e in self._elements)
        self._report: EbfReport | None = None
        self.select_failing_requested = False

        root = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Each link is one frame element with an I-shaped section, between the brace "
                "connections or between a brace and the column. 0 = taken from the model: "
                "e is the element's length, L the beam from column to column, Fy the project's."
            )
        )
        intro.setWordWrap(True)
        root.addWidget(intro)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self._build_links(ebf)
        self._build_rotation(ebf)
        self._build_results()
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.select_failing = QPushButton(tr("Select Failing Links"))
        self.select_failing.setEnabled(False)
        self.select_failing.clicked.connect(self._on_select_failing)
        buttons.addButton(self.select_failing, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.check()

    # ── links ───────────────────────────────────────────────────────
    def _build_links(self, ebf: EbfSettings) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.links = QTableWidget(0, len(_LINK_HEADERS))
        length, stress = self._labels.length, self._labels.stress
        units = ("", length, length, stress)
        self.links.setHorizontalHeaderLabels(
            [f"{tr(h)} [{u}]" if u else tr(h) for h, u in zip(_LINK_HEADERS, units, strict=True)]
        )
        layout.addWidget(self.links, 1)
        row = QHBoxLayout()
        self.add_selected = QPushButton(tr("Add Selected Elements"))
        self.add_selected.setEnabled(bool(self._offered))
        self.add_selected.clicked.connect(self._on_add_selected)
        remove = QPushButton(tr("Remove Link"))
        remove.clicked.connect(lambda: self.links.removeRow(self.links.currentRow()))
        row.addWidget(self.add_selected)
        row.addWidget(remove)
        row.addStretch(1)
        layout.addLayout(row)
        for link in ebf.links:
            self._add_link(link)
        self.tabs.addTab(page, tr("Links"))

    def _add_link(self, link: EbfLink) -> None:
        r = self.links.rowCount()
        self.links.insertRow(r)
        element = self._elements.get(link.element_id)
        item = QTableWidgetItem(element_label(element) if element else str(link.element_id))
        item.setData(Qt.ItemDataRole.UserRole, link.element_id)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.links.setItem(r, 0, item)
        for c, value in enumerate((link.length, link.bay, link.fy), start=1):
            self.links.setCellWidget(r, c, _field(value or 0.0))

    def _on_add_selected(self) -> None:
        listed = {k.element_id for k in self.link_list()}
        for eid in self._offered:
            if eid not in listed:
                self._add_link(EbfLink(element_id=eid))

    def link_list(self) -> list[EbfLink]:
        out: list[EbfLink] = []
        for r in range(self.links.rowCount()):
            item = self.links.item(r, 0)
            if item is None:
                continue
            v = [self.links.cellWidget(r, c).value() for c in range(1, 4)]  # type: ignore[attr-defined]
            out.append(
                EbfLink(
                    element_id=int(item.data(Qt.ItemDataRole.UserRole)),
                    length=v[0] if v[0] > 0.0 else None,
                    bay=v[1] if v[1] > 0.0 else None,
                    fy=v[2] if v[2] > 0.0 else None,
                )
            )
        return out

    # ── rotation ────────────────────────────────────────────────────
    def _build_rotation(self, ebf: EbfSettings) -> None:
        page = QWidget()
        form = QFormLayout(page)
        self.cd = _field(ebf.cd, 0.1)
        form.addRow(tr("Deflection amplification Cd:"), self.cd)
        self.ie = _field(ebf.ie, 0.1)
        form.addRow(tr("Importance factor Ie:"), self.ie)
        note = QLabel(
            tr(
                "Design earthquake static cases (ρ = 1) the storey drift is read from; none "
                "ticked = every static case named as an earthquake."
            )
        )
        note.setWordWrap(True)
        form.addRow(note)
        self.cases = QListWidget()
        chosen = {name.strip().upper() for name in ebf.drift_cases}
        for case in self._project.analyses:
            if not isinstance(case, StaticCase):
                continue
            item = QListWidgetItem(case.name or f"#{case.id}")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            ticked = (case.name or "").strip().upper() in chosen
            item.setCheckState(Qt.CheckState.Checked if ticked else Qt.CheckState.Unchecked)
            self.cases.addItem(item)
        form.addRow(self.cases)
        self.tabs.addTab(page, tr("Rotation"))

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
        ebf = EbfSettings(
            links=self.link_list(),
            cd=self.cd.value(),
            ie=self.ie.value(),
            drift_cases=[
                self.cases.item(k).text()
                for k in range(self.cases.count())
                if self.cases.item(k).checkState() == Qt.CheckState.Checked
            ],
        )
        empty = ebf == EbfSettings()
        return self._design.model_copy(update={"ebf": None if empty else ebf})

    def report(self) -> EbfReport | None:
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
        self._report = ebf_check(self._project, self._results, self.settings())
        report = self._report
        language = current_language()
        self.summary.setText(translate_design(report.summary(), language) if report.rows else "")
        self.select_failing.setEnabled(bool(report.failing))
        self.table.setRowCount(len(report.rows))
        f = shown_number
        for r, row in enumerate(report.rows):
            rotation, stiff = row.rotation, row.stiffeners
            values = (
                row.label,
                row.shape,
                f(row.length_ratio) if row.strength else "",
                f(row.vr),
                f(row.available),
                f(row.ratio),
                f(rotation.gamma_p) if rotation else "",
                f(row.rotation_limit) if row.strength else "",
                f(stiff.spacing) if stiff and stiff.spacing is not None else "",
                f(row.adjusted),
                f(row.alpha) if row.alpha is not None else "",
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
        lines = [f"<b>{row.label}</b> {row.shape}"]
        s = row.strength
        if s is not None:
            lines.append(
                f"Alw = {f(s.alw)}, αsPr/Py = {f(s.axial_ratio)}, Vp = {f(s.vp)}, "
                f"Mp = {f(s.mp)}, 2Mp/e = {f(2.0 * s.mp / row.e)}, Vn = {f(s.vn)} (F3.5b.2)"
            )
            lines.append(
                f"e = {f(row.e)} = {f(row.length_ratio)} Mp/Vp"
                + (f", e max = {f(row.e_limit)} (F3.5b.3)" if row.e_limit is not None else "")
            )
        if row.load_set:
            lines.append(
                f"Vu = {f(row.vr)}, Pu = {f(row.pr)} ({t(row.load_set)}) / {f(row.available)} "
                f"= {f(row.ratio)}"
            )
        rotation = row.rotation
        if rotation is not None:
            lines.append(
                f"{t(row.drift_case)}: θe = {f(rotation.theta_e)}, θp = {f(rotation.theta_p)}, "
                f"L = {f(rotation.bay)}, γp = (L/e) θp = {f(rotation.gamma_p)} ≤ "
                f"{f(row.rotation_limit)} (F3.4a)"
            )
        stiff = row.stiffeners
        if stiff is not None:
            text = f"{tr('End stiffeners')}: 2 × {f(stiff.end_width)} × {f(stiff.end_thickness)}"
            if stiff.spacing is not None:
                text += f"; {tr('intermediate every')} {f(stiff.spacing)}"
            if stiff.at_ends:
                text += f"; {tr('intermediate at')} {f(stiff.end_offset)} {tr('from each end')}"
            if stiff.spacing is not None or stiff.at_ends:
                sides = tr("both sides") if stiff.both_sides else tr("one side")
                text += f" ({sides}, {f(stiff.width)} × {f(stiff.thickness)})"
            lines.append(text + " (F3.5b.4)")
        for item in row.slenderness:
            lines.append(
                f"{tr(item.element)}: {f(item.ratio)} ≤ {f(item.limit)} (D1.1 case {item.case})"
            )
        if row.alpha is not None:
            lines.append(
                f"1.25 Ry Vn = {f(row.adjusted)}, VE = {f(row.v_e)}, α = {f(row.alpha)} (F3.3)"
            )
        lines += [t(note) for note in row.notes]
        self.detail.setHtml("<br>".join(lines))


__all__ = ["EbfLinksDialog"]
