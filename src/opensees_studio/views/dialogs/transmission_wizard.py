"""Transmission tower wizard: a square lattice body, cross-arms, load trees and wind.

Five pages: the body, the cross-arms, the sections, the load hypotheses (the
factored wire loads of each, at the attachments) and the wind on the steel.
A wireframe preview on the side follows the body and the arms.

Everything it builds comes from :mod:`opensees_studio.core.towers.transmission`;
the wizard is fields, the preview and their translation into a
:class:`~opensees_studio.core.lattice_tower.LatticeTowerSpec`, the
:class:`~opensees_studio.core.towers.transmission.CrossArm` rows, a section
choice and :class:`~opensees_studio.core.towers.transmission.TransmissionLoads`.
The caller plans and inserts the result. Given a ``planner``, the last page
plans the tower as the fields stand.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import Project
from opensees_studio.core.lattice_tower import (
    BRACING_LABELS,
    GROUP_COLOURS,
    GROUPS,
    LatticeTowerError,
    LatticeTowerSpec,
    uniform_panels,
)
from opensees_studio.core.number_format import format_number
from opensees_studio.core.towers.plan import DEFAULT_TOWER_SHAPES
from opensees_studio.core.towers.transmission import (
    ARM_COLOURS,
    ARM_GROUPS,
    DEFAULT_ARM_SHAPES,
    ENVELOPE,
    WIND_CODES,
    CrossArm,
    LoadHypothesis,
    StructureWind,
    TransmissionLoads,
    TransmissionPlan,
    WireLoad,
    plan_transmission_tower,
)
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.core.wind import ASCE7_EXPOSURES, RNC07_ROUGHNESS, RNC07_TOPOGRAPHY
from opensees_studio.views.dialogs.parametric_wizard import (
    CompletablePage,
    ParametricWizard,
    cannot_text,
    check_text,
    closing_note,
    number_field,
)
from opensees_studio.views.dialogs.wireframe_preview import WireframePreview
from opensees_studio.views.dialogs.wizard_sections import (
    DefineSections,
    chosen_section,
    define_sections_button,
    fill_section_combo,
    new_section_combo,
)
from opensees_studio.views.float_field import format_float
from opensees_studio.views.i18n import tr
from opensees_studio.views.table_copy import table_item

#: What plans the tower the fields describe: ``(spec, arms, sections, loads)``.
Planner = Callable[
    [LatticeTowerSpec, Sequence[CrossArm], Mapping[str, int | None], TransmissionLoads],
    TransmissionPlan,
]

ARM_COLUMNS = ("Name", "Level", "Length", "Panels", "Sides")
HYPOTHESIS_COLUMNS = ("Name", "Wind azimuth [°]", "Wind factor", "Dead load factor")
WIRE_COLUMNS = ("Hypothesis", "Attachment", "Vertical [kN]", "Transverse [kN]", "Longitudinal [kN]")
_SIDES = ("both", "+y", "-y")


class RowTable(QWidget):
    """A table of text rows with Add and Remove buttons; ``changed`` on every edit."""

    changed = Signal()

    def __init__(
        self, columns: Sequence[str], add_text: str, blank: Sequence[str], tip: str = ""
    ) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, len(columns))
        self.table.setHorizontalHeaderLabels([tr(c) for c in columns])
        self.table.setToolTip(tip)
        self.table.itemChanged.connect(lambda *_a: self.changed.emit())
        self._blank = tuple(blank)
        buttons = QHBoxLayout()
        add = QPushButton(add_text)
        remove = QPushButton("Remove selected")
        add.clicked.connect(lambda: self.add(self._blank))
        remove.clicked.connect(self._remove_selected)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch(1)
        layout.addWidget(self.table)
        layout.addLayout(buttons)

    def add(self, values: Sequence[str]) -> None:
        row = self.table.rowCount()
        self.table.blockSignals(True)
        self.table.insertRow(row)
        for column, text in enumerate(values):
            self.table.setItem(row, column, table_item(text))
        self.table.blockSignals(False)
        self.changed.emit()

    def clear_rows(self) -> None:
        self.table.setRowCount(0)
        self.changed.emit()

    def _remove_selected(self) -> None:
        for row in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(row)
        self.changed.emit()

    def rows(self) -> list[list[str]]:
        out: list[list[str]] = []
        for row in range(self.table.rowCount()):
            cells = []
            for column in range(self.table.columnCount()):
                item = self.table.item(row, column)
                cells.append(item.text().strip() if item is not None else "")
            out.append(cells)
        return out


def _number(text: str, what: str, row: int) -> float:
    try:
        return float(text.replace(",", "."))
    except ValueError:
        raise ValueError(
            tr("Row {row}: {what} is not a number.").format(row=row + 1, what=tr(what))
        ) from None


class TransmissionPreview(WireframePreview):
    """An isometric wireframe of the body and its arms."""

    def set_plan(self, plan: TransmissionPlan | None) -> None:
        if plan is None:
            self.clear()
            return
        members = {**plan.tower.members, **plan.arm_members}
        self.set_members(
            plan.model.nodes,
            plan.model.elements,
            members,
            {**GROUP_COLOURS, **ARM_COLOURS},
            origin=plan.tower.spec.origin,
        )


class TransmissionTowerWizard(ParametricWizard):
    """Collects a transmission tower's body, cross-arms, sections, load trees and wind."""

    TITLE = "Transmission Tower Wizard"
    TOPIC = "define.transmission_tower"

    def __init__(
        self,
        sections: list[Any],
        *,
        units: UnitSystem = UnitSystem.SI_M_N,
        planner: Planner | None = None,
        define_sections: DefineSections | None = None,
        parent: QWidget | None = None,
    ) -> None:
        preview = TransmissionPreview()
        super().__init__(
            title=self.TITLE, topic=self.TOPIC, units=units, preview=preview, parent=parent
        )
        self._preview = preview
        self._sections = sections
        self._define_sections = define_sections
        self._planner = planner
        self._error = ""
        self._load_error = ""
        self._plan_error = ""
        self._build_body_page()
        self._build_arms_page()
        self._build_sections_page()
        self._build_loads_page()
        self._build_wind_page()
        self.add_pages(
            (
                self._page_body,
                self._page_arms,
                self._page_sections,
                self._page_loads,
                self._page_wind,
            )
        )
        self._refresh()
        self.currentIdChanged.connect(lambda _id: self._refresh_plan())
        self.resize(940, 680)

    # ── pages ───────────────────────────────────────────────────────
    def _build_body_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._error
        page.setTitle("Tower body")
        page.setSubTitle("A square lattice body; the line runs along X, the arms reach along ±Y.")
        form = QFormLayout(page)
        self._height = self.length_field(30.0)
        self._base_width = self.length_field(6.0)
        self._base_width.setToolTip("Face width at the base, between leg centres.")
        self._top_width = self.length_field(1.8)
        self._top_width.setToolTip("Face width of the straight top part.")
        self._taper = self.length_field(24.0)
        self._taper.setToolTip(
            "Height where the taper ends; above it the body is straight. Zero: straight "
            "from the base (then the base and top widths must be equal)."
        )
        self._panels = QSpinBox()
        self._panels.setRange(1, 200)
        self._panels.setValue(10)
        self._panels.setToolTip("Panels of equal height; a cross-arm spans one of them.")
        self._bracing = QComboBox()
        for label, pattern in BRACING_LABELS:
            self._bracing.addItem(tr(label), userData=pattern)
        self._horizontals = QCheckBox("Horizontals at every level")
        self._horizontals.setChecked(True)
        self._fixed = QCheckBox("Fixed base (pinned otherwise)")
        form.addRow("Tower height:", self._height)
        form.addRow("Base width:", self._base_width)
        form.addRow("Top width:", self._top_width)
        form.addRow("Taper ends at:", self._taper)
        form.addRow("Panels:", self._panels)
        form.addRow("Bracing:", self._bracing)
        form.addRow(self._horizontals)
        form.addRow(self._fixed)
        self._body_summary = QLabel()
        form.addRow(closing_note(self._body_summary))
        for field in (self._height, self._base_width, self._top_width, self._taper):
            field.valueChanged.connect(self._refresh)
        self._panels.valueChanged.connect(self._refresh)
        self._bracing.currentIndexChanged.connect(self._refresh)
        for box in (self._horizontals, self._fixed):
            box.toggled.connect(self._refresh)
        self._page_body = page

    def _build_arms_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._error
        page.setTitle("Cross-arms")
        page.setSubTitle("Each arm spans the body panel above its level; its tip holds the wire.")
        layout = QVBoxLayout(page)
        self._arms = RowTable(
            ARM_COLUMNS,
            tr("Add cross-arm"),
            ("", "8", format_float(2.0), "2", "both"),
            tr(
                "Level: the body level of the arm's bottom chords, 0 at the base; its top "
                "chords start one level up. Length: from the face of the body to the tip, in "
                "the project's length. Sides: both, +y or -y. The tips are the attachments "
                "'<name> +Y' and '<name> -Y' of the load trees."
            ),
        )
        for name, level, length, panels in (("C1", 7, 3.5, 2), ("C2", 8, 3.0, 2), ("G", 9, 1.5, 1)):
            self._arms.add((name, str(level), format_float(length), str(panels), "both"))
        self._arms.changed.connect(self._refresh)
        layout.addWidget(self._arms)
        self._arm_summary = QLabel()
        layout.addWidget(closing_note(self._arm_summary))
        self._page_arms = page

    def _build_sections_page(self) -> None:
        page = CompletablePage()
        page.setTitle("Sections")
        page.setSubTitle("One section for each kind of member.")
        form = QFormLayout(page)
        self._section_combos: dict[str, QComboBox] = {}
        for key, label in {**GROUPS, **ARM_GROUPS}.items():
            combo = new_section_combo(self._default_text(key), self._sections)
            combo.currentIndexChanged.connect(self._refresh_plan)
            self._section_combos[key] = combo
            form.addRow(tr(label) + ":", combo)
        button = define_sections_button(self, self._define_sections, self.set_sections)
        if button is not None:
            form.addRow(button)
        form.addRow(
            closing_note(
                QLabel(
                    "<i>The wind on the steel is taken from the width of each member facing "
                    "it: choose AISC angles. The sections that do not exist yet are created "
                    "with the tower, as the same undoable step.</i>"
                )
            )
        )
        self._page_sections = page

    def _build_loads_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._load_error
        page.setTitle("Load hypotheses")
        page.setSubTitle(
            "The design-factored wire loads of each hypothesis (the load trees of the job), "
            "and the wind and dead load factors it combines them with."
        )
        layout = QVBoxLayout(page)
        self._hypotheses = RowTable(
            HYPOTHESIS_COLUMNS,
            tr("Add hypothesis"),
            ("", "0", "1", "1"),
            tr(
                "Wind azimuth: 0 blows toward +Y (across the line), 90 toward +X (along it), "
                "a multiple of 45; empty: no wind on the steel. The factors multiply the wind "
                "on the steel and the self weight; the wire loads go in as they are."
            ),
        )
        self._hypotheses.add(("H1", "0", "1", "1"))
        self._wires = RowTable(
            WIRE_COLUMNS,
            tr("Add wire load"),
            ("H1", "", "0", "0", "0"),
            tr(
                "One row per hypothesis and attachment, factored, in kN: vertical downwards, "
                "transverse along +Y, longitudinal along +X. Fill Wire Rows adds a zero row "
                "for every attachment of every hypothesis that has none."
            ),
        )
        fill = QPushButton("Fill Wire Rows")
        fill.clicked.connect(self.fill_wire_rows)
        conductors = QPushButton("From Conductors (MOP 74)…")
        conductors.setToolTip(
            tr(
                "Compute one hypothesis's wire loads from the conductors, the spans and the "
                "wind (ASCE MOP 74, factor 1.0)."
            )
        )
        conductors.clicked.connect(self.open_conductor_loads)
        layout.addWidget(self._hypotheses, 1)
        layout.addWidget(self._wires, 2)
        buttons = QHBoxLayout()
        buttons.addWidget(fill)
        buttons.addWidget(conductors)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self._load_summary = QLabel()
        layout.addWidget(closing_note(self._load_summary))
        self._hypotheses.changed.connect(self._refresh_loads)
        self._wires.changed.connect(self._refresh_loads)
        self._page_loads = page

    def _build_wind_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._plan_error
        page.setTitle("Wind on the steel")
        page.setSubTitle(
            "ASCE 7-22 29.4 (trussed towers), ASCE MOP 74 2.1, the larger of the two, or "
            "RNC-07 Art. 54 Case III (lattices)."
        )
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self._code = QComboBox()
        self._code.addItems(WIND_CODES)
        self._code.setCurrentText(ENVELOPE)
        self._speed = number_field(45.0, minimum=0.0, maximum=150.0, step=1.0, suffix="m/s")
        self._speed.setToolTip(
            "ASCE 7-22: basic wind speed V. MOP 74: 3-second gust of the return period "
            "(100 years). RNC-07: regional speed VR (Table 5)."
        )
        self._exposure = QComboBox()
        self._exposure.addItems(list(ASCE7_EXPOSURES))
        self._exposure.setCurrentText("C")
        self._kzt = number_field(1.0, minimum=0.5, maximum=5.0, step=0.05)
        self._elevation = number_field(0.0, minimum=0.0, maximum=6000.0, step=10.0, suffix="m")
        self._elevation.setToolTip("Ground elevation above sea level (Ke).")
        self._roughness = QComboBox()
        self._roughness.addItems(list(RNC07_ROUGHNESS))
        self._roughness.setCurrentText("R2")
        self._topography = QComboBox()
        self._topography.addItems(list(RNC07_TOPOGRAPHY))
        self._topography.setCurrentText("T3")
        self._no_wind = QCheckBox("No wind on the steel")
        form.addRow("Code:", self._code)
        form.addRow("Wind speed:", self._speed)
        form.addRow("Exposure (ASCE 7, MOP 74):", self._exposure)
        form.addRow("Kzt (ASCE 7, MOP 74):", self._kzt)
        form.addRow("Site elevation (ASCE 7):", self._elevation)
        form.addRow("Roughness (RNC-07):", self._roughness)
        form.addRow("Topography (RNC-07):", self._topography)
        form.addRow(self._no_wind)
        layout.addLayout(form)
        self._wind_summary = QLabel()
        layout.addWidget(closing_note(self._wind_summary))
        for combo in (self._code, self._exposure, self._roughness, self._topography):
            combo.currentIndexChanged.connect(self._refresh_plan)
        for field in (self._speed, self._kzt, self._elevation):
            field.valueChanged.connect(self._refresh_plan)
        self._no_wind.toggled.connect(self._refresh_plan)
        self._page_wind = page

    # ── behaviour ───────────────────────────────────────────────────
    @staticmethod
    def _default_text(key: str) -> str:
        shapes = {**DEFAULT_TOWER_SHAPES, **DEFAULT_ARM_SHAPES}
        return tr("Create {name}").format(name=shapes[key])

    def set_sections(self, sections: list[Any]) -> None:
        self._sections = sections
        for key, combo in self._section_combos.items():
            fill_section_combo(combo, self._default_text(key), sections)

    def _refresh(self, *_args: object) -> None:
        try:
            spec = self.spec()
            arms = self.arms()
            plan = plan_transmission_tower(Project(), spec, arms)
        except ValueError as exc:
            self._error = str(exc)
            self._body_summary.setText(check_text(self._error))
            self._arm_summary.setText(check_text(self._error))
            self._preview.set_plan(None)
            self._attachments: list[str] = []
            self._heights: dict[str, float] = {}
        else:
            self._error = ""
            self._preview.set_plan(plan)
            self._attachments = list(plan.attachments)
            metres = length_scale(self._units, UnitSystem.SI_M_N)
            z = {n.id: n.coords[2] for n in plan.model.nodes}
            base = spec.origin[2]
            self._heights = {
                name: (z[joint] - base) * metres for name, joint in plan.attachments.items()
            }
            levels = spec.levels()
            self._body_summary.setText(
                tr("{nodes} joints, {elements} members; levels at {levels} {unit}.").format(
                    nodes=len(plan.tower.nodes),
                    elements=len(plan.tower.elements),
                    levels=", ".join(format_number(z) for z in levels),
                    unit=self._unit,
                )
            )
            self._arm_summary.setText(
                tr("Attachments: {names}.").format(names=", ".join(self._attachments) or "-")
            )
        self._page_body.completeChanged.emit()
        self._page_arms.completeChanged.emit()
        self._refresh_loads()

    def fill_wire_rows(self) -> None:
        """A zero row for every attachment of every hypothesis that has none."""
        have = {(r[0], r[1]) for r in self._wires.rows()}
        for row in self._hypotheses.rows():
            for name in getattr(self, "_attachments", []):
                if row[0] and (row[0], name) not in have:
                    self._wires.add((row[0], name, "0", "0", "0"))

    def open_conductor_loads(self) -> None:
        from opensees_studio.views.dialogs.conductor_loads import ConductorLoadsDialog

        dialog = ConductorLoadsDialog(getattr(self, "_heights", {}), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.apply_conductor_loads(dialog.hypothesis_name(), dialog.azimuth(), dialog.loads())

    def apply_conductor_loads(
        self, name: str, azimuth: str, loads: Mapping[str, tuple[float, float, float]]
    ) -> None:
        """Replace hypothesis ``name`` and its wire rows with ``loads`` (kN, factor 1.0)."""
        hypotheses = [r for r in self._hypotheses.rows() if r[0] != name]
        wires = [r for r in self._wires.rows() if r[0] != name]
        hypotheses.append([name, azimuth, "1", "1"])
        for attachment, (v, t, ell) in loads.items():
            wires.append([name, attachment, format_float(v), format_float(t), format_float(ell)])
        for table, rows in ((self._hypotheses, hypotheses), (self._wires, wires)):
            table.clear_rows()
            for row in rows:
                table.add(row)

    def _refresh_loads(self, *_args: object) -> None:
        if not hasattr(self, "_load_summary"):
            return
        try:
            hypotheses = self.hypotheses()
        except ValueError as exc:
            self._load_error = str(exc)
            self._load_summary.setText(check_text(self._load_error))
        else:
            self._load_error = ""
            self._load_summary.setText(
                tr("{n} hypothesis(es), {wires} wire load row(s).").format(
                    n=len(hypotheses), wires=sum(len(h.wires) for h in hypotheses)
                )
            )
        self._page_loads.completeChanged.emit()
        self._refresh_plan()

    def _refresh_plan(self, *_args: object) -> None:
        if not hasattr(self, "_page_wind"):
            return
        self._plan_error = ""
        text = ""
        ready = not self._error and not self._load_error
        if self._planner is not None and ready and self.currentPage() is self._page_wind:
            try:
                plan = self._planner(self.spec(), self.arms(), self.section_choice(), self.loads())
            except ValueError as exc:
                self._plan_error = str(exc)
                text = cannot_text("Cannot create the tower:", self._plan_error)
            else:
                text = self._plan_summary(plan)
        self._wind_summary.setText(text)
        self._page_wind.completeChanged.emit()

    def _plan_summary(self, plan: TransmissionPlan) -> str:
        model = plan.model
        text = tr(
            "<b>{nodes}</b> joints, <b>{elements}</b> members, <b>{cases}</b> new load "
            "cases and <b>{combinations}</b> combinations."
        ).format(
            nodes=len(model.nodes),
            elements=len(model.elements),
            cases=len(model.cases),
            combinations=len(model.combinations),
        )
        for name, records in plan.wind.items():
            text += "<br>" + tr("{case}: <b>{force} kN</b> on the steel.").format(
                case=name, force=format_number(sum(r.force for r in records) / 1000.0)
            )
        return text

    # ── results ─────────────────────────────────────────────────────
    def spec(self) -> LatticeTowerSpec:
        height = self._height.value()
        if height <= 0.0:
            raise LatticeTowerError("The tower must have a positive height.")
        return LatticeTowerSpec(
            legs=4,
            base_width=self._base_width.value(),
            top_width=self._top_width.value(),
            taper_height=self._taper.value(),
            panels=uniform_panels(height, self._panels.value(), self._bracing.currentData()),
            horizontals=self._horizontals.isChecked(),
            fixed_base=self._fixed.isChecked(),
        )

    def arms(self) -> tuple[CrossArm, ...]:
        """The rows of the cross-arm table.

        Raises:
            ValueError: when a cell is not a number or a side is not both, +y or -y.
        """
        out: list[CrossArm] = []
        for row, (name, level, length, panels, sides) in enumerate(self._arms.rows()):
            side = (sides or "both").lower()
            if side not in _SIDES:
                raise ValueError(tr("Row {row}: sides is both, +y or -y.").format(row=row + 1))
            out.append(
                CrossArm(
                    level=int(_number(level, "Level", row)),
                    length=_number(length, "Length", row),
                    panels=int(_number(panels or "1", "Panels", row)),
                    sides=side,
                    name=name,
                )
            )
        return tuple(out)

    def section_choice(self) -> dict[str, int | None]:
        return {key: chosen_section(combo) for key, combo in self._section_combos.items()}

    def hypotheses(self) -> tuple[LoadHypothesis, ...]:
        """The hypotheses with their wire rows.

        Raises:
            ValueError: when a cell is not a number or a wire row names no hypothesis.
        """
        wires: dict[str, list[WireLoad]] = {}
        names: list[str] = []
        rows = self._hypotheses.rows()
        for name, *_rest in rows:
            if not name:
                raise ValueError(tr("Every hypothesis needs a name."))
            names.append(name)
            wires[name] = []
        for row, (hyp, attachment, v, t, ell) in enumerate(self._wires.rows()):
            if hyp not in wires:
                raise ValueError(
                    tr("Wire row {row}: there is no hypothesis {name}.").format(
                        row=row + 1, name=hyp
                    )
                )
            wires[hyp].append(
                WireLoad(
                    attachment,
                    _number(v, "Vertical", row),
                    _number(t, "Transverse", row),
                    _number(ell, "Longitudinal", row),
                )
            )
        out: list[LoadHypothesis] = []
        for row, (name, azimuth, wind_factor, dead_factor) in enumerate(rows):
            out.append(
                LoadHypothesis(
                    name,
                    tuple(wires[name]),
                    wind_azimuth=_number(azimuth, "Wind azimuth", row) if azimuth else None,
                    wind_factor=_number(wind_factor or "1", "Wind factor", row),
                    dead_factor=_number(dead_factor or "1", "Dead load factor", row),
                )
            )
        return tuple(out)

    def structure_wind(self) -> StructureWind | None:
        if self._no_wind.isChecked():
            return None
        return StructureWind(
            code=self._code.currentText(),
            speed=self._speed.value(),
            exposure=self._exposure.currentText(),
            kzt=self._kzt.value(),
            site_elevation=self._elevation.value(),
            roughness=self._roughness.currentText(),
            topography=self._topography.currentText(),
        )

    def loads(self) -> TransmissionLoads:
        return TransmissionLoads(hypotheses=self.hypotheses(), wind=self.structure_wind())


__all__ = ["RowTable", "TransmissionPreview", "TransmissionTowerWizard"]
