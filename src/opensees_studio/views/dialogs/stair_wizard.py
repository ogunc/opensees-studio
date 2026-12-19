"""Stair wizard: a steel stair, straight or with a landing, from a few numbers.

Three pages: the layout and the steps, the sections of each kind of member,
and the loads with the design code. A wireframe preview on the side follows
every field.

Everything it builds comes from :mod:`opensees_studio.core.stairs`; the wizard
is fields, the preview and their translation into a
:class:`~opensees_studio.core.stairs.StairSpec`, a section choice and a
:class:`~opensees_studio.core.stairs.StairLoads`. The caller plans and inserts
the result (``commands.generated``), so cancelling leaves nothing behind. Given
a ``planner``, the last page plans the stair as the fields stand and shows what
the project would gain, or why it cannot be built.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QLabel, QSpinBox, QWidget

from opensees_studio.core.code_combinations import CODES
from opensees_studio.core.design.footfall import BARE_STAIR_DAMPING
from opensees_studio.core.number_format import format_number
from opensees_studio.core.stairs import (
    DEFAULT_FINISH_KPA,
    DEFAULT_STAIR_SHAPES,
    LANDING_SUPPORTS,
    STAIR_BASES,
    STAIR_CODES,
    STAIR_KINDS,
    STAIR_MEMBERS,
    Stair,
    StairError,
    StairLoads,
    StairPlan,
    StairSpec,
    build_stair,
    stair_live_load,
)
from opensees_studio.core.stairs.plan import STAIR_GROUP_COLOURS
from opensees_studio.core.units import UnitSystem
from opensees_studio.core.warehouse import pressure_from_kpa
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

#: What plans the stair the fields describe: ``(spec, sections, loads)``.
Planner = Callable[[StairSpec, Mapping[str, int | None], StairLoads], StairPlan]

#: Labels of :data:`opensees_studio.core.stairs.STAIR_MEMBERS`.
SECTION_LABELS: dict[str, str] = {
    "stringer": "Stringers",
    "tread": "Treads",
    "landing": "Landing beams",
    "post": "Landing posts",
}


class StairPreview(WireframePreview):
    """An isometric wireframe of the stair: stringers, treads, landing and posts."""

    def set_stair(self, stair: Stair | None) -> None:
        """Draw ``stair``; None clears the preview."""
        if stair is None:
            self.clear()
            return
        self.set_members(
            stair.nodes,
            stair.elements,
            stair.members,
            STAIR_GROUP_COLOURS,
            origin=stair.spec.origin,
        )


class StairWizard(ParametricWizard):
    """Collects a stair's layout, steps, sections, loads and design code."""

    def __init__(
        self,
        sections: list[Any],
        *,
        units: UnitSystem = UnitSystem.SI_M_N,
        planner: Planner | None = None,
        define_sections: DefineSections | None = None,
        parent: QWidget | None = None,
    ) -> None:
        preview = StairPreview()
        super().__init__(
            title="Stair Wizard", topic="define.stair", units=units, preview=preview, parent=parent
        )
        self._preview = preview
        self._sections = sections
        self._define_sections = define_sections
        self._planner = planner
        self._error = ""
        self._plan_error = ""
        self._build_geometry_page()
        self._build_sections_page()
        self._build_loads_page()
        self.add_pages((self._page_geometry, self._page_sections, self._page_loads))
        self._on_code_changed()
        self._refresh()
        self.currentIdChanged.connect(lambda _id: self._refresh_plan())
        self.resize(860, 640)

    # ── pages ───────────────────────────────────────────────────────
    def _build_geometry_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._error
        page.setTitle("Layout and steps")
        page.setSubTitle("How high the stair climbs, in how many steps, and how it turns.")
        form = QFormLayout(page)
        self._kind = QComboBox()
        for key, label in STAIR_KINDS.items():
            self._kind.addItem(tr(label), userData=key)
        self._height = self.length_field(3.0)
        self._height.setToolTip("Floor to floor: the height the stair climbs.")
        self._risers = QSpinBox()
        self._risers.setRange(2, 200)
        self._risers.setValue(18)
        self._risers.setToolTip(
            "Number of risers from floor to floor. A stair with a landing splits them "
            "between its two flights, the larger half below."
        )
        self._going = self.length_field(0.28)
        self._going.setToolTip("Depth of one tread in plan, nosing to nosing.")
        self._width = self.length_field(1.2)
        self._width.setToolTip("Distance between the two stringers of a flight.")
        self._landing_length = self.length_field(1.3)
        self._landing_length.setToolTip(
            "Depth of the landing along the flights (a U stair). An L landing is a square "
            "as wide as the flights."
        )
        self._well = self.length_field(0.1)
        self._well.setToolTip("Gap between the two flights of a U stair, in plan.")
        self._base = QComboBox()
        for key, label in STAIR_BASES.items():
            self._base.addItem(tr(label), userData=key)
        self._base.setToolTip(
            "How the foot of the first flight is held. Pinned and sliding keep the "
            "stringer from twisting; sliding lets it move along the flight. The top of the "
            "last flight is pinned to the floor above."
        )
        self._landing_support = QComboBox()
        for key, label in LANDING_SUPPORTS.items():
            self._landing_support.addItem(tr(label), userData=key)
        self._landing_support.setToolTip(
            "Four posts from the corners of the landing to the ground (pinned bases), or "
            "pins at the two outer corners of the landing to the building."
        )
        form.addRow("Stair layout:", self._kind)
        form.addRow("Floor to floor height:", self._height)
        form.addRow("Risers:", self._risers)
        form.addRow("Tread depth (going):", self._going)
        form.addRow("Flight width:", self._width)
        form.addRow("Landing depth:", self._landing_length)
        form.addRow("Well between flights:", self._well)
        form.addRow("Foot of the stair:", self._base)
        form.addRow("Landing support:", self._landing_support)
        self._geometry_summary = QLabel()
        self._geometry_summary.setWordWrap(True)
        form.addRow(closing_note(self._geometry_summary))
        self._geometry_form = form
        for field in (self._height, self._going, self._width, self._landing_length, self._well):
            field.valueChanged.connect(self._refresh)
        self._risers.valueChanged.connect(self._refresh)
        for combo in (self._kind, self._base, self._landing_support):
            combo.currentIndexChanged.connect(self._refresh)
        self._page_geometry = page

    def _build_sections_page(self) -> None:
        page = CompletablePage()
        page.setTitle("Sections")
        page.setSubTitle("One section for each kind of member.")
        form = QFormLayout(page)
        self._section_combos: dict[str, QComboBox] = {}
        for key in STAIR_MEMBERS:
            combo = new_section_combo(self._default_text(key), self._sections)
            combo.currentIndexChanged.connect(self._refresh_plan)
            self._section_combos[key] = combo
            form.addRow(tr(SECTION_LABELS[key]) + ":", combo)
        button = define_sections_button(self, self._define_sections, self.set_sections)
        if button is not None:
            form.addRow(button)
        note = QLabel(
            "<i>The sections that do not exist yet are created with the stair, as the same "
            "undoable step, from the AISC library. They are a starting point, not a design: "
            "run the steel check after the analysis.</i>"
        )
        form.addRow(closing_note(note))
        self._page_sections = page

    def _build_loads_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._plan_error
        page.setTitle("Loads and design code")
        page.setSubTitle("What the treads and the landing carry, and the code that combines it.")
        form = QFormLayout(page)
        self._code = QComboBox()
        for key in STAIR_CODES:
            self._code.addItem(CODES[key].label, userData=key)
        self._dwelling = QCheckBox("Stair inside a one- or two-family dwelling")
        self._dwelling.setToolTip(
            "ASCE 7-22 Table 4.3-1 takes 40 psf (1.92 kPa) on the stairs of one- and "
            "two-family dwellings; RNC-07 and NSCM have one value for every stair."
        )
        self._finish = self.pressure_field(DEFAULT_FINISH_KPA)
        self._finish.setToolTip(
            "Grating or checker plate, its fixings and any finish, per area of plan. The "
            "self weight of the members is already in the dead load case."
        )
        self._live = self.pressure_field(0.0)
        self._live.setToolTip(
            "Live load per area of plan: ASCE 7-22 Table 4.3-1 (100 psf, 4.79 kPa), "
            "RNC-07 Table 1 and NSCM Table 7.1.1 (500 kg/m²). It follows the code; change it "
            "for a heavier use."
        )
        self._damping = number_field(BARE_STAIR_DAMPING, minimum=0.001, maximum=0.2, step=0.005)
        self._damping.setToolTip(
            "Damping ratio β for the walking vibration check of a straight stair (AISC "
            "Design Guide 11, 4.3): 0.01 for a bare stair, 0.03 to 0.04 with a drywall "
            "soffit and treads, risers and guardrails with frictional interfaces."
        )
        form.addRow("Design code:", self._code)
        form.addRow(self._dwelling)
        form.addRow("Finish dead load:", self._finish)
        form.addRow("Live load:", self._live)
        form.addRow("Damping for walking vibration:", self._damping)
        self._loads_summary = QLabel()
        self._loads_summary.setWordWrap(True)
        form.addRow(closing_note(self._loads_summary))
        self._code.currentIndexChanged.connect(self._on_code_changed)
        self._dwelling.toggled.connect(self._on_code_changed)
        for field in (self._finish, self._live, self._damping):
            field.valueChanged.connect(self._refresh_plan)
        self._page_loads = page

    # ── behaviour ───────────────────────────────────────────────────
    @staticmethod
    def _default_text(key: str) -> str:
        return tr("Create {name}").format(name=DEFAULT_STAIR_SHAPES[key])

    def set_sections(self, sections: list[Any]) -> None:
        """Offer ``sections`` in the combo boxes, keeping what each one shows."""
        self._sections = sections
        for key, combo in self._section_combos.items():
            fill_section_combo(combo, self._default_text(key), sections)

    def _on_code_changed(self, *_args: object) -> None:
        live = stair_live_load(str(self._code.currentData()), dwelling=self._dwelling.isChecked())
        self._live.blockSignals(True)
        self._live.setValue(pressure_from_kpa(live, self._units))
        self._live.blockSignals(False)
        self._refresh_plan()

    def _refresh(self, *_args: object) -> None:
        kind = self._kind.currentData()
        self._geometry_form.setRowVisible(self._landing_length, kind == "u")
        self._geometry_form.setRowVisible(self._well, kind == "u")
        self._geometry_form.setRowVisible(self._landing_support, kind != "straight")
        try:
            spec = self.spec()
            stair = build_stair(spec, dict.fromkeys(STAIR_MEMBERS, 1))
        except StairError as exc:
            self._error = str(exc)
            self._geometry_summary.setText(check_text(self._error))
            self._preview.set_stair(None)
        else:
            self._error = ""
            self._preview.set_stair(stair)
            self._geometry_summary.setText(
                tr(
                    "Riser <b>{rise} {unit}</b>, tread <b>{going} {unit}</b>: "
                    "2 × riser + tread = <b>{step} {unit}</b>. {nodes} joints, "
                    "{elements} members."
                ).format(
                    rise=format_number(spec.rise),
                    going=format_number(spec.going),
                    step=format_number(2.0 * spec.rise + spec.going),
                    unit=self._unit,
                    nodes=len(stair.nodes),
                    elements=len(stair.elements),
                )
            )
        self._page_geometry.completeChanged.emit()
        self._refresh_plan()

    def _refresh_plan(self, *_args: object) -> None:
        """Plan the stair as the fields stand, when the last page is the one in sight."""
        if not hasattr(self, "_page_loads"):
            return
        self._plan_error = ""
        text = ""
        if self._planner is not None and not self._error and self.currentPage() is self._page_loads:
            try:
                plan = self._planner(self.spec(), self.section_choice(), self.loads())
            except ValueError as exc:
                self._plan_error = str(exc)
                text = cannot_text("Cannot create the stair:", self._plan_error)
            else:
                text = self._plan_summary(plan)
        self._loads_summary.setText(text)
        self._page_loads.completeChanged.emit()

    def _plan_summary(self, plan: StairPlan) -> str:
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
        vib = plan.vibration
        if vib is not None:
            text += "<br>" + tr(
                "Walking vibration (DG11): vertical <b>{fv} Hz</b>, lateral <b>{fl} Hz</b>, "
                "normal descent <b>{normal} %g</b>, rapid descent <b>{rapid} %g</b>."
            ).format(
                fv=format_number(vib.vertical_hz),
                fl=format_number(vib.lateral_hz),
                normal=format_number(100 * vib.normal),
                rapid=format_number(100 * vib.rapid),
            )
            if vib.failures():
                text += " " + tr("<b>Does not pass</b>: see the log after Finish.")
        return text

    # ── results ─────────────────────────────────────────────────────
    def spec(self) -> StairSpec:
        """The stair the fields describe.

        Raises:
            StairError: if they do not describe one.
        """
        kind = str(self._kind.currentData())
        return StairSpec(
            height=self._height.value(),
            width=self._width.value(),
            risers=self._risers.value(),
            going=self._going.value(),
            kind=kind,
            landing_length=self._landing_length.value() if kind == "u" else 0.0,
            well=self._well.value() if kind == "u" else 0.0,
            base=str(self._base.currentData()),
            landing_support=str(self._landing_support.currentData()),
        )

    def section_choice(self) -> dict[str, int | None]:
        """Section id per member kind; None means "create the default one"."""
        return {key: chosen_section(combo) for key, combo in self._section_combos.items()}

    def loads(self) -> StairLoads:
        """The finishes, the live load and the code, in kPa."""
        per_kpa = pressure_from_kpa(1.0, self._units)
        return StairLoads(
            code=str(self._code.currentData()),
            finish=self._finish.value() / per_kpa,
            live=self._live.value() / per_kpa,
            dwelling=self._dwelling.isChecked(),
            damping=self._damping.value(),
        )


__all__ = ["StairPreview", "StairWizard"]
