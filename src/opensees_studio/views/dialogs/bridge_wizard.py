"""Truss Bridge Wizard: a steel through-truss road bridge (AASHTO LRFD 9th edition).

Three pages: the trusses and the floor, the sections of every kind of member,
and the loads (the slab, the wearing surface, the barriers, the wind of the
site and the stops of the influence lines). A wireframe preview on the side
follows every field.

Everything it builds comes from :mod:`opensees_studio.core.bridges.truss`; the
wizard is fields, the preview and their translation into a
:class:`~opensees_studio.core.bridges.truss.TrussBridgeSpec`, a section choice
and :class:`~opensees_studio.core.bridges.truss.BridgeLoads`. The caller plans
and inserts the result, so cancelling leaves nothing behind. Given a
``planner``, the last page plans the bridge as the fields stand and shows what
the project would gain, or why it cannot be built.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QLabel, QSpinBox, QWidget

from opensees_studio.core.bridges.truss import (
    BRIDGE_GROUP_COLOURS,
    BRIDGE_GROUPS,
    DEFAULT_BRIDGE_SHAPES,
    BridgeError,
    BridgeLoads,
    BridgeWind,
    TrussBridge,
    TrussBridgePlan,
    TrussBridgeSpec,
    build_truss_bridge,
    geometry_advice,
)
from opensees_studio.core.number_format import format_number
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

#: What plans the bridge the fields describe: ``(spec, sections, loads)``.
Planner = Callable[[TrussBridgeSpec, Mapping[str, int | None], BridgeLoads], TrussBridgePlan]

#: (label, truss type).
TRUSS_TYPES: tuple[tuple[str, str], ...] = (("Pratt", "pratt"), ("Warren", "warren"))


class BridgePreview(WireframePreview):
    """An isometric wireframe of the trusses, the floor and the bracing."""

    def set_bridge(self, bridge: TrussBridge | None, origin: tuple[float, float, float]) -> None:
        """Draw ``bridge``; None clears the preview."""
        if bridge is None:
            self.clear()
            return
        self.set_members(
            bridge.nodes, bridge.elements, bridge.members, BRIDGE_GROUP_COLOURS, origin=origin
        )


class TrussBridgeWizard(ParametricWizard):
    """Collects a through-truss bridge's geometry, sections and loads."""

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
            title="Truss Bridge Wizard",
            topic="define.truss_bridge",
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
        page.setTitle("Trusses and floor")
        page.setSubTitle("The span, the panels and depth of the trusses, and the roadway.")
        form = QFormLayout(page)
        self._type = QComboBox()
        for label, _key in TRUSS_TYPES:
            self._type.addItem(tr(label))
        self._type.setToolTip(
            "Pratt: verticals at every panel point and diagonals sloping down towards "
            "mid-span. Warren: no verticals, the top joints over the middle of the panels."
        )
        self._span = self.length_field(60.0)
        self._span.setToolTip("From bearing to bearing; a simple span.")
        self._panels = QSpinBox()
        self._panels.setRange(3, 40)
        self._panels.setValue(8)
        self._panels.setToolTip("Equal panels: a floor beam at every bottom panel point.")
        self._depth = self.length_field(7.5)
        self._depth.setToolTip("Between the working lines of the chords.")
        self._width = self.length_field(9.0)
        self._width.setToolTip("Between the centre lines of the two trusses.")
        self._roadway = self.length_field(7.4)
        self._roadway.setToolTip(
            "Clear roadway between barriers, centred: it gives the design lanes of "
            "AASHTO 3.6.1.1.1 and carries the wearing surface."
        )
        self._stringers = QSpinBox()
        self._stringers.setRange(2, 12)
        self._stringers.setValue(4)
        self._stringers.setToolTip(
            "Lines of stringers, equally spaced over the roadway, each panel a simple span."
        )
        form.addRow("Truss type:", self._type)
        form.addRow("Span:", self._span)
        form.addRow("Panels:", self._panels)
        form.addRow("Truss depth:", self._depth)
        form.addRow("Width between trusses:", self._width)
        form.addRow("Roadway width:", self._roadway)
        form.addRow("Stringer lines:", self._stringers)
        self._geometry_summary = QLabel()
        self._geometry_summary.setWordWrap(True)
        form.addRow(self._geometry_summary)
        for field in (self._span, self._depth, self._width, self._roadway):
            field.valueChanged.connect(self._refresh)
        for spin in (self._panels, self._stringers):
            spin.valueChanged.connect(self._refresh)
        self._type.currentIndexChanged.connect(self._refresh)
        self._page_geometry = page

    def _build_sections_page(self) -> None:
        page = CompletablePage()
        page.setTitle("Sections")
        page.setSubTitle("One section for each kind of member.")
        form = QFormLayout(page)
        self._section_combos: dict[str, QComboBox] = {}
        for key, label in BRIDGE_GROUPS.items():
            combo = new_section_combo(self._default_text(key), self._sections)
            combo.currentIndexChanged.connect(self._refresh_plan)
            self._section_combos[key] = combo
            form.addRow(tr(label) + ":", combo)
        button = define_sections_button(self, self._define_sections, self.set_sections)
        if button is not None:
            form.addRow(button)
        note = QLabel(
            "<i>The sections that do not exist yet are created with the bridge, as the same "
            "undoable step: AISC wide flanges and angles. They are a starting point, not a "
            "design.</i>"
        )
        form.addRow(closing_note(note))
        self._page_sections = page

    def _build_loads_page(self) -> None:
        page = CompletablePage()
        page.complete_check = lambda: not self._plan_error
        page.setTitle("Loads (AASHTO LRFD)")
        page.setSubTitle("The deck, the wearing surface, the barriers and the wind of the site.")
        form = QFormLayout(page)
        self._slab = number_field(200.0, minimum=0.0, maximum=1000.0, step=10.0, suffix="mm")
        self._slab.setToolTip(
            "Concrete slab over the whole width between the trusses, 0.145 kcf "
            "(22.8 kN/m³, Table 3.5.1-1), carried by the stringers (DC)."
        )
        self._wearing = number_field(50.0, minimum=0.0, maximum=500.0, step=5.0, suffix="mm")
        self._wearing.setToolTip(
            "Bituminous wearing surface over the roadway, 0.140 kcf (22.0 kN/m³), as DW."
        )
        self._barrier = number_field(5.0, minimum=0.0, maximum=100.0, step=0.5, suffix="kN/m")
        self._barrier.setToolTip("Barrier or railing on each side, on the bottom chord (DC).")
        self._wind_on = QCheckBox("Create the wind load cases")
        self._wind_on.setChecked(True)
        self._speed = number_field(45.0, minimum=1.0, maximum=120.0, step=1.0, suffix="m/s")
        self._speed.setToolTip(
            "AASHTO 3.8.1.1.2: 3-second gust wind speed of the map for Strength III."
        )
        self._exposure = QComboBox()
        for key in ("B", "C", "D"):
            self._exposure.addItem(key, userData=key)
        self._exposure.setCurrentIndex(1)
        self._exposure.setToolTip("AASHTO 3.8.1.1.4: wind exposure category B, C or D.")
        self._elevation = number_field(10.0, minimum=0.0, maximum=500.0, step=1.0, suffix="m")
        self._elevation.setToolTip(
            "Height of the bearings above the surrounding ground or water: with the depth "
            "of the trusses it gives the structure height Z of KZ (at least 33 ft)."
        )
        self._barrier_height = number_field(0.0, minimum=0.0, maximum=5.0, step=0.1, suffix="m")
        self._barrier_height.setToolTip(
            "Height of solid barriers above the slab, added to the depth of the floor "
            "system the wind sees."
        )
        self._stations = QSpinBox()
        self._stations.setRange(1, 50)
        self._stations.setValue(4)
        self._stations.setToolTip(
            "Stops of the unit load in each stringer of the influence line cases."
        )
        form.addRow("Slab thickness:", self._slab)
        form.addRow("Wearing surface:", self._wearing)
        form.addRow("Barrier weight:", self._barrier)
        form.addRow(self._wind_on)
        form.addRow("Wind speed:", self._speed)
        form.addRow("Exposure:", self._exposure)
        form.addRow("Height above ground:", self._elevation)
        form.addRow("Barrier height:", self._barrier_height)
        form.addRow("Influence line stops per stringer:", self._stations)
        self._loads_summary = QLabel()
        form.addRow(closing_note(self._loads_summary))
        for field in (
            self._slab,
            self._wearing,
            self._barrier,
            self._speed,
            self._elevation,
            self._barrier_height,
        ):
            field.valueChanged.connect(self._refresh_plan)
        self._exposure.currentIndexChanged.connect(self._refresh_plan)
        self._stations.valueChanged.connect(self._refresh_plan)
        self._wind_on.toggled.connect(self._on_toggles)
        self._page_loads = page

    # ── behaviour ───────────────────────────────────────────────────
    @staticmethod
    def _default_text(key: str) -> str:
        return tr("Create {name}").format(name=DEFAULT_BRIDGE_SHAPES[key])

    def set_sections(self, sections: list[Any]) -> None:
        """Offer ``sections`` in the combo boxes, keeping what each one shows."""
        self._sections = sections
        for key, combo in self._section_combos.items():
            fill_section_combo(combo, self._default_text(key), sections)

    def _on_toggles(self, *_args: object) -> None:
        for widget in (self._speed, self._exposure, self._elevation, self._barrier_height):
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
            lines = [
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
            ]
            lines += [
                "<i>" + tr(template).format(**values) + "</i>"
                for template, values in geometry_advice(spec, self._metres)
            ]
            self._geometry_summary.setText("<br>".join(lines))
        self._page_geometry.completeChanged.emit()
        self._refresh_plan()

    def _refresh_plan(self, *_args: object) -> None:
        """Plan the bridge as the fields stand, when the last page is the one in sight."""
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
                text = self._plan_summary(plan)
        self._loads_summary.setText(text)
        self._page_loads.completeChanged.emit()

    def _plan_summary(self, plan: TrussBridgePlan) -> str:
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
            tr("{lanes} design lane(s), multiple presence m = {m}.").format(
                lanes=summary.lanes, m=format_number(summary.multiple_presence)
            ),
            tr("Deck DC {dc} kN/m, DW {dw} kN/m.").format(
                dc=format_number(summary.dc_deck), dw=format_number(summary.dw)
            ),
        ]
        if summary.kz:
            lines.append(
                tr("Wind: KZ = {kz}, {shear} kN across, {uplift} kN uplift.").format(
                    kz=format_number(summary.kz),
                    shear=format_number(summary.wind_shear),
                    uplift=format_number(summary.wind_uplift),
                )
            )
        return "<br>".join(lines)

    # ── results ─────────────────────────────────────────────────────
    def spec(self) -> TrussBridgeSpec:
        """The bridge the fields describe (checked when it is built)."""
        return TrussBridgeSpec(
            span=self._span.value(),
            panels=self._panels.value(),
            depth=self._depth.value(),
            truss_type=TRUSS_TYPES[self._type.currentIndex()][1],
            width=self._width.value(),
            roadway=self._roadway.value(),
            stringers=self._stringers.value(),
        )

    def section_choice(self) -> dict[str, int | None]:
        """Section id per member kind; None means "create the default one"."""
        return {key: chosen_section(combo) for key, combo in self._section_combos.items()}

    def loads(self) -> BridgeLoads:
        """The deck, the barriers, the wind and the influence line stops."""
        wind = None
        if self._wind_on.isChecked():
            wind = BridgeWind(
                speed=self._speed.value(),
                exposure=str(self._exposure.currentData()),
                elevation=self._elevation.value(),
                barrier_height=self._barrier_height.value(),
            )
        return BridgeLoads(
            slab_thickness=self._slab.value() / 1000.0,
            wearing_thickness=self._wearing.value() / 1000.0,
            barrier_weight=self._barrier.value(),
            wind=wind,
            influence_stations=self._stations.value(),
        )


__all__ = ["BridgePreview", "TrussBridgeWizard"]
