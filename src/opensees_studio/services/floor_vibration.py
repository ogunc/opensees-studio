"""Walking vibration of the floor bays a project lists (AISC Design Guide 11, Chapter 4).

Design → Floor Vibration keeps its bays in ``CompositeSettings.floor_bays``;
this service turns each one into :class:`core.design.floor_vibration.FloorInput`
in the project's units and runs the check. No analysis result is needed: the
Design Guide's method works from the framing, the slab and the expected
day-to-day loads (Table 3-1 live load, 4 psf of ceiling and mechanical), not
from the strength design loads.

The slab weighs ``wc (tc + hr wr/pitch)`` plus 2 psf of deck (Examples 4.1 and
4.2 take half the deck height filled, the ``wr/pitch`` of a symmetrical deck);
a rolled beam or girder weighs its area times 490 lb/ft³.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from opensees_studio.core.design.aisc360 import IShape
from opensees_studio.core.design.composite_beam import concrete_modulus
from opensees_studio.core.design.composite_model import CompositeDeck, CompositeSettings
from opensees_studio.core.design.floor_vibration import (
    DAMPING,
    LIVE_LOAD_PSF,
    MALL_LIMIT,
    OFFICE_LIMIT,
    FloorInput,
    FloorMember,
    FloorSlab,
    FloorVibrationResult,
    Joist,
    floor_vibration,
)
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.vibration_model import FloorBay
from opensees_studio.core.units import gravity
from opensees_studio.services.composite_beams import code_units, unit_weight_pcf
from opensees_studio.services.steel_design import shape_in_units

#: DG11 3.3: superimposed dead load of ceiling and mechanical, psf.
SUPERIMPOSED_PSF = 4.0
#: Examples 4.1 and 4.2: the deck's own weight, psf.
DECK_PSF = 2.0
STEEL_PCF = 490.0
STEEL_E_KSI = 29000.0

__all__ = [
    "DAMPING",
    "FloorVibrationReport",
    "FloorVibrationRow",
    "bay_input",
    "floor_vibration_check",
]


@dataclass
class FloorVibrationRow:
    bay: FloorBay
    result: FloorVibrationResult | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def ratio(self) -> float:
        return self.result.ratio if self.result is not None else 0.0

    @property
    def status(self) -> str:
        if self.result is None:
            return "—"
        return "OK" if self.result.ok else "NG"


@dataclass
class FloorVibrationReport:
    rows: list[FloorVibrationRow] = field(default_factory=list)

    @property
    def failing(self) -> list[FloorVibrationRow]:
        return [r for r in self.rows if r.status == "NG"]

    def summary(self) -> str:
        checked = [r for r in self.rows if r.result is not None]
        if not checked:
            return "No floor bay was checked."
        worst = max(checked, key=lambda r: r.ratio)
        return (
            f"{len(checked)} floor bay(s) checked, {len(self.failing)} not satisfied; "
            f"largest ap/ao {worst.ratio:.3f} ({worst.bay.name})."
        )


def _psf(units: Any) -> float:
    """One lb/ft² in the project's stress units."""
    _inch, ksi = code_units(units)
    return ksi / 144000.0


def _rolled(name: str, units: Any, settings: DesignSettings) -> IShape:
    try:
        shape = shape_in_units(name, units, settings.built_up_by_name())
    except KeyError as exc:
        raise KeyError(f"No AISC shape: {name}") from exc
    if not isinstance(shape, IShape):
        raise ValueError(f"{shape.name} is not an I-shape.")
    return shape


def _slab(deck: CompositeDeck, bay: FloorBay, units: Any) -> FloorSlab:
    _inch, ksi = code_units(units)
    psf = _psf(units)
    ec = concrete_modulus(unit_weight_pcf(deck.wc, units), deck.fc / ksi) * ksi
    hr = deck.hr
    fill = min(deck.wr / deck.pitch, 1.0) if deck.pitch > 0.0 else 0.5
    weight = deck.wc * (deck.tc + hr * fill) + (DECK_PSF * psf if hr > 0.0 else 0.0)
    return FloorSlab(tc=deck.tc, hr=hr, Ec=ec, weight=weight, ribs_along_beams=bay.ribs_along_beams)


def bay_input(bay: FloorBay, settings: DesignSettings, units: Any) -> FloorInput:
    """The Design Guide's input of one saved bay, in the project's units.

    Raises:
        KeyError: the slab or a shape does not exist.
        ValueError: a shape that is not an I-shape, a joist without its properties
            or a girder without its span.
    """
    composite = settings.composite or CompositeSettings()
    deck = composite.deck(bay.deck)
    if deck is None:
        raise KeyError(f"Slab {bay.deck} is not defined.")
    inch, ksi = code_units(units)
    psf = _psf(units)
    steel_unit = STEEL_PCF * 0.001 * ksi * inch**2 / (12.0 * inch) ** 3
    slab = _slab(deck, bay, units)
    if bay.beam_kind == "joist":
        if not (bay.joist_area > 0.0 and bay.joist_i_chords > 0.0 and bay.joist_depth > 0.0):
            raise ValueError("A joist needs its chord area, Ichords and depth.")
        beam = FloorMember(
            span=bay.beam_span,
            spacing=bay.beam_spacing,
            area=bay.joist_area,
            inertia=bay.joist_i_chords,
            depth=bay.joist_depth,
            weight=bay.joist_weight,
            c_top=bay.joist_yc if bay.joist_yc > 0.0 else 0.5 * bay.joist_depth,
            joist=Joist(
                bay.joist_i_chords,
                bay.joist_depth,
                "round_rod" if bay.joist_round_rod else "angles",
            ),
            edge=bay.beam_edge,
            factor=bay.beam_factor,
        )
    else:
        shape = _rolled(bay.beam_shape, units, settings)
        beam = FloorMember(
            span=bay.beam_span,
            spacing=bay.beam_spacing,
            area=shape.A,
            inertia=shape.Ix,
            depth=shape.d,
            weight=shape.A * steel_unit,
            edge=bay.beam_edge,
            factor=bay.beam_factor,
        )
    girder = None
    if bay.girder_shape.strip():
        if bay.girder_span <= 0.0:
            raise ValueError("A girder needs its span.")
        gshape = _rolled(bay.girder_shape, units, settings)
        girder = FloorMember(
            span=bay.girder_span,
            spacing=bay.beam_span,
            area=gshape.A,
            inertia=gshape.Ix,
            depth=gshape.d,
            weight=gshape.A * steel_unit,
            seat=bay.seat_height,
            edge=bay.girder_edge,
            factor=bay.girder_factor,
        )
    live = bay.live if bay.live is not None else LIVE_LOAD_PSF[bay.occupancy] * psf
    superimposed = bay.superimposed if bay.superimposed is not None else SUPERIMPOSED_PSF * psf
    return FloorInput(
        slab=slab,
        beam=beam,
        girder=girder,
        es=STEEL_E_KSI * ksi,
        live=live,
        superimposed=superimposed,
        damping=bay.damping,
        floor_width=bay.floor_width,
        floor_length=bay.floor_length,
        g=gravity(units),
        po=65.0 * 0.001 * ksi * inch**2,
        limit=MALL_LIMIT if bay.occupancy == "mall" else OFFICE_LIMIT,
        cj=1.0 if bay.beam_edge else 2.0,
        cg=1.6 if bay.girder_on_seats or bay.beam_kind == "joist" else 1.8,
        girder_on_seats=bay.girder_on_seats or bay.beam_kind == "joist",
        girder_edge=bay.girder_edge,
        girder_midspan_load=bay.girder_midspan_load,
    )


def floor_vibration_check(
    project: Any, settings: DesignSettings | None = None
) -> FloorVibrationReport:
    """Every saved floor bay of ``settings`` (the project's design settings by default)."""
    settings = settings or project.design or DesignSettings()
    composite = settings.composite or CompositeSettings()
    report = FloorVibrationReport()
    for bay in composite.floor_bays:
        row = FloorVibrationRow(bay)
        report.rows.append(row)
        try:
            row.result = floor_vibration(bay_input(bay, settings, project.meta.units))
        except (KeyError, ValueError) as exc:
            row.notes.append(str(exc.args[0] if exc.args else exc))
    return report
