"""Elevated Tank Wizard: a cross-braced, column-supported water tank (AWWA D100-21).

Three pages: the tower and the tank, the sections of the columns, struts and
rods, and the loads (the weight of the empty tank, the wind and the earthquake
of the site). A wireframe preview on the side follows every field.

Everything it builds comes from :mod:`opensees_studio.core.tanks.elevated`; the
wizard is fields, the preview and their translation into an
:class:`~opensees_studio.core.tanks.elevated.ElevatedTankSpec`, a section
choice, a rod diameter and :class:`~opensees_studio.core.tanks.elevated.TankLoads`.
The caller plans and inserts the result, so cancelling leaves nothing behind.
Given a ``planner``, the last page plans the tank as the fields stand and shows
what the project would gain, or why it cannot be built.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QLabel, QSpinBox, QWidget

from opensees_studio.core.number_format import format_number
from opensees_studio.core.tanks import awwa_d100 as d100
from opensees_studio.core.tanks.elevated import (
    DEFAULT_ROD_DIAMETER,
    DEFAULT_TANK_SHAPES,
    TANK_GROUP_COLOURS,
    ElevatedTank,
    ElevatedTankPlan,
    ElevatedTankSpec,
    TankError,
    TankLoads,
    TankSeismic,
    TankWind,
    build_elevated_tank,
)
from opensees_studio.core.units import UnitSystem, length_scale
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
from opensees_studio.views.i18n import tr

#: What plans the tank the fields describe: ``(spec, sections, rod diameter m, loads)``.
Planner = Callable[[ElevatedTankSpec, Mapping[str, int | None], float, TankLoads], ElevatedTankPlan]

#: Members whose section the wizard asks for.
SECTION_LABELS: dict[str, str] = {"columns": "Columns", "struts": "Struts", "rods": "Rods"}

#: (label, surface of Table 3).
SURFACES: tuple[tuple[str, str], ...] = (
    ("Moderately smooth", "smooth"),
    ("Rough (d'/d = 0.02)", "rough"),
    ("Very rough (d'/d = 0.08)", "very rough"),
)


class TankPreview(WireframePreview):
    """An isometric wireframe of the tower and the tank's stiff frame."""

    def set_tank(self, tank: ElevatedTank | None, origin: tuple[float, float, float]) -> None:
        """Draw ``tank``; None clears the preview."""
        if tank is None:
            self.clear()
            return
        self.set_members(tank.nodes, tank.elements, tank.members, TANK_GROUP_COLOURS, origin=origin)


class ElevatedTankWizard(ParametricWizard):
    """Collects an elevated tank's tower, tank, sections and loads."""

    def __init__(
        self,
        sections: list[Any],
        *,
        units: UnitSystem = UnitSystem.SI_M_N,
        planner: Planner | None = None,
        define_sections: DefineSections | None = None,
        parent: QWidget | None = None,
    ) -> None:
        preview = TankPreview()
        super().__init__(
            title="Elevated Tank Wizard",
            topic="define.elevated_tank",
            units=units,
            preview=preview,
            parent=parent,
        )
        self._preview = preview
        self._sections = sections
        self._define_sections = define_sections
        self._planner = planner
        self._error = ""
        self._plan_error = ""
        self._metres = length_scale(units, UnitSystem.SI_M_N)
        self._build_geometry_page()
        self._build_sections_page()
        self._build_loads_page()
        self.add_pages((self._page_geometry, self._page_sections, self._page_loads))
        self._on_toggles()
        self._refresh()
        self.currentIdChanged.connect(lambda _id: self._refresh_plan())
        self.resize(880, 660)

    # ── pages ───────────────────────────────────────────────────────
    def _build_geometry_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._error
        page.setTitle("Tower and tank")
        page.setSubTitle("The columns, the panels of bracing and the size of the tank.")
        form = QFormLayout(page)
        self._columns = QSpinBox()
        self._columns.setRange(4, 24)
        self._columns.setValue(4)
        self._columns.setToolTip(
            "Columns on a circle, the first one on +X. AWWA D100 Eq 13-15 lists 4 to 18."
        )
        self._base_radius = self.length_field(4.0)
        self._base_radius.setToolTip("Radius of the circle of the columns at the foundation.")
        self._top_radius = self.length_field(3.0)
        self._top_radius.setToolTip(
            "Radius of the circle of the columns where they meet the tank: smaller than "
            "the base for battered columns, equal for straight ones."
        )
        self._height = self.length_field(20.0)
        self._height.setToolTip("From the top of the foundation to the column heads (the tank).")
        self._panels = QSpinBox()
        self._panels.setRange(1, 20)
        self._panels.setValue(3)
        self._panels.setToolTip(
            "Equal panels of bracing: a strut between the columns at every level in "
            "between and two crossing tension-only rods in every face."
        )
        self._diameter = self.length_field(7.0)
        self._tank_height = self.length_field(6.0)
        self._tank_height.setToolTip("Height of the container above the column heads.")
        self._depth = self.length_field(5.5)
        self._depth.setToolTip(
            "Depth of water at the maximum operating level, from the column heads: it "
            "gives the capacity of a cylinder (the heads of the tank are not counted)."
        )
        self._fixed = QCheckBox("Fixed column bases")
        self._fixed.setToolTip("Unticked, the columns are pinned at the foundation.")
        form.addRow("Columns:", self._columns)
        form.addRow("Radius at the base:", self._base_radius)
        form.addRow("Radius at the tank:", self._top_radius)
        form.addRow("Height of the tower:", self._height)
        form.addRow("Panels:", self._panels)
        form.addRow("Tank diameter:", self._diameter)
        form.addRow("Tank height:", self._tank_height)
        form.addRow("Water depth:", self._depth)
        form.addRow(self._fixed)
        self._geometry_summary = QLabel()
        self._geometry_summary.setWordWrap(True)
        form.addRow(self._geometry_summary)
        for field in (
            self._base_radius,
            self._top_radius,
            self._height,
            self._diameter,
            self._tank_height,
            self._depth,
        ):
            field.valueChanged.connect(self._refresh)
        for spin in (self._columns, self._panels):
            spin.valueChanged.connect(self._refresh)
        self._fixed.toggled.connect(self._refresh)
        self._page_geometry = page

    def _build_sections_page(self) -> None:
        page = CompletablePage()
        page.setTitle("Sections")
        page.setSubTitle("One section for each kind of member.")
        form = QFormLayout(page)
        self._section_combos: dict[str, QComboBox] = {}
        for key in SECTION_LABELS:
            combo = new_section_combo(self._default_text(key), self._sections)
            combo.currentIndexChanged.connect(self._refresh_plan)
            self._section_combos[key] = combo
            form.addRow(tr(SECTION_LABELS[key]) + ":", combo)
        self._rod_diameter = number_field(
            DEFAULT_ROD_DIAMETER * 1000.0, minimum=19.0, maximum=200.0, step=1.0, suffix="mm"
        )
        self._rod_diameter.setToolTip(
            "Diameter of the round rods the wizard creates, at least 3/4 in. (19 mm, "
            "AWWA D100 Sec. 3.10.4)."
        )
        form.addRow("Rod diameter:", self._rod_diameter)
        self._rod_diameter.valueChanged.connect(self._refresh_plan)
        button = define_sections_button(self, self._define_sections, self.set_sections)
        if button is not None:
            form.addRow(button)
        note = QLabel(
            "<i>The sections that do not exist yet are created with the tank, as the same "
            "undoable step: AISC pipes for the columns and struts, round bars for the "
            "rods, and a stiff, weightless section for the tank. They are a starting point, "
            "not a design.</i>"
        )
        form.addRow(closing_note(note))
        self._page_sections = page

    def _build_loads_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._plan_error
        page.setTitle("Loads (AWWA D100-21)")
        page.setSubTitle("The empty tank, the water, the wind and the earthquake of the site.")
        form = QFormLayout(page)
        self._tank_weight = number_field(100.0, minimum=0.0, maximum=1e7, step=10.0, suffix="kN")
        self._tank_weight.setToolTip(
            "Weight of the empty tank: shell, bottom, roof and accessories, at the middle of "
            "the shell. The members' self weight is in the dead load case already."
        )
        self._wind_on = QCheckBox("Create the wind load cases")
        self._wind_on.setChecked(True)
        self._speed = number_field(45.0, minimum=1.0, maximum=200.0, step=1.0, suffix="m/s")
        self._speed.setToolTip("Sec. 3.1.6.1: basic wind speed V of ASCE 7 (3-s gust at 10 m).")
        self._exposure = QComboBox()
        for key in d100.EXPOSURES:
            self._exposure.addItem(key, userData=key)
        self._exposure.setToolTip("Sec. 3.1.6.2: exposure C, or D near open water.")
        self._kzt = number_field(1.0, minimum=0.01, maximum=10.0, step=0.05)
        self._kzt.setToolTip("Sec. 3.1.6.3: topographic factor Kzt, 1 unless specified.")
        self._surface = QComboBox()
        for label, _key in SURFACES:
            self._surface.addItem(tr(label))
        self._surface.setToolTip("Table 3: the surface of the tank's cylindrical shell.")
        self._seismic_on = QCheckBox("Create the earthquake load cases")
        self._seismic_on.setChecked(True)
        self._ss = number_field(1.0, minimum=0.0, maximum=5.0, step=0.05, suffix="g")
        self._ss.setToolTip("Sec. 13.2.2: mapped MCER acceleration Ss at 0.2 s, site class B.")
        self._s1 = number_field(0.4, minimum=0.0, maximum=5.0, step=0.05, suffix="g")
        self._s1.setToolTip("Sec. 13.2.2: mapped MCER acceleration S1 at 1 s, site class B.")
        self._site = QComboBox()
        for key in ("A", "B", "C", "D", "E"):
            self._site.addItem(key, userData=key)
        self._site.setCurrentIndex(3)
        self._site.setToolTip("Sec. 13.2.3: site class; D when the soil is not known.")
        self._risk = QComboBox()
        for category, roman in ((2, "II"), (3, "III"), (4, "IV")):
            self._risk.addItem(roman, userData=category)
        self._risk.setCurrentIndex(2)
        self._risk.setToolTip(
            "Sec. 3.1.1: risk category, IV unless specified (Table 21: IE 1.0, 1.25, 1.5)."
        )
        self._tl = number_field(8.0, minimum=0.5, maximum=20.0, step=1.0, suffix="s")
        self._tl.setToolTip("Long-period transition TL of ASCE 7.")
        self._period = number_field(0.0, minimum=0.0, maximum=10.0, step=0.1, suffix="s")
        self._period.setToolTip(
            "Natural period Ti of the full tank (Sec. 13.3.1). 0 takes the plateau SDS: "
            "run a modal case and enter the period to use the spectrum."
        )
        form.addRow("Empty tank weight:", self._tank_weight)
        form.addRow(self._wind_on)
        form.addRow("Wind speed:", self._speed)
        form.addRow("Exposure:", self._exposure)
        form.addRow("Topographic factor Kzt:", self._kzt)
        form.addRow("Tank surface:", self._surface)
        form.addRow(self._seismic_on)
        form.addRow("Ss:", self._ss)
        form.addRow("S1:", self._s1)
        form.addRow("Site class:", self._site)
        form.addRow("Risk category:", self._risk)
        form.addRow("TL:", self._tl)
        form.addRow("Period Ti:", self._period)
        self._loads_summary = QLabel()
        form.addRow(closing_note(self._loads_summary))
        for field in (
            self._tank_weight,
            self._speed,
            self._kzt,
            self._ss,
            self._s1,
            self._tl,
            self._period,
        ):
            field.valueChanged.connect(self._refresh_plan)
        for combo in (self._exposure, self._surface, self._site, self._risk):
            combo.currentIndexChanged.connect(self._refresh_plan)
        for box in (self._wind_on, self._seismic_on):
            box.toggled.connect(self._on_toggles)
        self._page_loads = page

    # ── behaviour ───────────────────────────────────────────────────
    @staticmethod
    def _default_text(key: str) -> str:
        if key == "rods":
            return tr("Create a round bar")
        return tr("Create {name}").format(name=DEFAULT_TANK_SHAPES[key])

    def set_sections(self, sections: list[Any]) -> None:
        """Offer ``sections`` in the combo boxes, keeping what each one shows."""
        self._sections = sections
        for key, combo in self._section_combos.items():
            fill_section_combo(combo, self._default_text(key), sections)

    def _on_toggles(self, *_args: object) -> None:
        for widget in (self._speed, self._exposure, self._kzt, self._surface):
            widget.setEnabled(self._wind_on.isChecked())
        for widget in (self._ss, self._s1, self._site, self._risk, self._tl, self._period):
            widget.setEnabled(self._seismic_on.isChecked())
        self._refresh_plan()

    def _refresh(self, *_args: object) -> None:
        try:
            spec = self.spec()
            tank = build_elevated_tank(spec, dict.fromkeys(TANK_GROUP_COLOURS, 1))
        except TankError as exc:
            self._error = str(exc)
            self._geometry_summary.setText(check_text(self._error))
            self._preview.set_tank(None, (0.0, 0.0, 0.0))
        else:
            self._error = ""
            self._preview.set_tank(tank, spec.origin)
            self._geometry_summary.setText(
                tr(
                    "<b>{volume} m³</b> of water, the tank bottom <b>{height} {unit}</b> "
                    "above the foundation: {nodes} joints, {elements} members."
                ).format(
                    volume=format_number(spec.capacity(self._metres)),
                    height=format_number(spec.height),
                    unit=self._unit,
                    nodes=len(tank.nodes),
                    elements=len(tank.elements),
                )
            )
        self._page_geometry.completeChanged.emit()
        self._refresh_plan()

    def _refresh_plan(self, *_args: object) -> None:
        """Plan the tank as the fields stand, when the last page is the one in sight."""
        if not hasattr(self, "_page_loads"):
            return
        self._plan_error = ""
        text = ""
        if self._planner is not None and not self._error and self.currentPage() is self._page_loads:
            try:
                plan = self._planner(
                    self.spec(), self.section_choice(), self.rod_diameter(), self.loads()
                )
            except ValueError as exc:
                self._plan_error = str(exc)
                text = cannot_text("Cannot create the tank:", self._plan_error)
            else:
                text = self._plan_summary(plan)
        self._loads_summary.setText(text)
        self._page_loads.completeChanged.emit()

    def _plan_summary(self, plan: ElevatedTankPlan) -> str:
        model = plan.model
        summary = plan.summary
        lines = [
            tr(
                "<b>{nodes}</b> joints, <b>{elements}</b> members, <b>{cases}</b> new load "
                "cases and <b>{combinations}</b> combinations."
            ).format(
                nodes=len(model.nodes),
                elements=len(model.elements),
                cases=len(model.cases),
                combinations=len(model.combinations),
            ),
            tr("Water: {weight} kN.").format(weight=format_number(summary.water_weight)),
        ]
        if summary.wind_base_shear:
            lines.append(
                tr("Wind base shear: {shear} kN.").format(
                    shear=format_number(max(summary.wind_base_shear.values()))
                )
            )
        if summary.ai:
            lines.append(
                tr("Earthquake: Ai = {ai} g on {weight} kN, base shear {shear} kN.").format(
                    ai=format_number(summary.ai),
                    weight=format_number(summary.seismic_weight),
                    shear=format_number(summary.ai * summary.seismic_weight),
                )
            )
        return "<br>".join(lines)

    # ── results ─────────────────────────────────────────────────────
    def spec(self) -> ElevatedTankSpec:
        """The tank the fields describe (checked when it is built)."""
        return ElevatedTankSpec(
            columns=self._columns.value(),
            base_radius=self._base_radius.value(),
            top_radius=self._top_radius.value(),
            height=self._height.value(),
            panels=self._panels.value(),
            tank_diameter=self._diameter.value(),
            tank_height=self._tank_height.value(),
            water_depth=self._depth.value(),
            fixed_base=self._fixed.isChecked(),
        )

    def section_choice(self) -> dict[str, int | None]:
        """Section id per member kind; None means "create the default one"."""
        return {key: chosen_section(combo) for key, combo in self._section_combos.items()}

    def rod_diameter(self) -> float:
        """Diameter of the rods to create, m."""
        return self._rod_diameter.value() / 1000.0

    def loads(self) -> TankLoads:
        """The weight of the empty tank, the wind and the earthquake."""
        wind = None
        if self._wind_on.isChecked():
            wind = TankWind(
                speed=self._speed.value(),
                exposure=str(self._exposure.currentData()),
                kzt=self._kzt.value(),
                surface=SURFACES[self._surface.currentIndex()][1],
            )
        seismic = None
        if self._seismic_on.isChecked():
            period = self._period.value()
            seismic = TankSeismic(
                ss=self._ss.value(),
                s1=self._s1.value(),
                site_class=str(self._site.currentData()),
                risk_category=int(self._risk.currentData()),
                tl=self._tl.value(),
                period=period if period > 0.0 else None,
            )
        return TankLoads(tank_weight=self._tank_weight.value(), wind=wind, seismic=seismic)


__all__ = ["ElevatedTankWizard", "TankPreview"]
