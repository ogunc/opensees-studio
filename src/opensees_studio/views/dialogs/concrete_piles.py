"""Design → Concrete Piles (ACI 318 18.13.5.7): cast-in-place drilled piles.

The Piles tab defines each pile from the selected frame members (a chain hanging
from the bottom of its cap, usually on Assign → Pile Soil Springs) and edits its
bars and spiral; the Check tab runs
:func:`opensees_studio.services.concrete_piles.concrete_pile_check` over the
results in memory. Lengths and stresses are in the project's units.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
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
    QSpinBox,
    QTableWidget,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import FRAME_ELEMENT_CLASSES
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.design.wall_model import PileDesign
from opensees_studio.core.labels import label_of
from opensees_studio.core.number_format import format_number, shown_number
from opensees_studio.core.units import labels_for, metres_per_unit, newtons_per_unit
from opensees_studio.services.concrete_piles import PileReport, concrete_pile_check
from opensees_studio.services.design_i18n import translate_design
from opensees_studio.views.dialogs.parametric_wizard import number_field
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import table_item

_FAIL = QColor("#f8d7da")
_HEADERS = (
    "Pile",
    "Length",
    "Pu",
    "Mu",
    "φMn",
    "Depth",
    "Vu",
    "φVn",
    "Flexural length",
    "Required reinforced length",
    "Ratio",
    "Governs",
    "Status",
)


def _optional(field: FloatField) -> float | None:
    value = field.value()
    return value if value > 0.0 else None


class ConcretePilesDialog(FittedDialog):
    """Defines the piles of the design settings and checks them against ACI 318-19."""

    def __init__(
        self,
        project: Any,
        case_results: Mapping[int, Any],
        selected_elements: Collection[int] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Concrete Piles (ACI 318 18.13.5)"))
        self.resize(1000, 640)
        self._project = project
        self._results = case_results
        self._design: DesignSettings = project.design or DesignSettings()
        self._piles: list[PileDesign] = list((self._design.concrete or ConcreteDesign()).piles)
        frames = {e.id for e in project.elements if isinstance(e, FRAME_ELEMENT_CLASSES)}
        self._selected = sorted(e for e in selected_elements if e in frames)
        units = project.meta.units
        self._labels = labels_for(units)
        self._metre = 1.0 / metres_per_unit(units)
        self._mpa = 1e6 / newtons_per_unit(units) * metres_per_unit(units) ** 2
        self._report: PileReport | None = None
        self._current = -1
        self._loading = False
        self.select_failing_requested = False

        root = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Uncased cast-in-place drilled piles: flexure with axial force and shear along "
                "the pile, the minimum longitudinal steel and reinforced length (to where "
                "0.4 Mcr exceeds Mu) and the confinement of Table 18.13.5.7.1."
            )
        )
        intro.setWordWrap(True)
        root.addWidget(intro)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self._build_piles()
        self._build_results()
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.select_failing = QPushButton(tr("Select Failing Piles"))
        self.select_failing.setEnabled(False)
        self.select_failing.clicked.connect(self._on_select_failing)
        buttons.addButton(self.select_failing, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        for pile in self._piles:
            self.pile_list.addItem(pile.name)
        if self._piles:
            self.pile_list.setCurrentRow(0)
        self._enable()
        self.check()

    # ── piles ───────────────────────────────────────────────────────
    def _build_piles(self) -> None:
        page = QWidget()
        layout = QHBoxLayout(page)
        left = QVBoxLayout()
        self.pile_list = QListWidget()
        self.pile_list.currentRowChanged.connect(self._on_current)
        left.addWidget(self.pile_list, 1)
        self.add_button = QPushButton(tr("Add Pile From Selection"))
        self.add_button.setEnabled(bool(self._selected))
        self.add_button.setToolTip(
            tr("Select the frame members of one pile in the model before opening this dialog.")
        )
        self.add_button.clicked.connect(self._on_add)
        self.remove_button = QPushButton(tr("Remove Pile"))
        self.remove_button.clicked.connect(self._on_remove)
        left.addWidget(self.add_button)
        left.addWidget(self.remove_button)
        layout.addLayout(left, 1)

        self.editor = QWidget()
        form = QFormLayout(self.editor)
        length, stress, big = self._labels.length, self._labels.stress, 1e9

        def length_field() -> FloatField:
            return number_field(0.0, minimum=0.0, maximum=big, step=1.0, suffix=length)

        self.name = QLineEdit()
        self.members = QLabel()
        self.members.setWordWrap(True)
        self.diameter = length_field()
        self.cover = length_field()
        self.cover.setToolTip(tr("Clear cover to the spiral or hoops."))
        self.bar = QLineEdit()
        self.bars = QSpinBox()
        self.bars.setRange(4, 60)
        self.transverse = QComboBox()
        self.transverse.addItem(tr("Spiral"), "spiral")
        self.transverse.addItem(tr("Hoops"), "hoops")
        self.spiral = QLineEdit()
        self.pitch = length_field()
        self.pitch_below = length_field()
        self.pitch_below.setToolTip(tr("Below the confinement zone; 0: the same pitch."))
        self.reinforced = length_field()
        self.reinforced.setToolTip(tr("Length of the bars from the top; 0: the whole pile."))
        self.fc = number_field(0.0, minimum=0.0, maximum=big, step=1.0, suffix=stress)
        self.fy = number_field(0.0, minimum=0.0, maximum=big, step=1.0, suffix=stress)
        self.fyt = number_field(0.0, minimum=0.0, maximum=big, step=1.0, suffix=stress)
        self.fyt.setToolTip(tr("0: the fy of the longitudinal bars."))
        self.sdc = QComboBox()
        self.sdc.addItem(tr("SDC C"), "C")
        self.sdc.addItem(tr("SDC D, E or F"), "D")
        self.soft_site = QCheckBox(tr("Site Class E or F"))
        rows: list[tuple[str, QWidget]] = [
            ("Name", self.name),
            ("Members", self.members),
            ("Diameter", self.diameter),
            ("Clear cover", self.cover),
            ("Longitudinal bar", self.bar),
            ("Number of bars", self.bars),
            ("Transverse steel", self.transverse),
            ("Spiral or hoop bar", self.spiral),
            ("Pitch in the confinement zone", self.pitch),
            ("Pitch below it", self.pitch_below),
            ("Reinforced length", self.reinforced),
            ("f'c", self.fc),
            ("fy", self.fy),
            ("fyt", self.fyt),
            ("Seismic design category", self.sdc),
            ("", self.soft_site),
        ]
        for text, widget in rows:
            form.addRow(tr(text) if text else "", widget)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #a00;")
        form.addRow(self.error)
        layout.addWidget(self.editor, 2)
        self.tabs.addTab(page, tr("Piles"))

    def _enable(self) -> None:
        has = bool(self._piles)
        self.editor.setEnabled(has)
        self.remove_button.setEnabled(has)

    def _on_add(self) -> None:
        self._store()
        names = {p.name for p in self._piles}
        n = len(self._piles) + 1
        while f"P{n}" in names:
            n += 1
        m, mpa = self._metre, self._mpa
        pile = PileDesign(
            name=f"P{n}",
            element_ids=list(self._selected),
            diameter=0.6 * m,
            cover=0.075 * m,
            bar="φ20",
            bars=8,
            spiral="φ10",
            pitch=0.1 * m,
            fc=28.0 * mpa,
            fy=420.0 * mpa,
        )
        self._piles.append(pile)
        self.pile_list.addItem(pile.name)
        self.pile_list.setCurrentRow(len(self._piles) - 1)
        self._enable()

    def _on_remove(self) -> None:
        row = self.pile_list.currentRow()
        if not 0 <= row < len(self._piles):
            return
        self._current = -1
        del self._piles[row]
        self.pile_list.takeItem(row)
        self._enable()

    def _on_current(self, row: int) -> None:
        self._store()
        self._current = row
        if 0 <= row < len(self._piles):
            self._load(self._piles[row])

    def _load(self, pile: PileDesign) -> None:
        self._loading = True
        self.name.setText(pile.name)
        self.members.setText(
            ", ".join(label_of(self._project, "element", e) for e in pile.element_ids)
        )
        self.diameter.setValue(pile.diameter)
        self.cover.setValue(pile.cover)
        self.bar.setText(pile.bar)
        self.bars.setValue(pile.bars)
        self.transverse.setCurrentIndex(self.transverse.findData(pile.transverse))
        self.spiral.setText(pile.spiral)
        self.pitch.setValue(pile.pitch)
        self.pitch_below.setValue(pile.pitch_below or 0.0)
        self.reinforced.setValue(pile.reinforced_length or 0.0)
        self.fc.setValue(pile.fc)
        self.fy.setValue(pile.fy)
        self.fyt.setValue(pile.fyt or 0.0)
        self.sdc.setCurrentIndex(self.sdc.findData(pile.sdc))
        self.soft_site.setChecked(pile.soft_site)
        self.error.setText("")
        self._loading = False

    def _edited(self, pile: PileDesign) -> PileDesign:
        data = pile.model_dump()
        data.update(
            name=self.name.text().strip() or pile.name,
            diameter=self.diameter.value(),
            cover=self.cover.value(),
            bar=self.bar.text().strip(),
            bars=self.bars.value(),
            transverse=self.transverse.currentData(),
            spiral=self.spiral.text().strip(),
            pitch=self.pitch.value(),
            pitch_below=_optional(self.pitch_below),
            reinforced_length=_optional(self.reinforced),
            fc=self.fc.value(),
            fy=self.fy.value(),
            fyt=_optional(self.fyt),
            sdc=self.sdc.currentData(),
            soft_site=self.soft_site.isChecked(),
        )
        return PileDesign.model_validate(data)

    def _store(self) -> bool:
        row = self._current
        if self._loading or not 0 <= row < len(self._piles):
            return True
        try:
            pile = self._edited(self._piles[row])
        except ValueError as exc:
            self.error.setText(tr("Not kept: {error}").format(error=str(exc).splitlines()[-1]))
            return False
        self.error.setText("")
        self._piles[row] = pile
        item = self.pile_list.item(row)
        if item is not None:
            item.setText(pile.name)
        return True

    def piles(self) -> list[PileDesign]:
        self._store()
        return list(self._piles)

    # ── check ───────────────────────────────────────────────────────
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
        self.table = QTableWidget(0, len(_HEADERS))
        self.table.setHorizontalHeaderLabels([tr(h) for h in _HEADERS])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.currentCellChanged.connect(lambda r, *_: self._show_detail(r))
        layout.addWidget(self.table, 1)
        self.detail = QTextBrowser()
        layout.addWidget(self.detail, 1)
        self.tabs.addTab(page, tr("Check"))

    def settings(self) -> DesignSettings:
        """The project's design settings with the piles of the dialog."""
        concrete = self._design.concrete or ConcreteDesign()
        concrete = concrete.model_copy(update={"piles": self.piles()})
        empty = concrete == ConcreteDesign()
        return self._design.model_copy(update={"concrete": None if empty else concrete})

    def report(self) -> PileReport | None:
        return self._report

    def failing_elements(self) -> set[int]:
        if self._report is None:
            return set()
        failing = {p.name for p in self._report.piles if p.status == "NG"}
        return {e for p in self._piles if p.name in failing for e in p.element_ids}

    def _on_select_failing(self) -> None:
        self.select_failing_requested = True
        self.accept()

    def check(self) -> None:
        """Run the check on the piles the dialog holds now."""
        self._report = concrete_pile_check(self._project, self._results, self.settings())
        report = self._report
        failing = sum(1 for p in report.piles if p.status == "NG")
        largest = max((p.ratio for p in report.piles), default=0.0)
        self.summary.setText(
            tr("{n} piles checked, {failing} fail, largest ratio {ratio}.").format(
                n=len(report.piles), failing=failing, ratio=format_number(largest)
            )
            if report.piles
            else tr("No pile defined: add one on the Piles tab.")
        )
        self.select_failing.setEnabled(failing > 0)
        language = current_language()
        self.table.setRowCount(len(report.piles))
        for r, pile in enumerate(report.piles):
            values = (
                pile.name,
                shown_number(pile.length),
                shown_number(pile.pu),
                shown_number(pile.mu),
                shown_number(pile.phi_mn),
                shown_number(pile.depth),
                shown_number(pile.vu),
                shown_number(pile.phi_vn),
                shown_number(pile.flexural_length),
                shown_number(pile.required_length),
                shown_number(pile.ratio),
                translate_design(pile.governing, language),
                tr(pile.status),
            )
            for c, text in enumerate(values):
                item = table_item(text)
                if pile.status == "NG":
                    item.setBackground(_FAIL)
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()
        self.detail.setPlainText("\n".join(tr(n) for n in report.notes))
        if report.piles:
            self.table.setCurrentCell(0, 0)
            self._show_detail(0)

    def _show_detail(self, r: int) -> None:
        if self._report is None or not 0 <= r < len(self._report.piles):
            return
        pile = self._report.piles[r]
        language = current_language()

        def t(text: str) -> str:
            return translate_design(text, language)

        lines = [f"<b>{pile.name}</b>"]
        if pile.load_set:
            lines.append(f"{tr('Load set')}: {t(pile.load_set)}")
        lines.append(f"φPn,max = {format_number(pile.pn_max)}")
        lines.append("<table cellspacing='4'>")
        for check in pile.checks:
            ratio = format_number(check.ratio)
            mark = f"<b>{ratio}</b>" if check.ratio > self._design.ratio_limit else ratio
            lines.append(
                f"<tr><td>{t(check.name)}</td><td>{check.clause}</td>"
                f"<td>{t(check.detail)}</td><td>{mark}</td></tr>"
            )
        lines.append("</table>")
        lines += [f"<p>{t(note)}</p>" for note in pile.notes]
        self.detail.setHtml("<br>".join(lines))


__all__ = ["ConcretePilesDialog"]
