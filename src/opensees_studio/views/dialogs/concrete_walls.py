"""Design → Concrete Walls (ACI 318): special (18.10) and ordinary (Chapter 11) walls.

A wall is a stack of frame members modelled as a wide column (one or more per
storey, their section the wall's gross section) or the shells of a pier label;
the Walls tab defines each one from the selected members or the labels and edits what it is made of, the Check tab runs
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
    QSplitter,
    QTableWidget,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import FRAME_ELEMENT_CLASSES
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.design.wall_model import BarLine, WallPier, WallSection
from opensees_studio.core.labels import label_of
from opensees_studio.core.number_format import format_number, shown_number
from opensees_studio.core.units import labels_for, metres_per_unit, newtons_per_unit
from opensees_studio.core.wall_segments import WallSegment, wall_segments
from opensees_studio.services.concrete_walls import WallReport, concrete_wall_check
from opensees_studio.services.design_i18n import translate_design
from opensees_studio.views.dialogs.coupling_beams_tab import CouplingBeamsTab
from opensees_studio.views.dialogs.parametric_wizard import number_field
from opensees_studio.views.float_field import FloatField, format_float
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import table_item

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
    "ρt required",
    "Boundary",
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
    return "; ".join(f"{format_float(line.distance)}x{line.bars}" for line in lines)


def _optional(field: FloatField) -> float | None:
    value = field.value()
    return value if value > 0.0 else None


class ConcreteWallsDialog(FittedDialog):
    """Defines the walls of the design settings and checks them against ACI 318."""

    def __init__(
        self,
        project: Any,
        case_results: Mapping[int, Any],
        selected_elements: Collection[int] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Concrete Walls (ACI 318)"))
        self.resize(1100, 680)
        self._project = project
        self._results = case_results
        self._design: DesignSettings = project.design or DesignSettings()
        concrete = self._design.concrete or ConcreteDesign()
        self._piers: list[WallPier] = list(concrete.walls)
        self._frames = {e.id for e in project.elements if isinstance(e, FRAME_ELEMENT_CLASSES)}
        self._selected = sorted(e for e in selected_elements if e in self._frames)
        self._segments = wall_segments(project)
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
                "Walls of shells with a pier label, or modelled as wide columns. Special "
                "walls (18.10): flexure with axial force, amplified shear, distributed "
                "steel, boundary elements and sliding at the base. Ordinary walls "
                "(Chapter 11): flexure with axial force, shear and least steel."
            )
        )
        intro.setWordWrap(True)
        root.addWidget(intro)
        self.edition = QComboBox()
        self.edition.addItems(["ACI 318-19", "ACI 318-25"])
        self.edition.setCurrentText(concrete.code)
        self.edition.setToolTip(
            tr(
                "Edition of ACI 318 for all the concrete design of the project. 318-25 "
                "amplifies the earthquake shear of a special wall in another way, raises the "
                "shear limit of walls with flanges and spaces the hoops of coupling beams by "
                "the grade of their bars."
            )
        )
        self.edition.activated.connect(self.check)
        edition_row = QFormLayout()
        edition_row.addRow(tr("Edition:"), self.edition)
        root.addLayout(edition_row)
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
            [s for s in self._segments if s.kind == "spandrel"],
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
        self.add_labels_button = QPushButton(tr("Add Walls From Pier Labels"))
        self.add_labels_button.setToolTip(
            tr(
                "One wall for each pier label of the shells that has none yet (Assign → "
                "Pier and Spandrel Labels)."
            )
        )
        self.add_labels_button.clicked.connect(self._on_add_labels)
        self.remove_button = QPushButton(tr("Remove Wall"))
        self.remove_button.clicked.connect(self._on_remove)
        left.addWidget(self.add_button)
        left.addWidget(self.add_labels_button)
        left.addWidget(self.remove_button)
        layout.addLayout(left, 1)

        self.editor = QWidget()
        form = QFormLayout(self.editor)
        length, stress = self._labels.length, self._labels.stress
        big = 1e9
        self.name = QLineEdit()
        self.members = QLabel()
        self.members.setWordWrap(True)
        self.category = QComboBox()
        self.category.addItem(tr("Special (18.10)"), "special")
        self.category.addItem(tr("Ordinary (Chapter 11)"), "ordinary")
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
        self.storeys.setToolTip(
            tr("ns of ACI 318-19 18.10.3.1.3 (318-25 does not use it); 0: the members of the wall.")
        )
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
        self.flange_ends = QCheckBox(tr("Also at the free ends of the flanges"))
        self.flange_ends.setToolTip(
            tr(
                "For a pier of shells with flanges (T, L, C): the free ends of the flanges "
                "have the end bars too. The rest of a flange has the web's vertical bars."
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
            ("Wall type", self.category),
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
            ("", self.flange_ends),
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
            form.addRow(tr(text) if text else "", widget)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #a00;")
        form.addRow(self.error)
        layout.addWidget(self.editor, 2)
        self.tabs.addTab(page, tr("Walls"))

    def _default_pier(
        self, name: str, element_ids: list[int], base: WallSegment | None = None
    ) -> WallPier:
        """A wall to start from; ``base`` is the lowest storey of a pier of shells."""
        m, mpa = self._metre, self._mpa
        length, thickness = 3.0 * m, 0.25 * m
        if base is not None:
            length = base.start.length
            thickness = base.start.thickness or thickness
        cover = min(0.05 * m, 0.25 * thickness)
        section = WallSection(
            length=length,
            thickness=thickness,
            cover=cover,
            boundary_bar="φ20",
            boundary_lines=[
                BarLine(distance=d, bars=2) for d in (cover, 0.2 * m) if d < 0.5 * length
            ],
            web_bar="φ12",
            web_spacing=0.2 * m,
            horizontal_bar="φ12",
            horizontal_spacing=0.2 * m,
        )
        return WallPier(
            name=name,
            element_ids=element_ids,
            pier_label=base.label if base is not None else None,
            section=section,
            fc=28.0 * mpa,
            fy=420.0 * mpa,
        )

    def _new_name(self) -> str:
        names = {p.name for p in self._piers}
        n = len(self._piers) + 1
        while f"W{n}" in names:
            n += 1
        return f"W{n}"

    def _append(self, piers: list[WallPier]) -> None:
        for pier in piers:
            self._piers.append(pier)
            self.wall_list.addItem(pier.name)
        self.wall_list.setCurrentRow(len(self._piers) - 1)
        self._enable_editor()

    def _on_add(self) -> None:
        self._store()
        self._append([self._default_pier(self._new_name(), list(self._selected))])

    def _free_labels(self) -> dict[str, WallSegment]:
        """The pier labels no wall has yet, each with its lowest storey."""
        used = {p.pier_label for p in self._piers}
        out: dict[str, WallSegment] = {}
        for segment in self._segments:
            if segment.kind == "pier" and segment.label not in used:
                out.setdefault(segment.label, segment)
        return out

    def _on_add_labels(self) -> None:
        self._store()
        names = {p.name for p in self._piers}
        self._append(
            [
                self._default_pier(label if label not in names else f"{label} (shells)", [], base)
                for label, base in self._free_labels().items()
            ]
        )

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
        self.add_labels_button.setEnabled(bool(self._free_labels()))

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
            tr("Shells of the pier {label}").format(label=pier.pier_label)
            if pier.pier_label
            else ", ".join(label_of(self._project, "element", e) for e in pier.element_ids)
        )
        for widget in (self.in_plane, self.lw, self.tw):
            # A wall of shells takes these from its shells, storey by storey.
            widget.setEnabled(not pier.pier_label)
        self.flange_ends.setEnabled(self._has_flanges(pier))
        self.flange_ends.setChecked(s.flange_end_bars)
        self.category.setCurrentIndex(self.category.findData(pier.category))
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

    def _has_flanges(self, pier: WallPier) -> bool:
        return any(
            s.kind == "pier" and s.label == pier.pier_label and not s.flat for s in self._segments
        )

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
                "flange_end_bars": self.flange_ends.isChecked(),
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
            category=self.category.currentData(),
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
            update={
                "code": self.edition.currentText(),
                "walls": self.walls(),
                "coupling_beams": self.coupling.beams(),
            }
        )
        empty = concrete == ConcreteDesign()
        return self._design.model_copy(update={"concrete": None if empty else concrete})

    def report(self) -> WallReport | None:
        return self._report

    def failing_elements(self) -> set[int]:
        if self._report is None:
            return set()
        out = {e for w in self._report.walls if w.status == "NG" for e in w.element_ids}
        return out | {e for b in self._report.coupling if b.status == "NG" for e in b.element_ids}

    def _on_select_failing(self) -> None:
        self.select_failing_requested = True
        self.accept()

    def check(self, *_: object) -> None:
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
                shown_number(wall.hw / wall.lw) if wall.lw else "",
                shown_number(wall.omega_v) if wall.category == "special" else "",
                shown_number(wall.omega_dyn) if wall.category == "special" else "",
                boundary if wall.category == "special" else tr("Ordinary wall"),
                shown_number(wall.ratio),
                tr(wall.status),
            )
            for c, text in enumerate(values):
                item = table_item(text)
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
                shown_number(beam.ln / beam.h) if beam.h else "",
                shown_number(beam.vu),
                tr("Yes") if beam.diagonals_required else tr("No"),
                shown_number(beam.alpha) if beam.alpha else "",
                shown_number(beam.phi_vn),
                shown_number(beam.ratio),
                translate_design(beam.governing, language),
                tr(beam.status),
            )
            for c, text in enumerate(values):
                item = table_item(text)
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
                shown_number(m.bottom),
                shown_number(m.top),
                shown_number(m.pu),
                shown_number(m.mu),
                shown_number(m.phi_mn),
                shown_number(m.flexure),
                shown_number(m.vu),
                shown_number(m.ve),
                shown_number(m.phi_vn),
                shown_number(m.shear),
                shown_number(m.rho_l),
                shown_number(m.rho_t),
                shown_number(m.rho_t_required),
                t(m.boundary),
                t(m.load_set),
            )
            for c, text in enumerate(values):
                item = table_item(text)
                if max(m.flexure, m.shear) > self._design.ratio_limit:
                    item.setBackground(_FAIL)
                self.member_table.setItem(i, c, item)
        self.member_table.resizeColumnsToContents()
        lines = [f"<b>{wall.name}</b>"]
        if wall.lw:
            line = f"hw = {format_number(wall.hw)}, lw = {format_number(wall.lw)}"
            if wall.category == "special":
                line += (
                    f", δu = {format_number(wall.delta_u)}, c = {format_number(wall.c)}, "
                    f"{t('c limit')} = {format_number(wall.c_limit)}"
                )
            lines.append(line)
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
