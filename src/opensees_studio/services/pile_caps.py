"""Pile caps over the analysis results: every support with a cap, every load alternative.

The supports, the service and strength load sets and the reactions are those of
the footings (:mod:`services.footings`); the cap is checked by
:mod:`core.design.pile_cap`. A support on a pile cap gets no spread footing.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from opensees_studio.core.design.pile_cap import PileCap, arrangement, check_pile_cap, size_pile_cap
from opensees_studio.core.design.pile_cap_model import PileCapDesign
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import UnitSystem, force_scale, length_scale, stress_scale
from opensees_studio.services.footings import (
    FootingReport,
    FootingSupport,
    column_bars,
    combined_nodes,
    default_footing,
    finish_report,
    footing_loads,
    footing_supports,
)


@dataclass(frozen=True)
class PileRow:
    """One pile: position (project length) and extreme forces (project force, + compression)."""

    number: int
    x: float
    y: float
    service_max: float
    service_min: float
    lateral: float
    strength_max: float
    strength_min: float


@dataclass
class PileCapReport(FootingReport):
    piles: list[PileRow] = field(default_factory=list)
    strut_and_tie: bool = False


def _scales(units: UnitSystem) -> tuple[float, float, float]:
    target = UnitSystem.SI_MM_N
    return length_scale(units, target), force_scale(units, target), stress_scale(units, target)


def default_pile_cap(
    support: FootingSupport, units: UnitSystem, settings: DesignSettings | None = None
) -> PileCapDesign:
    """Four 400 mm piles at 1.2 m and 500 kN each under an 800 mm cap, f'c 28 MPa.

    The column's footprint and the unit weights are those of the default footing.
    """
    length, force, stress = _scales(units)
    mm, newton, mpa = 1.0 / length, 1.0 / force, 1.0 / stress
    base = default_footing(support, units, settings)
    return PileCapDesign(
        node_id=support.node_id,
        piles=arrangement(4, 1200.0 * mm),
        spacing=1200.0 * mm,
        pile_size=400.0 * mm,
        allowable_compression=500.0e3 * newton,
        edge=400.0 * mm,
        thickness=800.0 * mm,
        embedment=100.0 * mm,
        column_x=base.column_x,
        column_y=base.column_y,
        steel_x=base.steel_x,
        steel_y=base.steel_y,
        fc=28.0 * mpa,
        fy=420.0 * mpa,
        bar_clearance=50.0 * mm,
        side_cover=75.0 * mm,
        bar_x_diameter=20.0 * mm,
        bar_x_spacing=150.0 * mm,
        bar_y_diameter=20.0 * mm,
        bar_y_spacing=150.0 * mm,
        top_bar_spacing=200.0 * mm,
        concrete_weight=base.concrete_weight,
        soil_weight=base.soil_weight,
    )


def cap_supports(project: Any, settings: DesignSettings | None = None) -> list[FootingSupport]:
    """The supports that can stand on a pile cap: those not on a combined footing."""
    settings = settings or DesignSettings()
    busy = combined_nodes(settings)
    return [s for s in footing_supports(project, settings) if s.node_id not in busy]


def cap_in_si(project: Any, settings: DesignSettings, design: PileCapDesign) -> PileCap:
    """The core cap (N, mm, MPa) with the column's bars and the edition of ACI 318 in use."""
    bar, tension = column_bars(project, settings, design.node_id)
    return design.in_units(
        *_scales(project.meta.units),
        code=settings.concrete.code if settings.concrete is not None else "ACI 318-19",
        column_bar=bar,
        column_bar_tension=tension,
    )


def check_pile_caps(
    project: Any,
    results: Mapping[int, Any],
    settings: DesignSettings | None = None,
    *,
    designs: Iterable[PileCapDesign] | None = None,
) -> list[PileCapReport]:
    """Every pile cap (``designs``, else the saved ones) over its load sets."""
    settings = settings or DesignSettings()
    supports = {s.node_id: s for s in footing_supports(project, settings)}
    coords = {n.id: n.coords for n in project.nodes}
    length, force, _stress = _scales(project.meta.units)
    out: list[PileCapReport] = []
    for design in settings.pile_caps if designs is None else designs:
        report = PileCapReport(
            node_id=design.node_id, name=f"PC-{design.node_id}", node_ids=(design.node_id,)
        )
        out.append(report)
        support = supports.get(design.node_id)
        if support is None:
            report.notes.append(f"Node {design.node_id} is not a support restrained in Uz.")
            continue
        report.column = support.column
        cap = cap_in_si(project, settings, design)
        x, y = coords[design.node_id][0], coords[design.node_id][1]
        x0, x1, y0, y1 = (v / length for v in cap.bounds())
        origin_x, origin_y = x - design.offset_x, y - design.offset_y
        report.plan = (origin_x + (x0 + x1) / 2.0, origin_y + (y0 + y1) / 2.0, x1 - x0, y1 - y0)
        report.footprints = [(x, y, design.column_x, design.column_y)]
        service, strength, notes = footing_loads(project, results, settings, design.node_id)
        report.notes.extend(notes)
        if not service and not strength:
            report.notes.append("No load set with static results: run the cases first.")
            continue
        result = check_pile_cap(cap, service, strength)
        finish_report(report, result, settings, project.meta.units)
        report.strut_and_tie = result.strut_and_tie
        report.piles = [
            PileRow(
                k, px, py, *(v / force if abs(v) != float("inf") else 0.0 for v in (
                    p.service_max, p.service_min, p.lateral, p.strength_max, p.strength_min
                )),
            )
            for k, ((px, py), p) in enumerate(zip(design.piles, result.piles, strict=True), start=1)
        ]  # fmt: skip
    return out


def size_cap_design(
    project: Any,
    results: Mapping[int, Any],
    settings: DesignSettings,
    design: PileCapDesign,
    *,
    keep_piles: bool = False,
) -> PileCapDesign | None:
    """The fewest piles, the thinnest cap and its bars that pass; None when none does."""
    service, strength, _notes = footing_loads(project, results, settings, design.node_id)
    if not service and not strength:
        return None
    length = _scales(project.meta.units)[0]
    sized = size_pile_cap(
        cap_in_si(project, settings, design), service, strength,
        spacing=design.spacing * length, limit=settings.ratio_limit, keep_piles=keep_piles,
    )  # fmt: skip
    if sized is None:
        return None
    return design.model_copy(
        update={
            "piles": design.piles if keep_piles
            else [(x / length, y / length) for x, y in sized.piles],
            **{
                key: getattr(sized, key) / length
                for key in (
                    "thickness", "bar_x_diameter", "bar_x_spacing", "bar_y_diameter",
                    "bar_y_spacing", "top_bar_diameter", "top_bar_spacing",
                )
            },
        }
    )  # fmt: skip


PILE_HEADERS = ["Pile", "x", "y", "R,max", "R,min", "H", "Ru,max", "Ru,min"]


def pile_rows(report: PileCapReport) -> list[list[str]]:
    """The piles of a cap: position, service forces, lateral force and factored forces."""
    return [
        [str(p.number)]
        + [
            format_number(v)
            for v in (
                p.x, p.y, p.service_max, p.service_min, p.lateral, p.strength_max, p.strength_min
            )
        ]
        for p in report.piles
    ]  # fmt: skip


__all__ = [
    "PILE_HEADERS",
    "PileCapReport",
    "PileRow",
    "cap_in_si",
    "cap_supports",
    "check_pile_caps",
    "default_pile_cap",
    "pile_rows",
    "size_cap_design",
]
