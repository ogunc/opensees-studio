"""Design → Floor Vibration (AISC Design Guide 11, Chapter 4): bays and the walking check.

The numbers are in :mod:`core.design.floor_vibration`; :mod:`services.floor_vibration`
turns each saved bay into the Design Guide's input. The dialog edits
``CompositeSettings.floor_bays``: a list of bays on the left, the selected one
in the form, and the check of every bay below. A bay carries a slab of Design →
Composite Beams (Define → Steel Deck Slab adds one). OK hands the settings back;
the controller stores them in one undo step.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.design.composite_model import CompositeSettings
from opensees_studio.core.design.floor_vibration import LIVE_LOAD_PSF
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.vibration_model import FloorBay
from opensees_studio.core.number_format import format_number, shown_number
from opensees_studio.core.units import UnitSystem, labels_for, length_scale, stress_scale
from opensees_studio.services.design_i18n import translate_design
from opensees_studio.services.floor_vibration import (
    SUPERIMPOSED_PSF,
    FloorVibrationReport,
    floor_vibration_check,
)
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import table_item

_FAIL = QColor("#f8d7da")
_OCCUPANCIES = (
    ("paper_office", "Paper office (11 psf, 0.5 %g)"),
    ("electronic_office", "Electronic office (7 psf, 0.5 %g)"),
    ("residence", "Residence (6 psf, 0.5 %g)"),
    ("assembly", "Assembly area, church, school (0 psf, 0.5 %g)"),
    ("mall", "Shopping mall (0 psf, 1.5 %g)"),
)
_RESULT_HEADERS = ("Bay", "fj [Hz]", "fg [Hz]", "fn [Hz]", "W", "ap/g [%]", "ao/g [%]", "Status")


class FloorVibrationDialog(FittedDialog):
    """Floor bays and the AISC DG11 Chapter 4 walking check."""

    def __init__(self, project: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Floor Vibration (AISC Design Guide 11)"))
        self.resize(1100, 720)
        self._project = project
        self._design: DesignSettings = project.design or DesignSettings()
        composite = self._design.composite or CompositeSettings()
        self._decks = [d.name for d in composite.decks]
        self._bays: list[FloorBay] = list(composite.floor_bays)
        self._current = -1
        self._loads_shown = (0.0, 0.0)
        """The loads the form opened a bay with."""
        self._report: FloorVibrationReport | None = None
        units = project.meta.units
        source = UnitSystem.US_IN_KIP
        self._ft = 12.0 * length_scale(source, units)
        self._psf = stress_scale(source, units) / 144000.0
        labels = labels_for(units)
        length, force = labels.length, labels.force
        area_load = f"{force}/{length}²"

        root = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Walking excitation of a bay of beams (or open-web joists) and girders under "
                "a concrete slab: beam, girder and combined panel modes, the effective panel "
                "weight and the peak acceleration ap/g = Po e^(-0.35 fn) / (β W) against the "
                "occupancy's limit. Use the expected day-to-day loads, not the design loads."
            )
        )
        intro.setWordWrap(True)
        root.addWidget(intro)
        split = QSplitter()
        root.addWidget(split, 1)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        self.bay_list = QListWidget()
        self.bay_list.currentRowChanged.connect(self._on_row)
        left_layout.addWidget(self.bay_list, 1)
        add = QPushButton(tr("Add Bay"))
        add.clicked.connect(self._on_add)
        remove = QPushButton(tr("Remove Bay"))
        remove.clicked.connect(self._on_remove)
        left_layout.addWidget(add)
        left_layout.addWidget(remove)
        split.addWidget(left)

        self.form_page = QWidget()
        form = QFormLayout(self.form_page)
        self.name = QLineEdit()
        form.addRow(tr("Name") + ":", self.name)
        self.deck = QComboBox()
        self.deck.addItems(self._decks)
        form.addRow(tr("Slab") + ":", self.deck)
        if not self._decks:
            form.addRow(
                QLabel(
                    tr(
                        "Add a slab first in Design → Composite Beams or "
                        "Define → Steel Deck Slab Wizard."
                    )
                )
            )
        self.ribs_along_beams = QCheckBox(tr("Deck ribs run along the beams"))
        form.addRow(self.ribs_along_beams)
        self.beam_kind = QComboBox()
        self.beam_kind.addItem(tr("Rolled beam (AISC shape)"), "rolled")
        self.beam_kind.addItem(tr("Open-web joist"), "joist")
        self.beam_kind.currentIndexChanged.connect(self._sync_enabled)
        form.addRow(tr("Beams") + ":", self.beam_kind)
        self.beam_shape = QLineEdit()
        form.addRow(tr("Beam shape") + ":", self.beam_shape)
        self.beam_span = self._field(form, f"{tr('Beam span Lj')} [{length}]")
        self.beam_spacing = self._field(form, f"{tr('Beam spacing S')} [{length}]")
        self.joist_area = self._field(form, f"{tr('Joist chord area')} [{length}²]")
        self.joist_i = self._field(form, f"{tr('Joist Ichords')} [{length}⁴]")
        self.joist_depth = self._field(form, f"{tr('Joist depth D')} [{length}]")
        self.joist_yc = self._field(form, f"{tr('Chord centroid to top yc')} [{length}]")
        self.joist_weight = self._field(form, f"{tr('Joist self weight')} [{force}/{length}]")
        self.joist_round_rod = QCheckBox(tr("Round rod web (Eq. 3-9b)"))
        form.addRow(self.joist_round_rod)
        self.girder_shape = QLineEdit()
        self.girder_shape.setPlaceholderText(tr("blank: beams on walls"))
        self.girder_shape.textChanged.connect(self._sync_enabled)
        form.addRow(tr("Girder shape") + ":", self.girder_shape)
        self.girder_span = self._field(form, f"{tr('Girder span Lg')} [{length}]")
        self.girder_on_seats = QCheckBox(tr("Joists on seats on the girder (Cg 1.6, Eq. 3-11)"))
        form.addRow(self.girder_on_seats)
        self.seat_height = self._field(form, f"{tr('Seat height')} [{length}]")
        self.occupancy = QComboBox()
        for key, text in _OCCUPANCIES:
            self.occupancy.addItem(tr(text), key)
        self.occupancy.activated.connect(self._on_occupancy)
        form.addRow(tr("Occupancy") + ":", self.occupancy)
        self.live = self._field(form, f"{tr('Live load for vibration')} [{area_load}]")
        self.superimposed = self._field(form, f"{tr('Ceiling and mechanical')} [{area_load}]")
        self.damping = FloatField()
        self.damping.setRange(0.001, 0.2)
        self.damping.setToolTip(
            tr(
                "Table 4-2, summed: structure 0.01, ceiling and ductwork 0.01, paper office "
                "0.01, electronic office 0.005, full-height partitions 0.02 to 0.05."
            )
        )
        form.addRow(tr("Damping ratio β") + ":", self.damping)
        self.floor_width = self._field(form, f"{tr('Floor width')} [{length}]")
        self.floor_length = self._field(form, f"{tr('Floor length')} [{length}]")
        self.beam_edge = QCheckBox(tr("Beams along a free edge (Cj = 1.0)"))
        form.addRow(self.beam_edge)
        self.girder_edge = QCheckBox(tr("Edge girder (Bg = 2/3 Lj)"))
        form.addRow(self.girder_edge)
        self.beam_factor = QComboBox()
        self.beam_factor.addItem(tr("None"), 1.0)
        self.beam_factor.addItem(tr("× 1.3 joist bottom chord extensions"), 1.3)
        self.beam_factor.addItem(tr("× 1.5 continuous or shear-connected beams"), 1.5)
        form.addRow(tr("Beam panel continuity") + ":", self.beam_factor)
        self.girder_factor = QComboBox()
        self.girder_factor.addItem(tr("None"), 1.0)
        self.girder_factor.addItem(tr("× 1.5 girder continuous over the column"), 1.5)
        form.addRow(tr("Girder panel continuity") + ":", self.girder_factor)
        self.girder_midspan = QCheckBox(tr("Girder carries one beam at mid-span (Δg × 4/π)"))
        form.addRow(self.girder_midspan)
        split.addWidget(self.form_page)

        results = QWidget()
        rlayout = QVBoxLayout(results)
        top = QHBoxLayout()
        run = QPushButton(tr("Check"))
        run.clicked.connect(self.check)
        top.addWidget(run)
        self.summary = QLabel()
        top.addWidget(self.summary, 1)
        rlayout.addLayout(top)
        self.table = QTableWidget(0, len(_RESULT_HEADERS))
        self.table.setHorizontalHeaderLabels([tr(h) for h in _RESULT_HEADERS])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.currentCellChanged.connect(lambda r, *_: self._show_detail(r))
        rlayout.addWidget(self.table, 1)
        self.detail = QTextBrowser()
        rlayout.addWidget(self.detail, 1)
        split.addWidget(results)
        split.setSizes([180, 420, 500])

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        for bay in self._bays:
            self.bay_list.addItem(bay.name)
        if self._bays:
            self.bay_list.setCurrentRow(0)
        self._sync_enabled()
        self.check()

    @staticmethod
    def _field(form: QFormLayout, label: str) -> FloatField:
        field = FloatField()
        field.setRange(0.0, 1e15)
        form.addRow(label + ":", field)
        return field

    # ── bays ────────────────────────────────────────────────────────
    def _new_bay(self) -> FloorBay:
        ft, psf = self._ft, self._psf
        names = {b.name for b in self._bays}
        k = len(self._bays) + 1
        while f"Bay {k}" in names:
            k += 1
        return FloorBay(
            name=f"Bay {k}",
            deck=self._decks[0] if self._decks else "-",
            beam_shape="W18X35",
            beam_span=35.0 * ft,
            beam_spacing=10.0 * ft,
            girder_shape="W21X50",
            girder_span=30.0 * ft,
            live=LIVE_LOAD_PSF["paper_office"] * psf,
            superimposed=SUPERIMPOSED_PSF * psf,
            floor_width=90.0 * ft,
            floor_length=105.0 * ft,
        )

    def _on_add(self) -> None:
        self._store()
        self._bays.append(self._new_bay())
        self.bay_list.addItem(self._bays[-1].name)
        self.bay_list.setCurrentRow(len(self._bays) - 1)

    def _on_remove(self) -> None:
        r = self.bay_list.currentRow()
        if not 0 <= r < len(self._bays):
            return
        self._current = -1
        del self._bays[r]
        self.bay_list.takeItem(r)
        self._sync_enabled()

    def _on_row(self, r: int) -> None:
        self._store()
        self._current = r
        if 0 <= r < len(self._bays):
            self._load(self._bays[r])
        self._sync_enabled()

    def _on_occupancy(self) -> None:
        self.live.setValue(LIVE_LOAD_PSF[self.occupancy.currentData()] * self._psf)

    def _sync_enabled(self) -> None:
        has = 0 <= self._current < len(self._bays)
        self.form_page.setEnabled(has)
        joist = self.beam_kind.currentData() == "joist"
        for widget in (
            self.joist_area,
            self.joist_i,
            self.joist_depth,
            self.joist_yc,
            self.joist_weight,
            self.joist_round_rod,
        ):
            widget.setEnabled(joist)
        self.beam_shape.setEnabled(not joist)
        girder = bool(self.girder_shape.text().strip())
        girder_widgets: tuple[QWidget, ...] = (
            self.girder_span,
            self.girder_on_seats,
            self.seat_height,
            self.girder_edge,
            self.girder_factor,
            self.girder_midspan,
        )
        for girder_widget in girder_widgets:
            girder_widget.setEnabled(girder)

    @staticmethod
    def _select(combo: QComboBox, data: object) -> None:
        index = combo.findData(data)
        combo.setCurrentIndex(max(index, 0))

    def _select_factor(self, combo: QComboBox, factor: float) -> None:
        """Pick ``factor``; one that is not in the list (written by a script) joins it."""
        if combo.findData(factor) < 0:
            combo.addItem(f"× {format_number(factor)}", factor)
        self._select(combo, factor)

    def _load(self, bay: FloorBay) -> None:
        self.name.setText(bay.name)
        self.deck.setCurrentIndex(max(self.deck.findText(bay.deck), 0))
        self.ribs_along_beams.setChecked(bay.ribs_along_beams)
        self._select(self.beam_kind, bay.beam_kind)
        self.beam_shape.setText(bay.beam_shape)
        self.beam_span.setValue(bay.beam_span)
        self.beam_spacing.setValue(bay.beam_spacing)
        self.joist_area.setValue(bay.joist_area)
        self.joist_i.setValue(bay.joist_i_chords)
        self.joist_depth.setValue(bay.joist_depth)
        self.joist_yc.setValue(bay.joist_yc)
        self.joist_weight.setValue(bay.joist_weight)
        self.joist_round_rod.setChecked(bay.joist_round_rod)
        self.girder_shape.setText(bay.girder_shape)
        self.girder_span.setValue(bay.girder_span)
        self.girder_on_seats.setChecked(bay.girder_on_seats)
        self.seat_height.setValue(bay.seat_height)
        self._select(self.occupancy, bay.occupancy)
        live = bay.live if bay.live is not None else LIVE_LOAD_PSF[bay.occupancy] * self._psf
        self.live.setValue(live)
        sdl = bay.superimposed if bay.superimposed is not None else SUPERIMPOSED_PSF * self._psf
        self.superimposed.setValue(sdl)
        self._loads_shown = (live, sdl)
        self.damping.setValue(bay.damping)
        self.floor_width.setValue(bay.floor_width)
        self.floor_length.setValue(bay.floor_length)
        self.beam_edge.setChecked(bay.beam_edge)
        self.girder_edge.setChecked(bay.girder_edge)
        self._select_factor(self.beam_factor, bay.beam_factor)
        self._select_factor(self.girder_factor, bay.girder_factor)
        self.girder_midspan.setChecked(bay.girder_midspan_load)

    def _read(self, old: FloorBay) -> FloorBay:
        """The form as a bay; a field the model refuses keeps its old value."""
        live, superimposed = self._loads_shown

        def load(field: FloatField, stored: float | None, shown: float) -> float | None:
            """A load left on the occupancy's own value stays not given."""
            return stored if stored is None and field.value() == shown else field.value()

        values: dict[str, Any] = {
            "name": self.name.text().strip() or old.name,
            "deck": self.deck.currentText() or old.deck,
            "ribs_along_beams": self.ribs_along_beams.isChecked(),
            "beam_kind": self.beam_kind.currentData(),
            "beam_shape": self.beam_shape.text().strip(),
            "beam_span": self.beam_span.value(),
            "beam_spacing": self.beam_spacing.value(),
            "joist_area": self.joist_area.value(),
            "joist_i_chords": self.joist_i.value(),
            "joist_depth": self.joist_depth.value(),
            "joist_yc": self.joist_yc.value(),
            "joist_weight": self.joist_weight.value(),
            "joist_round_rod": self.joist_round_rod.isChecked(),
            "girder_shape": self.girder_shape.text().strip(),
            "girder_span": self.girder_span.value(),
            "girder_on_seats": self.girder_on_seats.isChecked(),
            "seat_height": self.seat_height.value(),
            "occupancy": self.occupancy.currentData(),
            "live": load(self.live, old.live, live),
            "superimposed": load(self.superimposed, old.superimposed, superimposed),
            "damping": self.damping.value(),
            "floor_width": self.floor_width.value(),
            "floor_length": self.floor_length.value(),
            "beam_edge": self.beam_edge.isChecked(),
            "girder_edge": self.girder_edge.isChecked(),
            "beam_factor": self.beam_factor.currentData(),
            "girder_factor": self.girder_factor.currentData(),
            "girder_midspan_load": self.girder_midspan.isChecked(),
        }
        bay = old
        for key, value in values.items():
            try:
                bay = FloorBay.model_validate({**bay.model_dump(), key: value})
            except ValueError:
                continue
        return bay

    def _store(self) -> None:
        r = self._current
        if 0 <= r < len(self._bays):
            self._bays[r] = self._read(self._bays[r])
            item = self.bay_list.item(r)
            if item is not None:
                item.setText(self._bays[r].name)

    def bay_list_values(self) -> list[FloorBay]:
        self._store()
        return list(self._bays)

    # ── settings and check ─────────────────────────────────────────
    def settings(self) -> DesignSettings:
        """The project's design settings with the bays the dialog holds."""
        composite = (self._design.composite or CompositeSettings()).model_copy(
            update={"floor_bays": self.bay_list_values()}
        )
        empty = composite == CompositeSettings()
        return self._design.model_copy(update={"composite": None if empty else composite})

    def report(self) -> FloorVibrationReport | None:
        return self._report

    def check(self) -> None:
        """Run the check on the bays the dialog holds now."""
        self._report = floor_vibration_check(self._project, self.settings())
        report = self._report
        language = current_language()
        self.summary.setText(translate_design(report.summary(), language) if report.rows else "")
        self.table.setRowCount(len(report.rows))
        for r, row in enumerate(report.rows):
            result = row.result
            girder = result.girder if result is not None else None
            values = (
                row.bay.name,
                shown_number(result.beam.frequency) if result else "",
                shown_number(girder.frequency) if girder else "",
                shown_number(result.fn) if result else "",
                shown_number(result.weight) if result else "",
                shown_number(100.0 * result.acceleration) if result else "",
                shown_number(100.0 * result.limit) if result else "",
                tr(row.status),
            )
            for c, text in enumerate(values):
                item = table_item(text)
                if row.status == "NG":
                    item.setBackground(_FAIL)
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()
        self.detail.clear()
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

        lines = [f"<b>{row.bay.name}</b>"]
        result = row.result
        if result is not None:
            steps = [*result.beam.steps]
            if result.girder is not None:
                steps += result.girder.steps
            steps += result.steps
            lines.append("<table cellspacing='4'>")
            for step in steps:
                lines.append(
                    f"<tr><td>{step.label}</td><td>{t(step.formula)}</td>"
                    f"<td>{t(step.substitution)}</td><td><b>{'' if step.value is None else format_number(step.value)}</b></td></tr>"
                )
            lines.append("</table>")
            lines += [f"<p>{t(note)}</p>" for note in result.notes]
        lines += [f"<p>{t(note)}</p>" for note in row.notes]
        self.detail.setHtml("".join(lines))


__all__ = ["FloorVibrationDialog"]
