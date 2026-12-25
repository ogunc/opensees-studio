"""Design → Steel Joists (SJI 100-2020): the catalog, the members, the loads and the check.

The program ships no load table. The **Catalog** tab imports the K and LH
tables of the user's own SJI (or manufacturer's) PDF, or a CSV, through
:mod:`services.joist_catalog`; the **Joists** tab gives each member of the model
a designation from the catalog, or a joist girder designation such as
``44G8N15.5K``; the check is :mod:`services.joist_check`. OK hands the settings
back; the controller stores them in one undo step.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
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
from opensees_studio.core.design.joist_model import JoistCatalogEntry, JoistMember, JoistSettings
from opensees_studio.core.design.members import design_members
from opensees_studio.core.design.settings import DesignLoadSet, DesignSettings
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.labels import label_of
from opensees_studio.core.number_format import format_number, shown_number
from opensees_studio.services.design_i18n import translate_design
from opensees_studio.services.joist_catalog import from_csv, merge, parse_pages, read_pdf, to_csv
from opensees_studio.services.joist_check import JoistReport, joist_check
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import table_item

_FAIL = QColor("#f8d7da")
_CATALOG_HEADERS = ("Designation", "Method", "Depth [in]", "Weight [lb/ft]", "Spans [ft]")
_MEMBER_HEADERS = ("Member", "Designation")
_RESULT_HEADERS = ("Member", "Designation", "Span [ft]", "Ratio", "Status")


class SteelJoistsDialog(FittedDialog):
    """SJI joist catalog, members and check."""

    def __init__(
        self,
        project: Any,
        case_results: Mapping[int, Any],
        selected_elements: Collection[int] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Steel Joists (SJI 100-2020)"))
        self.resize(980, 640)
        self._project = project
        self._results = case_results
        self._design: DesignSettings = project.design or DesignSettings()
        joists = self._design.joists or JoistSettings()
        self._catalog: list[JoistCatalogEntry] = list(joists.catalog)
        elements = {e.id: e for e in project.elements}
        members = [
            m
            for m in design_members(project)
            if all(isinstance(elements.get(e), FRAME_ELEMENT_CLASSES) for e in m.element_ids)
        ]
        member_of = {eid: m.id for m in members for eid in m.element_ids}
        self._offered = sorted({member_of[e] for e in selected_elements if e in member_of})
        self._report: JoistReport | None = None

        root = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Open-web steel joists (K, LH) checked against the load tables of your own "
                "copy of SJI 100-2020: the total load against the table, the live load "
                "against the red L/360 load prorated to the limit; joist girders against "
                "the panel point load P of their designation. The program ships no table: "
                "import yours."
            )
        )
        intro.setWordWrap(True)
        root.addWidget(intro)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self._build_catalog()
        self._build_members(joists)
        self._build_loads(joists)
        self._build_results()
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.check()

    # ── catalog ─────────────────────────────────────────────────────
    def _build_catalog(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.catalog_table = QTableWidget(0, len(_CATALOG_HEADERS))
        self.catalog_table.setHorizontalHeaderLabels([tr(h) for h in _CATALOG_HEADERS])
        self.catalog_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.catalog_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(self.catalog_table, 1)
        row = QHBoxLayout()
        for text, slot in (
            ("Import PDF…", self._on_import_pdf),
            ("Import CSV…", self._on_import_csv),
            ("Export CSV…", self._on_export_csv),
            ("Remove", self._on_remove_entries),
        ):
            button = QPushButton(tr(text))
            button.clicked.connect(slot)
            row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)
        self.import_status = QLabel()
        self.import_status.setWordWrap(True)
        layout.addWidget(self.import_status)
        self._fill_catalog()
        self.tabs.addTab(page, tr("Catalog"))

    def _fill_catalog(self) -> None:
        self.catalog_table.setRowCount(len(self._catalog))
        for r, entry in enumerate(self._catalog):
            spans = (
                f"{format_number(entry.spans[0])} - {format_number(entry.spans[-1])}"
                if entry.spans
                else ""
            )
            values = (
                entry.designation,
                entry.method,
                shown_number(entry.depth),
                shown_number(entry.weight),
                spans,
            )
            for c, text in enumerate(values):
                self.catalog_table.setItem(r, c, table_item(text))
        self.catalog_table.resizeColumnsToContents()

    def add_entries(self, entries: list[JoistCatalogEntry]) -> None:
        """Merge ``entries`` into the catalog (a designation of the same method is replaced)."""
        self._catalog = merge(self._catalog, entries)
        self._fill_catalog()

    def _on_import_pdf(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Import PDF…"), "", "PDF (*.pdf)")
        if not path:
            return
        pages, ok = QInputDialog.getText(
            self,
            tr("Pages"),
            tr("Pages of the K and LH tables (e.g. 2-5, 11-14), blank for all:"),
        )
        if not ok:
            return
        try:
            found = read_pdf(path, parse_pages(pages) if pages.strip() else None)
        except (OSError, ValueError, RuntimeError) as exc:
            self.import_status.setText(str(exc))
            return
        self.add_entries(found.entries)
        lines = [tr("{n} designation(s) read.").format(n=len(found.entries)), *found.skipped]
        self.import_status.setText("\n".join(lines))

    def _on_import_csv(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Import CSV…"), "", "CSV (*.csv)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as handle:
                entries = from_csv(handle.read())
        except (OSError, ValueError, KeyError) as exc:
            self.import_status.setText(str(exc))
            return
        self.add_entries(entries)
        self.import_status.setText(tr("{n} designation(s) read.").format(n=len(entries)))

    def _on_export_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, tr("Export CSV…"), "joists.csv", "CSV (*.csv)")
        if path:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(to_csv(self._catalog))

    def _on_remove_entries(self) -> None:
        rows = sorted({i.row() for i in self.catalog_table.selectedIndexes()}, reverse=True)
        for r in rows:
            del self._catalog[r]
        self._fill_catalog()

    # ── members ─────────────────────────────────────────────────────
    def _build_members(self, joists: JoistSettings) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        note = QLabel(
            tr(
                "A designation of the catalog (16K5, 28LH09) for the design method of the "
                "project, or a joist girder: depth G spaces N load K (service) or F "
                "(factored), e.g. 44G8N15.5K."
            )
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        self.members = QTableWidget(0, len(_MEMBER_HEADERS))
        self.members.setHorizontalHeaderLabels([tr(h) for h in _MEMBER_HEADERS])
        layout.addWidget(self.members, 1)
        row = QHBoxLayout()
        add = QPushButton(tr("Add Selected Members"))
        add.setEnabled(bool(self._offered))
        add.clicked.connect(self._on_add_selected)
        remove = QPushButton(tr("Remove Joist"))
        remove.clicked.connect(lambda: self.members.removeRow(self.members.currentRow()))
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch(1)
        layout.addLayout(row)
        for member in joists.members:
            self._add_member(member)
        self.tabs.addTab(page, tr("Joists"))

    def _add_member(self, member: JoistMember) -> None:
        r = self.members.rowCount()
        self.members.insertRow(r)
        label = QTableWidgetItem(label_of(self._project, "element", member.element_id))
        label.setData(Qt.ItemDataRole.UserRole, member.element_id)
        label.setFlags(label.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.members.setItem(r, 0, label)
        combo = QComboBox()
        combo.setEditable(True)
        names = sorted({e.designation for e in self._catalog})
        combo.addItems(names)
        combo.setCurrentText(member.designation)
        self.members.setCellWidget(r, 1, combo)

    def _on_add_selected(self) -> None:
        have = {m.element_id for m in self.member_list()}
        first = self._catalog[0].designation if self._catalog else "10K1"
        for member_id in self._offered:
            if member_id not in have:
                self._add_member(JoistMember(element_id=member_id, designation=first))

    def member_list(self) -> list[JoistMember]:
        out: list[JoistMember] = []
        for r in range(self.members.rowCount()):
            item = self.members.item(r, 0)
            combo = self.members.cellWidget(r, 1)
            if item is None or not isinstance(combo, QComboBox):
                continue
            text = combo.currentText().strip().upper()
            if text:
                out.append(
                    JoistMember(
                        element_id=int(item.data(Qt.ItemDataRole.UserRole)), designation=text
                    )
                )
        return out

    # ── loads ───────────────────────────────────────────────────────
    def _build_loads(self, joists: JoistSettings) -> None:
        page = QWidget()
        form = QFormLayout(page)
        self.default_live = QCheckBox(tr("The live load cases (by their names)"))
        self.default_live.setChecked(joists.live_cases is None)
        self.live = QListWidget()
        ids = None if joists.live_cases is None else {s.ref_id for s in joists.live_cases}
        for case in self._project.analyses:
            if not isinstance(case, StaticCase):
                continue
            item = QListWidgetItem(case.name or f"#{case.id}")
            item.setData(Qt.ItemDataRole.UserRole, case.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            checked = ids is not None and case.id in ids
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            self.live.addItem(item)
        self.default_live.toggled.connect(self.live.setDisabled)
        self.live.setDisabled(joists.live_cases is None)
        form.addRow(tr("Live load deflection cases:"), self.default_live)
        form.addRow("", self.live)
        self.live_limit = FloatField()
        self.live_limit.setRange(1.0, 1e6)
        self.live_limit.setValue(joists.live_limit)
        self.live_limit.setToolTip(
            tr("SJI 100 5.10: floors L/360; roofs L/360 under plaster, L/240 otherwise.")
        )
        form.addRow(tr("Live load deflection limit L /"), self.live_limit)
        self.tabs.addTab(page, tr("Loads"))

    # ── settings and check ─────────────────────────────────────────
    def settings(self) -> DesignSettings:
        """The project's design settings with what the dialog holds."""
        live_cases = None
        if not self.default_live.isChecked():
            live_cases = [
                DesignLoadSet(
                    source="case", ref_id=int(self.live.item(k).data(Qt.ItemDataRole.UserRole))
                )
                for k in range(self.live.count())
                if self.live.item(k).checkState() == Qt.CheckState.Checked
            ]
        joists = JoistSettings(
            catalog=self._catalog,
            members=self.member_list(),
            live_cases=live_cases,
            live_limit=self.live_limit.value(),
        )
        empty = joists == JoistSettings()
        return self._design.model_copy(update={"joists": None if empty else joists})

    def report(self) -> JoistReport | None:
        return self._report

    def _build_results(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        top = QHBoxLayout()
        run = QPushButton(tr("Check"))
        run.clicked.connect(self.check)
        top.addWidget(run)
        self.summary = QLabel()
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
        self._report = joist_check(self._project, self._results, self.settings())
        report = self._report
        language = current_language()
        self.summary.setText(translate_design(report.summary(), language) if report.rows else "")
        self.table.setRowCount(len(report.rows))
        for r, row in enumerate(report.rows):
            values = (
                row.label,
                row.designation,
                shown_number(row.span),
                shown_number(row.ratio) if row.result else "",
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

        lines = [f"<b>{row.label} {row.designation}</b>"]
        if row.load_set:
            lines.append(f"{tr('Load set')}: {t(row.load_set)}")
        result = row.result
        if result is not None and result.checks:
            lines.append("<table cellspacing='4'>")
            for check in result.checks:
                lines.append(
                    f"<tr><td>{t(check.name)}</td><td>{t(check.equation)}</td>"
                    f"<td>{format_number(check.demand)}</td>"
                    f"<td>{format_number(check.capacity)}</td>"
                    f"<td><b>{format_number(check.ratio)}</b></td></tr>"
                )
            lines.append("</table>")
            if result.inertia > 0.0:
                lines.append(f"I = {format_number(result.inertia)} in⁴")
        lines += [f"<p>{t(note)}</p>" for note in row.notes]
        self.detail.setHtml("<br>".join(lines))


__all__ = ["SteelJoistsDialog"]
