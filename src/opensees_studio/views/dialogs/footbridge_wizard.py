"""Pedestrian Bridge Wizard: a steel half-through truss (AASHTO Guide Specifications, 2009).

Three pages: the truss and the deck, the sections of every kind of member,
and the loads (the deck, the railings, the 90 psf pedestrian load and the
wind of Art. 3.4). Everything it builds comes from
:mod:`opensees_studio.core.bridges.footbridge`; the caller plans and inserts
the result. Given a ``planner``, the last page plans the bridge as the fields
stand.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QLabel, QSpinBox, QWidget

from opensees_studio.core.bridges import pedestrian as ped
from opensees_studio.core.bridges.footbridge import (
    DEFAULT_FOOTBRIDGE_SHAPES,
    FootbridgeLoads,
    FootbridgePlan,
    FootbridgeWind,
    footbridge_spec,
)
from opensees_studio.core.bridges.truss import (
    BRIDGE_GROUPS,
    BridgeError,
    TrussBridgeSpec,
    build_truss_bridge,
)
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

Planner = Callable[[TrussBridgeSpec, Mapping[str, int | None], FootbridgeLoads], FootbridgePlan]

_KPA_PER_PSF = ped.PSF / 1000.0


class FootbridgeWizard(ParametricWizard):
    """Collects a pedestrian pony truss's geometry, sections and loads."""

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
            title="Pedestrian Bridge Wizard",
            topic="define.footbridge",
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
        self.resize(900, 680)

    # ── pages ───────────────────────────────────────────────────────
    def _build_geometry_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._error
        page.setTitle("Truss and deck")
        page.setSubTitle(
            "A half-through Pratt truss with vertical end posts: U-frames hold the top chords."
        )
        form = QFormLayout(page)
        default = footbridge_spec()
        to_project = 1.0 / self._metres
        self._span = self.length_field(default.span * to_project)
        self._span.setToolTip("From bearing to bearing; a simple span.")
        self._panels = QSpinBox()
        self._panels.setRange(4, 40)
        self._panels.setValue(default.panels)
        self._panels.setToolTip(
            "Equal panels: a vertical and a floor beam at every panel point (Table 7.1.2-1 "
            "covers 4 to 16)."
        )
        self._depth = self.length_field(default.depth * to_project)
        self._depth.setToolTip("Between the working lines of the chords.")
        self._width = self.length_field(default.width * to_project)
        self._width.setToolTip("Between the centre lines of the two trusses.")
        self._deck = self.length_field(default.roadway * to_project)
        self._deck.setToolTip(
            "Clear deck width, centred: it carries the 90 psf and names the maintenance "
            "vehicle of Table 3.2-1 (H5 from 7 to 10 ft, H10 over 10 ft)."
        )
        self._stringers = QSpinBox()
        self._stringers.setRange(2, 12)
        self._stringers.setValue(default.stringers)
        self._stringers.setToolTip("Lines of stringers, equally spaced over the deck.")
        form.addRow("Span:", self._span)
        form.addRow("Panels:", self._panels)
        form.addRow("Truss depth:", self._depth)
        form.addRow("Width between trusses:", self._width)
        form.addRow("Clear deck width:", self._deck)
        form.addRow("Stringer lines:", self._stringers)
        self._tubes = QComboBox()
        self._tubes.addItem(tr("Wider side across the bridge (Guide example)"), "across")
        self._tubes.addItem(tr("Depth in the truss plane"), "in_plane")
        self._tubes.setToolTip(
            "How the chords, posts, verticals and diagonals stand. The Guide's Design "
            "Example turns its tubes so the wider side runs across: the verticals bend "
            "about their strong axis in the U-frames and the wind sees the narrow face."
        )
        self._tubes.currentIndexChanged.connect(self._refresh)
        form.addRow("Truss members:", self._tubes)
        self._geometry_summary = QLabel()
        self._geometry_summary.setWordWrap(True)
        form.addRow(self._geometry_summary)
        for field in (self._span, self._depth, self._width, self._deck):
            field.valueChanged.connect(self._refresh)
        for spin in (self._panels, self._stringers):
            spin.valueChanged.connect(self._refresh)
        self._page_geometry = page

    def _build_sections_page(self) -> None:
        page = CompletablePage()
        page.setTitle("Sections")
        page.setSubTitle("One section for each kind of member.")
        form = QFormLayout(page)
        self._section_combos: dict[str, QComboBox] = {}
        for key in DEFAULT_FOOTBRIDGE_SHAPES:
            combo = new_section_combo(self._default_text(key), self._sections)
            combo.currentIndexChanged.connect(self._refresh_plan)
            self._section_combos[key] = combo
            form.addRow(tr(BRIDGE_GROUPS[key]) + ":", combo)
        button = define_sections_button(self, self._define_sections, self.set_sections)
        if button is not None:
            form.addRow(button)
        note = QLabel(
            "<i>The sections that do not exist yet are created with the bridge: those of "
            "the Guide's design example (HSS trusses, W8X10 floor beams). They are a "
            "starting point, not a design.</i>"
        )
        form.addRow(closing_note(note))
        self._page_sections = page

    def _build_loads_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._plan_error
        page.setTitle("Loads (AASHTO Guide Specifications)")
        page.setSubTitle("The deck, the railings, the pedestrians and the wind.")
        form = QFormLayout(page)
        self._deck_load = number_field(
            25.0 * _KPA_PER_PSF, minimum=0.0, maximum=50.0, step=0.1, suffix="kPa"
        )
        self._deck_load.setToolTip(
            "Deck and floor system over the width between trusses, on the stringers (DC)."
        )
        self._railing = number_field(0.0, minimum=0.0, maximum=50.0, step=0.1, suffix="kN/m")
        self._railing.setToolTip("Railing on each side, on the bottom chord (DC).")
        self._pedestrian = number_field(
            ped.PEDESTRIAN_LOAD / 1000.0, minimum=0.0, maximum=50.0, step=0.1, suffix="kPa"
        )
        self._pedestrian.setToolTip("Art. 3.1: 90 psf (4.31 kPa) on the clear deck, no impact.")
        self._deck_depth = number_field(
            ped.INCH * 10.0 * 1000.0, minimum=0.0, maximum=3000.0, step=10.0, suffix="mm"
        )
        self._deck_depth.setToolTip("Depth of the deck and stringers the wind sees.")
        self._wind_on = QCheckBox("Create the wind load cases")
        self._wind_on.setChecked(True)
        self._speed = number_field(45.0, minimum=1.0, maximum=120.0, step=1.0, suffix="m/s")
        self._speed.setToolTip("Basic wind speed of AASHTO Signs for the site.")
        self._kz = number_field(1.0, minimum=0.1, maximum=3.0, step=0.01)
        self._kz.setToolTip("Height and exposure factor of AASHTO Signs Table 3-5.")
        self._gust = number_field(ped.MIN_GUST, minimum=ped.MIN_GUST, maximum=3.0, step=0.01)
        self._gust.setToolTip("Gust effect factor of AASHTO Signs, at least 1.14.")
        self._importance = number_field(ped.WIND_IMPORTANCE, minimum=0.1, maximum=3.0, step=0.01)
        self._importance.setToolTip("Art. 3.4: 1.15 unless the owner directs otherwise.")
        self._drag = number_field(2.0, minimum=0.1, maximum=5.0, step=0.1)
        self._drag.setToolTip("Drag coefficient of the members (AASHTO Signs Table 3-6).")
        self._stations = QSpinBox()
        self._stations.setRange(1, 50)
        self._stations.setValue(4)
        self._stations.setToolTip("Stops of the unit load in each stringer of the influence lines.")
        form.addRow("Deck and floor:", self._deck_load)
        form.addRow("Railing weight:", self._railing)
        form.addRow("Pedestrian load:", self._pedestrian)
        form.addRow("Deck depth:", self._deck_depth)
        form.addRow(self._wind_on)
        form.addRow("Wind speed:", self._speed)
        form.addRow("Kz:", self._kz)
        form.addRow("Gust factor G:", self._gust)
        form.addRow("Importance factor Ir:", self._importance)
        form.addRow("Drag coefficient Cd:", self._drag)
        form.addRow("Influence line stops per stringer:", self._stations)
        self._loads_summary = QLabel()
        form.addRow(closing_note(self._loads_summary))
        for field in (
            self._deck_load,
            self._railing,
            self._pedestrian,
            self._deck_depth,
            self._speed,
            self._kz,
            self._gust,
            self._importance,
            self._drag,
        ):
            field.valueChanged.connect(self._refresh_plan)
        self._stations.valueChanged.connect(self._refresh_plan)
        self._wind_on.toggled.connect(self._on_toggles)
        self._page_loads = page

    # ── behaviour ───────────────────────────────────────────────────
    @staticmethod
    def _default_text(key: str) -> str:
        return tr("Create {name}").format(name=DEFAULT_FOOTBRIDGE_SHAPES[key])

    def set_sections(self, sections: list[Any]) -> None:
        self._sections = sections
        for key, combo in self._section_combos.items():
            fill_section_combo(combo, self._default_text(key), sections)

    def _on_toggles(self, *_args: object) -> None:
        for widget in (self._speed, self._kz, self._gust, self._importance, self._drag):
            widget.setEnabled(self._wind_on.isChecked())
        self._refresh_plan()

    def _refresh(self, *_args: object) -> None:
        try:
            spec = self.spec()
            bridge = build_truss_bridge(spec, dict.fromkeys(BRIDGE_GROUPS, 1))
        except BridgeError as exc:
            self._error = str(exc)
            self._geometry_summary.setText(check_text(self._error))
            self._preview.set_bridge(None, (0.0, 0.0, 0.0))
        else:
            self._error = ""
            self._preview.set_bridge(bridge, spec.origin)
            vehicle = ped.maintenance_vehicle(spec.roadway * self._metres)
            self._geometry_summary.setText(
                tr(
                    "Panels of <b>{panel} {unit}</b>, depth/span <b>1/{ratio}</b>: "
                    "{nodes} joints, {elements} members."
                ).format(
                    panel=format_number(spec.panel),
                    unit=self._unit,
                    ratio=format_number(spec.span / spec.depth),
                    nodes=len(bridge.nodes),
                    elements=len(bridge.elements),
                )
                + "<br>"
                + (
                    tr("Maintenance vehicle (Table 3.2-1): {name}.").format(name=vehicle.name)
                    if vehicle is not None
                    else tr("No maintenance vehicle: the deck is under 7 ft.")
                )
            )
        self._page_geometry.completeChanged.emit()
        self._refresh_plan()

    def _refresh_plan(self, *_args: object) -> None:
        if not hasattr(self, "_page_loads"):
            return
        self._plan_error = ""
        text = ""
        if self._planner is not None and not self._error and self.currentPage() is self._page_loads:
            try:
                plan = self._planner(self.spec(), self.section_choice(), self.loads())
            except ValueError as exc:
                self._plan_error = str(exc)
                text = cannot_text("Cannot create the bridge:", self._plan_error)
            else:
                model, summary = plan.model, plan.summary
                lines = [
                    tr(
                        "<b>{nodes}</b> joints, <b>{elements}</b> members, <b>{cases}</b> new "
                        "load cases and <b>{combinations}</b> combinations."
                    ).format(
                        nodes=len(model.nodes),
                        elements=len(model.elements),
                        cases=len(model.cases),
                        combinations=len(model.combinations),
                    ),
                    tr("Deck DC {dc} kN/m, pedestrian load {pl} kN/m.").format(
                        dc=format_number(summary.dc_deck), pl=format_number(summary.pl)
                    ),
                ]
                if summary.pressure:
                    lines.append(
                        tr("Wind: Pz = {pz} Pa, {shear} kN across, {uplift} kN uplift.").format(
                            pz=format_number(summary.pressure),
                            shear=format_number(summary.wind_shear),
                            uplift=format_number(summary.wind_uplift),
                        )
                    )
                text = "<br>".join(lines)
        self._loads_summary.setText(text)
        self._page_loads.completeChanged.emit()

    # ── results ─────────────────────────────────────────────────────
    def spec(self) -> TrussBridgeSpec:
        return footbridge_spec(
            span=self._span.value(),
            panels=self._panels.value(),
            depth=self._depth.value(),
            width=self._width.value(),
            deck=self._deck.value(),
            stringers=self._stringers.value(),
            tubes=self._tubes.currentData(),
        )

    def section_choice(self) -> dict[str, int | None]:
        return {key: chosen_section(combo) for key, combo in self._section_combos.items()}

    def loads(self) -> FootbridgeLoads:
        wind = None
        if self._wind_on.isChecked():
            wind = FootbridgeWind(
                speed=self._speed.value(),
                kz=self._kz.value(),
                gust=self._gust.value(),
                importance=self._importance.value(),
                drag=self._drag.value(),
                deck_drag=self._drag.value(),
            )
        return FootbridgeLoads(
            deck_load=self._deck_load.value() * 1000.0,
            railing_weight=self._railing.value(),
            pedestrian_load=self._pedestrian.value() * 1000.0,
            deck_depth=self._deck_depth.value() / 1000.0,
            wind=wind,
            influence_stations=self._stations.value(),
        )


__all__ = ["FootbridgeWizard"]
