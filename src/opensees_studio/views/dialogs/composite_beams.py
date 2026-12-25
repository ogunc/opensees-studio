"""Design → Composite Beams (AISC 360-22 Chapter I): slabs, beams, loads and the check.

The numbers are in :mod:`core.design.composite_beam`; the demands come from the
results in memory through :mod:`services.composite_beams`. The dialog edits
``DesignSettings.composite``: the slabs (Define → Steel Deck Slab adds one), the
beams (the members selected in the model are offered), the construction and
live load cases, and shows the check of what is on screen. OK hands the
settings back; the controller stores them in one undo step.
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
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import StaticCase
from opensees_studio.core.design.composite_model import (
    CompositeBeam,
    CompositeDeck,
    CompositeSettings,
)
from opensees_studio.core.design.members import design_members
from opensees_studio.core.design.settings import DesignLoadSet, DesignSettings
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.labels import label_of
from opensees_studio.core.number_format import format_number, shown_number
from opensees_studio.core.units import labels_for
from opensees_studio.services.composite_beams import CompositeReport, composite_beam_check
from opensees_studio.services.design_i18n import translate_design
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.stored_values import edited, keep_stored, stored_of
from opensees_studio.views.table_copy import rounded, table_item

_FAIL = QColor("#f8d7da")
_NEW_DECK = CompositeDeck(name="-", tc=1.0, fc=1.0, wc=1.0)
"""What a slab added here starts from; its row gives every value."""
_ORIENTATIONS = (
    ("perpendicular", "Ribs perpendicular to the beam"),
    ("parallel", "Ribs parallel to the beam"),
    ("solid", "Solid slab (no deck)"),
)
_DECK_HEADERS = ("Name", "hr", "wr", "Pitch", "tc", "f'c", "wc", "Lightweight")
_BEAM_HEADERS = (
    "Beam",
    "Slab",
    "Deck ribs",
    "Studs per rib",
    "Strong position",
    "Studs per half span",
    "Shored",
    "Spacing left",
    "Spacing right",
    "Edge left",
    "Edge right",
)
_RESULT_HEADERS = (
    "Beam",
    "Shape",
    "b",
    "Studs per half span",
    "Composite",
    "φMn or Mn/Ω",
    "Ratio",
    "Status",
)


def _optional(field: FloatField) -> float | None:
    """A FloatField left at 0 means "not given"."""
    value = field.value()
    return value if value > 0.0 else None


class CompositeBeamsDialog(FittedDialog):
    """Slabs, composite beams, their load cases, and the AISC 360-22 Chapter I check."""

    def __init__(
        self,
        project: Any,
        case_results: Mapping[int, Any],
        selected_elements: Collection[int] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Composite Beams (AISC 360-22 Chapter I)"))
        self.resize(1100, 640)
        self._project = project
        self._results = case_results
        self._design: DesignSettings = project.design or DesignSettings()
        composite = self._design.composite or CompositeSettings()
        self._labels = labels_for(project.meta.units)
        self._members = {
            m.id: m
            for m in design_members(project)
            if all(
                isinstance(e, FRAME_ELEMENT_CLASSES)
                for e in project.elements
                if e.id in m.element_ids
            )
        }
        member_of = {eid: m.id for m in self._members.values() for eid in m.element_ids}
        self._offered = sorted({member_of[e] for e in selected_elements if e in member_of})
        self._report: CompositeReport | None = None
        self.select_failing_requested = False

        root = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Steel beams acting with a concrete slab through headed studs: effective "
                "width, stud strength, plastic moment, construction stage, shear, studs and "
                "live load deflection with the lower-bound or equivalent moment of inertia."
            )
        )
        intro.setWordWrap(True)
        root.addWidget(intro)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self._build_slabs(composite)
        self._build_beams(composite)
        self._build_loads(composite)
        self._build_results()
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.select_failing = QPushButton(tr("Select Failing Beams"))
        self.select_failing.setEnabled(False)
        self.select_failing.clicked.connect(self._on_select_failing)
        buttons.addButton(self.select_failing, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.check()

    # ── slabs ───────────────────────────────────────────────────────
    def _build_slabs(self, composite: CompositeSettings) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        note = QLabel(
            tr(
                "hr is the rib height (0 for a solid slab), wr the average width of a "
                "concrete rib, tc the concrete above the deck and wc the unit weight of the "
                "concrete. Define → Steel Deck Slab Wizard adds its slab here."
            )
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        self.decks = QTableWidget(0, len(_DECK_HEADERS))
        length, stress = self._labels.length, self._labels.stress
        units = ("", length, length, length, length, stress, f"{self._labels.force}/{length}³", "")
        self.decks.setHorizontalHeaderLabels(
            [f"{tr(h)} [{u}]" if u else tr(h) for h, u in zip(_DECK_HEADERS, units, strict=True)]
        )
        layout.addWidget(self.decks, 1)
        row = QHBoxLayout()
        add = QPushButton(tr("Add Slab"))
        add.clicked.connect(lambda: self._add_deck(None))
        remove = QPushButton(tr("Remove Slab"))
        remove.clicked.connect(lambda: self.decks.removeRow(self.decks.currentRow()))
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch(1)
        layout.addLayout(row)
        for deck in composite.decks:
            self._add_deck(deck)
        self.tabs.addTab(page, tr("Slabs"))

    def _add_deck(self, deck: CompositeDeck | None) -> None:
        r = self.decks.rowCount()
        self.decks.insertRow(r)
        name = QTableWidgetItem(deck.name if deck else f"Slab {r + 1}")
        keep_stored(name, deck)
        self.decks.setItem(r, 0, name)
        values = (
            (deck.hr, deck.wr, deck.pitch, deck.tc, deck.fc, deck.wc)
            if deck
            else (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        )
        for c, value in enumerate(values, start=1):
            field = FloatField()
            field.setRange(0.0, 1e15)
            field.setValue(value)
            self.decks.setCellWidget(r, c, field)
        light = QCheckBox()
        light.setChecked(bool(deck and deck.lightweight))
        self.decks.setCellWidget(r, 7, light)

    def deck_list(self) -> list[CompositeDeck]:
        out: list[CompositeDeck] = []
        for r in range(self.decks.rowCount()):
            item = self.decks.item(r, 0)
            name = item.text().strip() if item is not None else ""
            values = [self.decks.cellWidget(r, c).value() for c in range(1, 7)]  # type: ignore[attr-defined]
            if not name or values[3] <= 0.0 or values[4] <= 0.0 or values[5] <= 0.0:
                continue
            light = self.decks.cellWidget(r, 7)
            out.append(
                edited(
                    stored_of(item, _NEW_DECK),
                    name=name,
                    hr=values[0],
                    wr=values[1],
                    pitch=values[2],
                    tc=values[3],
                    fc=values[4],
                    wc=values[5],
                    lightweight=bool(light.isChecked()),  # type: ignore[attr-defined]
                )
            )
        return out

    # ── beams ───────────────────────────────────────────────────────
    def _build_beams(self, composite: CompositeSettings) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        note = QLabel(
            tr(
                "Studs per half span blank: the check designs the number. Spacing blank: "
                "the distance to the next parallel beam in the model. Edge: the distance to "
                "the slab edge of a beam at the edge."
            )
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        self.beams = QTableWidget(0, len(_BEAM_HEADERS))
        self.beams.setHorizontalHeaderLabels([tr(h) for h in _BEAM_HEADERS])
        layout.addWidget(self.beams, 1)
        row = QHBoxLayout()
        self.add_selected = QPushButton(tr("Add Selected Members"))
        self.add_selected.setEnabled(bool(self._offered))
        self.add_selected.clicked.connect(self._on_add_selected)
        remove = QPushButton(tr("Remove Beam"))
        remove.clicked.connect(lambda: self.beams.removeRow(self.beams.currentRow()))
        row.addWidget(self.add_selected)
        row.addWidget(remove)
        row.addStretch(1)
        layout.addLayout(row)
        for beam in composite.beams:
            self._add_beam(beam)
        self.tabs.addTab(page, tr("Beams"))

    def _deck_names(self) -> list[str]:
        return [d.name for d in self.deck_list()]

    def _on_add_selected(self) -> None:
        have = {self._beam_id(r) for r in range(self.beams.rowCount())}
        names = self._deck_names()
        for member_id in self._offered:
            if member_id not in have and names:
                self._add_beam(CompositeBeam(element_id=member_id, deck=names[0]))

    def _beam_id(self, r: int) -> int:
        item = self.beams.item(r, 0)
        return int(item.data(Qt.ItemDataRole.UserRole)) if item is not None else 0

    def _add_beam(self, beam: CompositeBeam) -> None:
        r = self.beams.rowCount()
        self.beams.insertRow(r)
        label = QTableWidgetItem(label_of(self._project, "element", beam.element_id))
        label.setData(Qt.ItemDataRole.UserRole, beam.element_id)
        label.setFlags(label.flags() & ~Qt.ItemFlag.ItemIsEditable)
        keep_stored(label, beam)
        self.beams.setItem(r, 0, label)
        deck = QComboBox()
        names = self._deck_names()
        if beam.deck not in names:
            names.append(beam.deck)
        deck.addItems(names)
        deck.setCurrentText(beam.deck)
        self.beams.setCellWidget(r, 1, deck)
        orientation = QComboBox()
        for key, text in _ORIENTATIONS:
            orientation.addItem(tr(text), key)
        orientation.setCurrentIndex([k for k, _ in _ORIENTATIONS].index(beam.orientation))
        self.beams.setCellWidget(r, 2, orientation)
        per_rib = QSpinBox()
        per_rib.setRange(1, 3)
        per_rib.setValue(beam.studs_per_rib)
        self.beams.setCellWidget(r, 3, per_rib)
        strong = QCheckBox()
        strong.setChecked(beam.strong_position)
        self.beams.setCellWidget(r, 4, strong)
        studs = QSpinBox()
        studs.setRange(0, 999)
        studs.setSpecialValueText(tr("design"))
        studs.setValue(beam.studs or 0)
        self.beams.setCellWidget(r, 5, studs)
        shored = QCheckBox()
        shored.setChecked(beam.shored)
        self.beams.setCellWidget(r, 6, shored)
        for c, value in enumerate(
            (beam.spacing_left, beam.spacing_right, beam.edge_left, beam.edge_right), start=7
        ):
            field = FloatField()
            field.setRange(0.0, 1e15)
            field.setValue(value or 0.0)
            self.beams.setCellWidget(r, c, field)

    def beam_list(self) -> list[CompositeBeam]:
        out: list[CompositeBeam] = []
        for r in range(self.beams.rowCount()):
            w = [self.beams.cellWidget(r, c) for c in range(len(_BEAM_HEADERS))]
            studs = w[5].value()  # type: ignore[attr-defined]
            out.append(
                edited(
                    stored_of(self.beams.item(r, 0), CompositeBeam(element_id=1, deck="-")),
                    element_id=self._beam_id(r),
                    deck=w[1].currentText() or "-",  # type: ignore[attr-defined]
                    orientation=w[2].currentData(),  # type: ignore[attr-defined]
                    studs_per_rib=w[3].value(),  # type: ignore[attr-defined]
                    strong_position=w[4].isChecked(),  # type: ignore[attr-defined]
                    studs=studs or None,
                    shored=w[6].isChecked(),  # type: ignore[attr-defined]
                    spacing_left=_optional(w[7]),  # type: ignore[arg-type]
                    spacing_right=_optional(w[8]),  # type: ignore[arg-type]
                    edge_left=_optional(w[9]),  # type: ignore[arg-type]
                    edge_right=_optional(w[10]),  # type: ignore[arg-type]
                )
            )
        return out

    # ── loads ───────────────────────────────────────────────────────
    def _case_list(self, chosen: list[DesignLoadSet] | None) -> QListWidget:
        widget = QListWidget()
        ids = None if chosen is None else {s.ref_id for s in chosen if s.source == "case"}
        for case in self._project.analyses:
            if not isinstance(case, StaticCase):
                continue
            item = QListWidgetItem(case.name or f"#{case.id}")
            item.setData(Qt.ItemDataRole.UserRole, case.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            checked = ids is not None and case.id in ids
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            widget.addItem(item)
        return widget

    def _build_loads(self, composite: CompositeSettings) -> None:
        page = QWidget()
        form = QFormLayout(page)
        self.default_construction = QCheckBox(tr("The dead load cases (by their names)"))
        self.default_construction.setChecked(composite.construction_cases is None)
        self.construction = self._case_list(composite.construction_cases)
        self.default_construction.toggled.connect(self.construction.setDisabled)
        self.construction.setDisabled(composite.construction_cases is None)
        form.addRow(tr("Loads before the concrete hardens:"), self.default_construction)
        form.addRow("", self.construction)
        self.construction_live = FloatField()
        self.construction_live.setRange(0.0, 1e15)
        self.construction_live.setValue(composite.construction_live or 0.0)
        self.construction_live.setToolTip(
            tr("0 = 25 psf (ASCE/SEI 37, as in the Manual's Example I.1).")
        )
        area = f"{self._labels.force}/{self._labels.length}²"
        form.addRow(f"{tr('Construction live load')} [{area}]:", self.construction_live)
        self.default_live = QCheckBox(tr("The live load cases (by their names)"))
        self.default_live.setChecked(composite.live_cases is None)
        self.live = self._case_list(composite.live_cases)
        self.default_live.toggled.connect(self.live.setDisabled)
        self.live.setDisabled(composite.live_cases is None)
        form.addRow(tr("Live load deflection cases:"), self.default_live)
        form.addRow("", self.live)
        self.live_limit = FloatField()
        self.live_limit.setRange(1.0, 1e6)
        self.live_limit.setValue(composite.live_limit)
        form.addRow(tr("Live load deflection limit L /"), self.live_limit)
        self.deflection_method = QComboBox()
        self.deflection_method.addItem(
            tr("Lower-bound moment of inertia ILB (C-I3-1)"), "lower_bound"
        )
        self.deflection_method.addItem(
            tr("Equivalent moment of inertia Iequiv (C-I3-3)"), "equivalent"
        )
        self.deflection_method.setCurrentIndex(
            0 if composite.deflection_method == "lower_bound" else 1
        )
        form.addRow(tr("Composite moment of inertia:"), self.deflection_method)
        self.tabs.addTab(page, tr("Loads"))

    @staticmethod
    def _checked(widget: QListWidget) -> list[DesignLoadSet]:
        return [
            DesignLoadSet(source="case", ref_id=int(widget.item(k).data(Qt.ItemDataRole.UserRole)))
            for k in range(widget.count())
            if widget.item(k).checkState() == Qt.CheckState.Checked
        ]

    # ── results ─────────────────────────────────────────────────────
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

    def settings(self) -> DesignSettings:
        """The project's design settings with what the dialog holds."""
        composite = edited(
            self._design.composite or CompositeSettings(),
            decks=self.deck_list(),
            beams=self.beam_list(),
            construction_cases=(
                None if self.default_construction.isChecked() else self._checked(self.construction)
            ),
            construction_live=_optional(self.construction_live),
            live_cases=None if self.default_live.isChecked() else self._checked(self.live),
            live_limit=self.live_limit.value(),
            deflection_method=self.deflection_method.currentData(),
        )
        empty = composite == CompositeSettings()
        return self._design.model_copy(update={"composite": None if empty else composite})

    def report(self) -> CompositeReport | None:
        return self._report

    def failing_elements(self) -> set[int]:
        if self._report is None:
            return set()
        wanted = {r.element_id for r in self._report.failing}
        return {e for m in self._members.values() if m.id in wanted for e in m.element_ids}

    def _on_select_failing(self) -> None:
        self.select_failing_requested = True
        self.accept()

    def check(self) -> None:
        """Run the check on what the dialog holds now."""
        self._report = composite_beam_check(self._project, self._results, self.settings())
        report = self._report
        self.summary.setText(tr(report.summary()) if report.rows else "")
        self.select_failing.setEnabled(bool(report.failing))
        self.table.setRowCount(len(report.rows))
        for r, row in enumerate(report.rows):
            result = row.result
            values = (
                row.label,
                row.shape,
                shown_number(result.b) if result else "",
                str(result.studs_per_half) if result else "",
                rounded("{:.0f} %", 100.0 * result.composite) if result else "",
                shown_number(result.phi_mn) if result else "",
                shown_number(row.ratio) if result else "",
                tr(row.status),
            )
            for c, text in enumerate(values):
                item = table_item(text)
                if row.status == "NG":
                    item.setBackground(_FAIL)
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()
        notes = [tr(n) for n in report.notes]
        self.detail.setPlainText("\n".join(notes))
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

        lines = [f"<b>{row.label} {row.shape}</b>"]
        if row.load_set:
            lines.append(f"{tr('Load set')}: {t(row.load_set)}")
        result = row.result
        if result is not None:
            lines.append(
                f"Qn = {format_number(result.qn)}, b = {format_number(result.b)}, "
                f"I = {format_number(result.inertia)}"
                + (f", {tr('camber')} {format_number(result.camber)}" if result.camber else "")
            )
            lines.append("<table cellspacing='4'>")
            for check in result.checks:
                lines.append(
                    f"<tr><td>{t(check.name)}</td><td>{t(check.equation)}</td>"
                    f"<td>{format_number(check.demand)}</td><td>{format_number(check.capacity)}</td>"
                    f"<td><b>{format_number(check.ratio)}</b></td></tr>"
                )
            lines.append("</table><ul>")
            for name, met, text in result.details:
                mark = "OK" if met else "<b>NG</b>"
                lines.append(f"<li>{t(name)}: {t(text)} — {mark}</li>")
            lines.append("</ul>")
        lines += [f"<p>{t(note)}</p>" for note in row.notes]
        self.detail.setHtml("<br>".join(lines))


__all__ = ["CompositeBeamsDialog"]
