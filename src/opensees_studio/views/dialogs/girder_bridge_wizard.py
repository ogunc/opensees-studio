"""Girder Bridge Wizard: steel I-girders with a composite deck (AASHTO LRFD 9th ed.).

Two pages: the girders (spans, how many, spacing, overhangs, barriers,
cross-frames and the section) and the deck with its permanent loads. Everything
it builds comes from :mod:`opensees_studio.core.bridges.girder`; the caller
plans and inserts the result. Given a ``planner``, the last page plans the
bridge as the fields stand.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtWidgets import QFormLayout, QLabel, QSpinBox, QWidget

from opensees_studio.core.bridges import aashto_lrfd as lrfd
from opensees_studio.core.bridges.girder import (
    DEFAULT_GIRDER_SHAPE,
    GIRDER_GROUP_COLOURS,
    GirderBridgeLoads,
    GirderBridgePlan,
    GirderBridgeSpec,
    build_girders,
)
from opensees_studio.core.bridges.truss import BridgeError
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.views.dialogs.bridge_wizard import BridgePreview
from opensees_studio.views.dialogs.parametric_wizard import (
    CompletablePage,
    ParametricWizard,
    cannot_text,
    check_text,
    closing_note,
    number_field,
)
from opensees_studio.views.dialogs.wizard_sections import (
    DefineSections,
    chosen_section,
    define_sections_button,
    fill_section_combo,
    new_section_combo,
)
from opensees_studio.views.i18n import tr

Planner = Callable[[GirderBridgeSpec, int | None, GirderBridgeLoads], GirderBridgePlan]

_DEFAULTS = GirderBridgeLoads()


class GirderBridgeWizard(ParametricWizard):
    """Collects a girder bridge's geometry, girder section, deck and loads."""

    def __init__(
        self,
        sections: list[Any],
        *,
        units: UnitSystem = UnitSystem.SI_M_N,
        planner: Planner | None = None,
        define_sections: DefineSections | None = None,
        parent: QWidget | None = None,
    ) -> None:
        preview = BridgePreview()
        super().__init__(
            title="Girder Bridge Wizard",
            topic="define.girder_bridge",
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
        self._build_girders_page()
        self._build_deck_page()
        self.add_pages((self._page_girders, self._page_deck))
        self._refresh()
        self.currentIdChanged.connect(lambda _id: self._refresh_plan())
        self.resize(900, 680)

    # ── pages ───────────────────────────────────────────────────────
    def _build_girders_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._error
        page.setTitle("Girders")
        page.setSubTitle(
            "Continuous steel girders, equally spaced, on bearings at the abutments and piers."
        )
        form = QFormLayout(page)
        default = GirderBridgeSpec()
        to_project = 1.0 / self._metres
        self._spans = QSpinBox()
        self._spans.setRange(1, 8)
        self._spans.setValue(len(default.spans))
        self._spans.setToolTip("Equal continuous spans.")
        self._span = self.length_field(default.spans[0] * to_project)
        self._span.setToolTip("From bearing to bearing.")
        self._girders = QSpinBox()
        self._girders.setRange(4, 20)
        self._girders.setValue(default.girders)
        self._girders.setToolTip(
            "Four or more: the distribution factors of AASHTO LRFD 4.6.2.2 need them."
        )
        self._spacing = self.length_field(default.spacing * to_project)
        self._overhang = self.length_field(default.overhang * to_project)
        self._overhang.setToolTip("From the centre of an exterior girder to the edge of the deck.")
        self._barrier = self.length_field(default.barrier_width * to_project)
        self._barrier.setToolTip("Width of each barrier: the roadway ends at its inside face.")
        self._bays = QSpinBox()
        self._bays.setRange(1, 40)
        self._bays.setValue(default.cross_frames)
        self._bays.setToolTip(
            "Cross-frame bays in each span: their spacing is the unbraced length of the "
            "bottom flange."
        )
        self._section = new_section_combo(
            tr("Create {name}").format(name=DEFAULT_GIRDER_SHAPE), self._sections
        )
        self._section.currentIndexChanged.connect(self._refresh_plan)
        form.addRow("Spans:", self._spans)
        form.addRow("Span length:", self._span)
        form.addRow("Girders:", self._girders)
        form.addRow("Girder spacing:", self._spacing)
        form.addRow("Deck overhang:", self._overhang)
        form.addRow("Barrier width:", self._barrier)
        form.addRow("Cross-frame bays per span:", self._bays)
        form.addRow("Girder section:", self._section)
        button = define_sections_button(self, self._define_sections, self.set_sections)
        if button is not None:
            form.addRow(button)
        self._geometry_summary = QLabel()
        self._geometry_summary.setWordWrap(True)
        form.addRow(self._geometry_summary)
        for field in (self._span, self._spacing, self._overhang, self._barrier):
            field.valueChanged.connect(self._refresh)
        for spin in (self._spans, self._girders, self._bays):
            spin.valueChanged.connect(self._refresh)
        self._page_girders = page

    def _build_deck_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._plan_error
        page.setTitle("Deck and permanent loads")
        page.setSubTitle("The concrete deck the girders act with, DC1, DC2 and DW.")
        form = QFormLayout(page)
        d = _DEFAULTS
        self._deck = number_field(
            d.deck_thickness * 1000.0, minimum=50.0, maximum=600.0, step=1.0, suffix="mm"
        )
        self._deck.setToolTip("Total thickness, with the integral wearing surface.")
        self._wearing = number_field(
            d.integral_wearing * 1000.0, minimum=0.0, maximum=50.0, step=1.0, suffix="mm"
        )
        self._wearing.setToolTip("Sacrificial top of the deck: weight, not section.")
        self._haunch = number_field(
            d.haunch * 1000.0, minimum=0.0, maximum=300.0, step=1.0, suffix="mm"
        )
        self._haunch.setToolTip("From the bottom of the top flange to the bottom of the deck.")
        self._gamma = number_field(
            d.concrete_unit_weight / 1000.0, minimum=1.0, maximum=40.0, step=0.1, suffix="kN/m³"
        )
        self._gamma.setToolTip("Table 3.5.1-1: 0.145 kcf (22.78 kN/m³); add the bars if wanted.")
        self._fc = number_field(d.fc / 1e6, minimum=10.0, maximum=100.0, step=0.5, suffix="MPa")
        self._n = number_field(d.modular_ratio, minimum=1.0, maximum=20.0, step=1.0)
        self._n.setToolTip("Es/Ec for the short-term section; the long-term one takes 3n.")
        self._forms = number_field(
            d.forms / 1000.0, minimum=0.0, maximum=5.0, step=0.01, suffix="kPa"
        )
        self._forms.setToolTip("Stay-in-place forms between the flanges (DC1).")
        self._details = number_field(d.details, minimum=0.0, maximum=20.0, step=0.01, suffix="kN/m")
        self._details.setToolTip("Cross-frames, stiffeners and details per girder (DC1).")
        self._barrier_weight = number_field(
            d.barrier_weight, minimum=0.0, maximum=50.0, step=0.1, suffix="kN/m"
        )
        self._barrier_weight.setToolTip("Each barrier (DC2), shared equally by the girders.")
        self._fws = number_field(
            d.future_wearing / 1000.0, minimum=0.0, maximum=10.0, step=0.01, suffix="kPa"
        )
        self._fws.setToolTip("Future wearing surface over the roadway (DW).")
        self._rebar = number_field(
            d.rebar_ratio * 100.0, minimum=0.0, maximum=5.0, step=0.1, suffix="%"
        )
        self._rebar.setToolTip(
            "Longitudinal bars over the structural deck area, two thirds on top "
            "(6.10.1.7 asks for at least 1 %)."
        )
        self._top_depth = number_field(
            d.rebar_top_depth * 1000.0, minimum=0.0, maximum=600.0, step=1.0, suffix="mm"
        )
        self._bottom_depth = number_field(
            d.rebar_bottom_depth * 1000.0, minimum=0.0, maximum=600.0, step=1.0, suffix="mm"
        )
        for field in (self._top_depth, self._bottom_depth):
            field.setToolTip("From the top of the structural deck to the centre of the layer.")
        self._rebar_fy = number_field(
            d.rebar_fy / 1e6, minimum=200.0, maximum=700.0, step=1.0, suffix="MPa"
        )
        self._stations = QSpinBox()
        self._stations.setRange(1, 50)
        self._stations.setValue(d.stations)
        self._stations.setToolTip("Stops of the unit load in each cross-frame bay.")
        form.addRow("Deck thickness:", self._deck)
        form.addRow("Integral wearing surface:", self._wearing)
        form.addRow("Haunch:", self._haunch)
        form.addRow("Concrete unit weight:", self._gamma)
        form.addRow("Concrete f'c:", self._fc)
        form.addRow("Modular ratio n:", self._n)
        form.addRow("Stay-in-place forms:", self._forms)
        form.addRow("Cross-frames and details:", self._details)
        form.addRow("Barrier weight:", self._barrier_weight)
        form.addRow("Future wearing surface:", self._fws)
        form.addRow("Longitudinal bars:", self._rebar)
        form.addRow("Top layer depth:", self._top_depth)
        form.addRow("Bottom layer depth:", self._bottom_depth)
        form.addRow("Bars fy:", self._rebar_fy)
        form.addRow("Influence line stops per bay:", self._stations)
        self._loads_summary = QLabel()
        form.addRow(closing_note(self._loads_summary))
        for field in (
            self._deck,
            self._wearing,
            self._haunch,
            self._gamma,
            self._fc,
            self._n,
            self._forms,
            self._details,
            self._barrier_weight,
            self._fws,
            self._rebar,
            self._top_depth,
            self._bottom_depth,
            self._rebar_fy,
        ):
            field.valueChanged.connect(self._refresh_plan)
        self._stations.valueChanged.connect(self._refresh_plan)
        self._page_deck = page

    # ── behaviour ───────────────────────────────────────────────────
    def set_sections(self, sections: list[Any]) -> None:
        self._sections = sections
        fill_section_combo(
            self._section, tr("Create {name}").format(name=DEFAULT_GIRDER_SHAPE), sections
        )

    def _refresh(self, *_args: object) -> None:
        try:
            spec = self.spec()
            girders = build_girders(spec, 1)
        except BridgeError as exc:
            self._error = str(exc)
            self._geometry_summary.setText(check_text(self._error))
            self._preview.clear()
        else:
            self._error = ""
            self._preview.set_members(
                girders.nodes,
                girders.elements,
                girders.members,
                GIRDER_GROUP_COLOURS,
                origin=spec.origin,
            )
            try:
                lanes, _ = lrfd.design_lanes(spec.roadway * self._metres)
            except lrfd.AashtoError:
                lanes = 0
            self._geometry_summary.setText(
                tr(
                    "Deck <b>{width} {unit}</b>, roadway <b>{roadway} {unit}</b> "
                    "({lanes} design lanes); cross-frames every <b>{bay} {unit}</b>."
                ).format(
                    width=format_number(spec.width),
                    roadway=format_number(spec.roadway),
                    lanes=lanes,
                    bay=format_number(spec.spans[0] / spec.cross_frames),
                    unit=self._unit,
                )
            )
        self._page_girders.completeChanged.emit()
        self._refresh_plan()

    def _refresh_plan(self, *_args: object) -> None:
        if not hasattr(self, "_page_deck"):
            return
        self._plan_error = ""
        text = ""
        if self._planner is not None and not self._error and self.currentPage() is self._page_deck:
            try:
                plan = self._planner(self.spec(), self.section_choice(), self.loads())
            except ValueError as exc:
                self._plan_error = str(exc)
                text = cannot_text("Cannot create the bridge:", self._plan_error)
            else:
                model, summary = plan.model, plan.summary
                text = "<br>".join(
                    (
                        tr(
                            "<b>{nodes}</b> joints, <b>{elements}</b> members, <b>{cases}</b> "
                            "new load cases and <b>{combinations}</b> combinations."
                        ).format(
                            nodes=len(model.nodes),
                            elements=len(model.elements),
                            cases=len(model.cases),
                            combinations=len(model.combinations),
                        ),
                        tr(
                            "Per girder: DC1 {dc1} kN/m plus the steel, DC2 {dc2} kN/m, "
                            "DW {dw} kN/m."
                        ).format(
                            dc1=format_number(summary.dc1),
                            dc2=format_number(summary.dc2),
                            dw=format_number(summary.dw),
                        ),
                    )
                )
        self._loads_summary.setText(text)
        self._page_deck.completeChanged.emit()

    # ── results ─────────────────────────────────────────────────────
    def spec(self) -> GirderBridgeSpec:
        return GirderBridgeSpec(
            spans=(self._span.value(),) * self._spans.value(),
            girders=self._girders.value(),
            spacing=self._spacing.value(),
            overhang=self._overhang.value(),
            barrier_width=self._barrier.value(),
            cross_frames=self._bays.value(),
        )

    def section_choice(self) -> int | None:
        return chosen_section(self._section)

    def loads(self) -> GirderBridgeLoads:
        return GirderBridgeLoads(
            deck_thickness=self._deck.value() / 1000.0,
            integral_wearing=self._wearing.value() / 1000.0,
            haunch=self._haunch.value() / 1000.0,
            concrete_unit_weight=self._gamma.value() * 1000.0,
            fc=self._fc.value() * 1e6,
            modular_ratio=self._n.value(),
            forms=self._forms.value() * 1000.0,
            details=self._details.value(),
            barrier_weight=self._barrier_weight.value(),
            future_wearing=self._fws.value() * 1000.0,
            rebar_ratio=self._rebar.value() / 100.0,
            rebar_top_depth=self._top_depth.value() / 1000.0,
            rebar_bottom_depth=self._bottom_depth.value() / 1000.0,
            rebar_fy=self._rebar_fy.value() * 1e6,
            stations=self._stations.value(),
        )


__all__ = ["GirderBridgeWizard"]
