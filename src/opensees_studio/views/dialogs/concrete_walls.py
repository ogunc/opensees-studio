"""Design → Concrete Walls (ACI 318-19 18.10): special structural walls.

A wall is a stack of frame members modelled as a wide column (one or more per
storey, their section the wall's gross section); the Walls tab defines each one
from the selected members and edits what it is made of, the Check tab runs
:func:`opensees_studio.services.concrete_walls.concrete_wall_check` over the
results in memory. Lengths and stresses are in the project's units.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import FRAME_ELEMENT_CLASSES
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.design.wall_model import BarLine, WallPier, WallSection
from opensees_studio.core.labels import label_of
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import labels_for, metres_per_unit, newtons_per_unit
from opensees_studio.services.concrete_walls import WallReport, concrete_wall_check
from opensees_studio.services.design_i18n import translate_design
from opensees_studio.views.dialogs.coupling_beams_tab import CouplingBeamsTab
from opensees_studio.views.dialogs.parametric_wizard import number_field
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.screen_fit import FittedDialog

_FAIL = QColor("#f8d7da")

_WALL_HEADERS = ("Wall", "Members", "hw/lw", "Ωv", "ωv", "Boundary elements", "Ratio", "Status")
_COUPLING_HEADERS = (
    "Coupling beam",
    "ln/h",
    "Vu",
    "Diagonals required",
    "α",
    "φVn",
    "Ratio",
    "Governs",
    "Status",
)
_MEMBER_HEADERS = (
    "Member",
    "Bottom",
    "Top",
    "Pu",
    "Mu",
    "φMn",
    "Flexure",
    "Vu",
    "Ve",
    "φVn",
    "Shear",
    "ρl",
    "ρt",
    "Load set",
)


def parse_lines(text: str) -> list[BarLine]:
    """``"3x3; 12x2"`` (distance × bars, ``;`` between lines) as bar lines.

    Raises ``ValueError`` on anything else.
    """
    lines: list[BarLine] = []
    for part in text.split(";"):
        part = part.strip()
        if not part:
            continue
        match = re.fullmatch(r"([0-9.eE+-]+)\s*[x×*]\s*(\d+)", part)
        if match is None:
            raise ValueError(f"'{part}' is not distance x bars.")
        lines.append(BarLine(distance=float(match.group(1)), bars=int(match.group(2))))
    return lines


def format_lines(lines: list[BarLine]) -> str:
    return "; ".join(f"{line.distance:.12g}x{line.bars}" for line in lines)


def _optional(field: FloatField) -> float | None:
    value = field.value()
    return value if value > 0.0 else None


class ConcreteWallsDialog(FittedDialog):
    """Defines the walls of the design settings and checks them against ACI 318-19 18.10."""

    def __init__(
        self,
        project: Any,
        case_results: Mapping[int, Any],
        selected_elements: Collection[int] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Concrete Walls (ACI 318-19 18.10)"))
        self.resize(1100, 680)
        self._project = project
        self._results = case_results
        self._design: DesignSettings = project.design or DesignSettings()
        concrete = self._design.concrete or ConcreteDesign()
        self._piers: list[WallPier] = list(concrete.walls)
        self._frames = {e.id for e in project.elements if isinstance(e, FRAME_ELEMENT_CLASSES)}
        self._selected = sorted(e for e in selected_elements if e in self._frames)
        self._labels = labels_for(project.meta.units)
        self._metre = 1.0 / metres_per_unit(project.meta.units)
        self._mpa = (
            1e6 / newtons_per_unit(project.meta.units) * metres_per_unit(project.meta.units) ** 2
        )
        self._report: WallReport | None = None
        self._current = -1
        self._loading = False
        self.select_failing_requested = False

        root = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Special structural walls modelled as wide columns: flexure with axial "
                "force, shear amplified by Ωv ωv (18.10.3), distributed reinforcement, "
                "special boundary elements by displacement (18.10.6.2), ties of the ends "
                "and sliding at the base."
            )
        )
        intro.setWordWrap(True)
        root.addWidget(intro)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self._build_walls()
        m = self._metre
        self.coupling = CouplingBeamsTab(
            project,
            concrete.coupling_beams,
            self._selected,
            {
                "height": 1.8 * m,
                "width": 0.25 * m,
                "fc": 28.0 * self._mpa,
                "fy": 420.0 * self._mpa,
                "cover": 0.04 * m,
            },
            self._labels.length,
            self._labels.stress,
        )
        self.tabs.addTab(self.coupling, tr("Coupling Beams"))
        self._build_results()
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.select_failing = QPushButton(tr("Select Failing Members"))
        self.select_failing.setEnabled(False)
        self.select_failing.clicked.connect(self._on_select_failing)
        buttons.addButton(self.select_failing, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        for pier in self._piers:
            self.wall_list.addItem(pier.name)
        if self._piers:
            self.wall_list.setCurrentRow(0)
        self._enable_editor()
        self.check()

    # ── walls ───────────────────────────────────────────────────────
    def _build_walls(self) -> None:
        page = QWidget()
        layout = QHBoxLayout(page)
        left = QVBoxLayout()
        self.wall_list = QListWidget()
        self.wall_list.currentRowChanged.connect(self._on_current)
        left.addWidget(self.wall_list, 1)
        self.add_button = QPushButton(tr("Add Wall From Selection"))
        self.add_button.setEnabled(bool(self._selected))
        self.add_button.setToolTip(
            tr("Select the frame members of one wall in the model before opening this dialog.")
        )
        self.add_button.clicked.connect(self._on_add)
        self.remove_button = QPushButton(tr("Remove Wall"))
        self.remove_button.clicked.connect(self._on_remove)
        left.addWidget(self.add_button)
        left.addWidget(self.remove_button)
        layout.addLayout(left, 1)

        self.editor = QWidget()
        form = QFormLayout(self.editor)
        length, stress = self._labels.length, self._labels.stress
        big = 1e9
        self.name = QLineEdit()
        self.members = QLabel()
        self.members.setWordWrap(True)
        self.in_plane = QComboBox()
        self.in_plane.addItem(tr("M3 (wall along local y)"), "M3")
        self.in_plane.addItem(tr("M2 (wall along local z)"), "M2")
        self.fc = number_field(0.0, minimum=0.0, maximum=big, step=1.0, suffix=stress)
        self.fy = number_field(0.0, minimum=0.0, maximum=big, step=1.0, suffix=stress)
        self.fyt = number_field(0.0, minimum=0.0, maximum=big, step=1.0, suffix=stress)
        self.fyt.setToolTip(tr("0: the fy of the vertical bars."))
        self.delta_u = number_field(0.0, minimum=0.0, maximum=big, step=1.0, suffix=length)
        self.delta_u.setToolTip(
            tr(
                "Design displacement of the top (Cd δe / Ie); 0: the largest in-plane "
                "displacement of the seismic cases times the drift amplification of the "
                "design settings."
            )
        )
        self.storeys = QSpinBox()
        self.storeys.setRange(0, 500)
        self.storeys.setToolTip(tr("ns of 18.10.3.1.3; 0: the members of the wall."))
        self.lw = number_field(0.0, minimum=0.0, maximum=big, step=1.0, suffix=length)
        self.tw = number_field(0.0, minimum=0.0, maximum=big, step=1.0, suffix=length)
        self.cover = number_field(0.0, minimum=0.0, maximum=big, step=1.0, suffix=length)
        self.cover.setToolTip(tr("From the concrete face to the centre of the vertical bars."))
        self.boundary_bar = QLineEdit()
        self.boundary_lines = QLineEdit()
        self.boundary_lines.setToolTip(
            tr(
                "Lines of end bars at each end, as distance from the end x bars across the "
                "thickness, separated by ';' (for example 75x3; 300x2)."
            )
        )
        self.web_bar = QLineEdit()
        self.web_spacing = number_field(0.0, minimum=0.0, maximum=big, step=1.0, suffix=length)
        self.curtains = QComboBox()
        self.curtains.addItem("1", 1)
        self.curtains.addItem("2", 2)
        self.horizontal_bar = QLineEdit()
        self.horizontal_spacing = number_field(
            0.0, minimum=0.0, maximum=big, step=1.0, suffix=length
        )
        self.tie = QLineEdit()
        self.tie.setToolTip(tr("Empty: no ties at the ends."))
        self.tie_spacing = number_field(0.0, minimum=0.0, maximum=big, step=1.0, suffix=length)
        self.legs_long = QSpinBox()
        self.legs_long.setRange(1, 50)
        self.legs_thick = QSpinBox()
        self.legs_thick.setRange(1, 50)
        rows: list[tuple[str, QWidget]] = [
            ("Name", self.name),
            ("Members", self.members),
            ("Moment in the wall's plane", self.in_plane),
            ("f'c", self.fc),
            ("fy", self.fy),
            ("fyt", self.fyt),
            ("Design displacement δu", self.delta_u),
            ("Storeys ns", self.storeys),
            ("Wall length lw", self.lw),
            ("Thickness tw", self.tw),
            ("Cover to bar centre", self.cover),
            ("End bar", self.boundary_bar),
            ("End bar lines", self.boundary_lines),
            ("Web vertical bar", self.web_bar),
            ("Web vertical spacing", self.web_spacing),
            ("Curtains", self.curtains),
            ("Horizontal bar", self.horizontal_bar),
            ("Horizontal spacing", self.horizontal_spacing),
            ("Tie", self.tie),
            ("Tie spacing", self.tie_spacing),
            ("Tie legs along the length", self.legs_long),
            ("Tie legs across the thickness", self.legs_thick),
        ]
        for text, widget in rows:
            form.addRow(tr(text), widget)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #a00;")
        form.addRow(self.error)
        layout.addWidget(self.editor, 2)
        self.tabs.addTab(page, tr("Walls"))

    def _default_pier(self, element_ids: list[int]) -> WallPier:
        m, mpa = self._metre, self._mpa
        section = WallSection(
            length=3.0 * m,
            thickness=0.25 * m,
            cover=0.05 * m,
            boundary_bar="φ20",
            boundary_lines=[BarLine(distance=0.05 * m, bars=2), BarLine(distance=0.2 * m, bars=2)],
            web_bar="φ12",
            web_spacing=0.2 * m,
            horizontal_bar="φ12",
            horizontal_spacing=0.2 * m,
        )
        names = {p.name for p in self._piers}
        n = len(self._piers) + 1
        while f"W{n}" in names:
            n += 1
        return WallPier(
            name=f"W{n}", element_ids=element_ids, section=section, fc=28.0 * mpa, fy=420.0 * mpa
        )

    def _on_add(self) -> None:
        self._store()
        pier = self._default_pier(list(self._selected))
        self._piers.append(pier)
        self.wall_list.addItem(pier.name)
        self.wall_list.setCurrentRow(len(self._piers) - 1)
        self._enable_editor()

    def _on_remove(self) -> None:
        row = self.wall_list.currentRow()
        if not 0 <= row < len(self._piers):
            return
        self._current = -1
        del self._piers[row]
        self.wall_list.takeItem(row)
        self._enable_editor()

    def _enable_editor(self) -> None:
        has = bool(self._piers)
        self.editor.setEnabled(has)
        self.remove_button.setEnabled(has)

    def _on_current(self, row: int) -> None:
        self._store()
        self._current = row
        if 0 <= row < len(self._piers):
            self._load(self._piers[row])

    def _load(self, pier: WallPier) -> None:
        self._loading = True
        s = pier.section
        self.name.setText(pier.name)
        self.members.setText(
            ", ".join(label_of(self._project, "element", e) for e in pier.element_ids)
        )
        self.in_plane.setCurrentIndex(self.in_plane.findData(pier.in_plane))
        self.fc.setValue(pier.fc)
        self.fy.setValue(pier.fy)
        self.fyt.setValue(pier.fyt or 0.0)
        self.delta_u.setValue(pier.delta_u or 0.0)
        self.storeys.setValue(pier.storeys or 0)
        self.lw.setValue(s.length)
        self.tw.setValue(s.thickness)
        self.cover.setValue(s.cover)
        self.boundary_bar.setText(s.boundary_bar)
        self.boundary_lines.setText(format_lines(s.boundary_lines))
        self.web_bar.setText(s.web_bar)
        self.web_spacing.setValue(s.web_spacing)
        self.curtains.setCurrentIndex(self.curtains.findData(s.curtains))
        self.horizontal_bar.setText(s.horizontal_bar)
        self.horizontal_spacing.setValue(s.horizontal_spacing)
        self.tie.setText(s.tie or "")
        self.tie_spacing.setValue(s.tie_spacing or 0.0)
        self.legs_long.setValue(s.tie_legs_long)
        self.legs_thick.setValue(s.tie_legs_thick)
        self.error.setText("")
        self._loading = False

    def _edited(self, pier: WallPier) -> WallPier:
        """``pier`` with what the editor holds; raises ``ValueError`` when it is not valid."""
        tie = self.tie.text().strip() or None
        section = pier.section.model_copy(
            update={
                "length": self.lw.value(),
                "thickness": self.tw.value(),
                "cover": self.cover.value(),
                "boundary_bar": self.boundary_bar.text().strip(),
                "boundary_lines": parse_lines(self.boundary_lines.text()),
                "web_bar": self.web_bar.text().strip(),
                "web_spacing": self.web_spacing.value(),
                "curtains": self.curtains.currentData(),
                "horizontal_bar": self.horizontal_bar.text().strip(),
                "horizontal_spacing": self.horizontal_spacing.value(),
                "tie": tie,
                "tie_spacing": _optional(self.tie_spacing) if tie else None,
                "tie_legs_long": self.legs_long.value(),
                "tie_legs_thick": self.legs_thick.value(),
            }
        )
        data = pier.model_dump()
        data.update(
            name=self.name.text().strip() or pier.name,
            section=section.model_dump(),
            in_plane=self.in_plane.currentData(),
            fc=self.fc.value(),
            fy=self.fy.value(),
            fyt=_optional(self.fyt),
            delta_u=_optional(self.delta_u),
            storeys=self.storeys.value() or None,
        )
        return WallPier.model_validate(data)

    def _store(self) -> bool:
        """Keep the editor's values in the current wall; False (and a message) when invalid."""
        row = self._current
        if self._loading or not 0 <= row < len(self._piers):
            return True
        try:
            pier = self._edited(self._piers[row])
        except ValueError as exc:
            self.error.setText(tr("Not kept: {error}").format(error=str(exc).splitlines()[-1]))
            return False
        self.error.setText("")
        self._piers[row] = pier
        item = self.wall_list.item(row)
        if item is not None:
            item.setText(pier.name)
        return True

    def walls(self) -> list[WallPier]:
        self._store()
        return list(self._piers)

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
        splitter = QSplitter(Qt.Orientation.Vertical)
        self.table = QTableWidget(0, len(_WALL_HEADERS))
        self.table.setHorizontalHeaderLabels([tr(h) for h in _WALL_HEADERS])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.currentCellChanged.connect(lambda r, *_: self._show_detail(r))
        splitter.addWidget(self.table)
        self.member_table = QTableWidget(0, len(_MEMBER_HEADERS))
        self.member_table.setHorizontalHeaderLabels([tr(h) for h in _MEMBER_HEADERS])
        self.member_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        splitter.addWidget(self.member_table)
        self.detail = QTextBrowser()
        splitter.addWidget(self.detail)
        self.coupling_table = QTableWidget(0, len(_COUPLING_HEADERS))
        self.coupling_table.setHorizontalHeaderLabels([tr(h) for h in _COUPLING_HEADERS])
        self.coupling_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        splitter.addWidget(self.coupling_table)
        layout.addWidget(splitter, 1)
        self.tabs.addTab(page, tr("Check"))

    def settings(self) -> DesignSettings:
        """The project's design settings with the walls of the dialog."""
        concrete = self._design.concrete or ConcreteDesign()
        concrete = concrete.model_copy(
            update={"walls": self.walls(), "coupling_beams": self.coupling.beams()}
        )
        empty = concrete == ConcreteDesign()
        return self._design.model_copy(update={"concrete": None if empty else concrete})

    def report(self) -> WallReport | None:
        return self._report

    def failing_elements(self) -> set[int]:
        if self._report is None:
            return set()
        failing = {w.name for w in self._report.walls if w.status == "NG"}
        out = {e for p in self._piers if p.name in failing for e in p.element_ids}
        beams = {c.name for c in self._report.coupling if c.status == "NG"}
        out |= {e for b in self.coupling.beams() if b.name in beams for e in b.element_ids}
        return out

    def _on_select_failing(self) -> None:
        self.select_failing_requested = True
        self.accept()

    def check(self) -> None:
        """Run the check on the walls the dialog holds now."""
        self._report = concrete_wall_check(self._project, self._results, self.settings())
        report = self._report
        items: list[tuple[str, float]] = [(w.status, w.ratio) for w in report.walls]
        items += [(c.status, c.ratio) for c in report.coupling]
        failing = sum(1 for status, _ratio in items if status == "NG")
        largest = max((ratio for _status, ratio in items), default=0.0)
        self.summary.setText(
            tr(
                "{n} walls and {m} coupling beams checked, {failing} fail, largest ratio {ratio}."
            ).format(
                n=len(report.walls),
                m=len(report.coupling),
                failing=failing,
                ratio=format_number(largest),
            )
            if items
            else tr("No wall defined: add one on the Walls tab.")
        )
        self._fill_coupling()
        self.select_failing.setEnabled(failing > 0)
        self.table.setRowCount(len(report.walls))
        for r, wall in enumerate(report.walls):
            boundary = (
                (tr("Required") if wall.special_boundary else tr("Not required")) if wall.lw else ""
            )
            values = (
                wall.name,
                str(len(wall.members)),
                format_number(wall.hw / wall.lw) if wall.lw else "",
                format_number(wall.omega_v),
                format_number(wall.omega_dyn),
                boundary,
                format_number(wall.ratio),
                tr(wall.status),
            )
            for c, text in enumerate(values):
                item = QTableWidgetItem(text)
                if wall.status == "NG":
                    item.setBackground(_FAIL)
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()
        self.member_table.setRowCount(0)
        self.detail.setPlainText("\n".join(tr(n) for n in report.notes))
        if report.walls:
            self.table.setCurrentCell(0, 0)
            self._show_detail(0)

    def _fill_coupling(self) -> None:
        rows = self._report.coupling if self._report is not None else []
        language = current_language()
        self.coupling_table.setRowCount(len(rows))
        for r, beam in enumerate(rows):
            values = (
                beam.name,
                format_number(beam.ln / beam.h) if beam.h else "",
                format_number(beam.vu),
                tr("Yes") if beam.diagonals_required else tr("No"),
                format_number(beam.alpha) if beam.alpha else "",
                format_number(beam.phi_vn),
                format_number(beam.ratio),
                translate_design(beam.governing, language),
                tr(beam.status),
            )
            for c, text in enumerate(values):
                item = QTableWidgetItem(text)
                if beam.status == "NG":
                    item.setBackground(_FAIL)
                if beam.notes:
                    item.setToolTip("\n".join(translate_design(n, language) for n in beam.notes))
                self.coupling_table.setItem(r, c, item)
        self.coupling_table.resizeColumnsToContents()

    def _show_detail(self, r: int) -> None:
        if self._report is None or not 0 <= r < len(self._report.walls):
            return
        wall = self._report.walls[r]
        language = current_language()

        def t(text: str) -> str:
            return translate_design(text, language)

        self.member_table.setRowCount(len(wall.members))
        for i, m in enumerate(wall.members):
            values = (
                m.label,
                format_number(m.bottom),
                format_number(m.top),
                format_number(m.pu),
                format_number(m.mu),
                format_number(m.phi_mn),
                format_number(m.flexure),
                format_number(m.vu),
                format_number(m.ve),
                format_number(m.phi_vn),
                format_number(m.shear),
                format_number(m.rho_l),
                format_number(m.rho_t),
                t(m.load_set),
            )
            for c, text in enumerate(values):
                item = QTableWidgetItem(text)
                if max(m.flexure, m.shear) > self._design.ratio_limit:
                    item.setBackground(_FAIL)
                self.member_table.setItem(i, c, item)
        self.member_table.resizeColumnsToContents()
        lines = [f"<b>{wall.name}</b>"]
        if wall.lw:
            lines.append(
                f"hw = {format_number(wall.hw)}, lw = {format_number(wall.lw)}, "
                f"δu = {format_number(wall.delta_u)}, c = {format_number(wall.c)}, "
                f"{t('c limit')} = {format_number(wall.c_limit)}"
            )
            if wall.special_boundary:
                lines.append(
                    f"{t('Special boundary element')}: {format_number(wall.boundary_length)} "
                    f"x {format_number(wall.boundary_height)}"
                )
        lines.append("<table cellspacing='4'>")
        for check in wall.checks:
            ratio = format_number(check.ratio)
            mark = f"<b>{ratio}</b>" if check.ratio > self._design.ratio_limit else ratio
            lines.append(
                f"<tr><td>{t(check.name)}</td><td>{check.clause}</td>"
                f"<td>{t(check.detail)}</td><td>{mark}</td></tr>"
            )
        lines.append("</table>")
        lines += [f"<p>{t(note)}</p>" for note in wall.notes]
        self.detail.setHtml("<br>".join(lines))


__all__ = ["ConcreteWallsDialog", "format_lines", "parse_lines"]
