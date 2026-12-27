"""The cast-in-place pile check (ACI 318-19 18.13.5.7) over the load sets.

A pile (:class:`core.design.wall_model.PileDesign`) is a chain of frame members
hanging from the bottom of its cap, usually on the soil springs of Assign →
Pile Soil Springs. Its demands are those of the concrete frame check (the
diagrams of every load set, combined) at every station of every member: the
axial force, the resultant moment and the resultant shear. The depth of a
station is measured down from the highest joint of the pile.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.design import aci318_piles as piles
from opensees_studio.core.design.aci318 import Check, design_moment_capacity, interaction_curve
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.design.wall_model import PileDesign
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.sections.concrete import bar_size
from opensees_studio.core.units import UnitSystem, length_scale, stress_scale
from opensees_studio.services.concrete_design import load_set_demands
from opensees_studio.services.steel_demands import STATIONS

#: Modulus of the bars, MPa.
ES_MPA = 200_000.0


@dataclass
class PileResult:
    """One pile: its governing demands, strengths and every check."""

    name: str
    status: str = "not designed"
    ratio: float = 0.0
    governing: str = ""
    length: float = 0.0
    pu: float = 0.0
    mu: float = 0.0
    phi_mn: float = 0.0
    depth: float = 0.0
    """Depth of the governing P-M point."""
    vu: float = 0.0
    phi_vn: float = 0.0
    load_set: str = ""
    pn_max: float = 0.0
    flexural_length: float = 0.0
    required_length: float = 0.0
    spiral: bool = False
    """The transverse steel is a spiral of 25.7.3 (φ = 0.75)."""
    checks: list[Check] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class PileReport:
    piles: list[PileResult] = field(default_factory=list)
    load_sets: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _members(project: Any, spec: PileDesign) -> list[tuple[Any, float, float]]:
    """``(element, depth at node i, depth at node j)``, depths from the highest joint."""
    elements = {e.id: e for e in project.elements}
    coords = {n.id: n.coords for n in project.nodes}
    chain = [
        elements[e]
        for e in spec.element_ids
        if e in elements and isinstance(elements[e], FRAME_ELEMENT_CLASSES)
    ]
    if not chain:
        return []
    top = max(coords[n][2] for e in chain for n in e.nodes[:2])
    return [(e, top - coords[e.nodes[0]][2], top - coords[e.nodes[1]][2]) for e in chain]


def concrete_pile_check(
    project: Any, results: Mapping[int, Any], settings: DesignSettings | None = None
) -> PileReport:
    """Check every pile of the design settings against ACI 318-19."""
    settings = settings or DesignSettings()
    concrete = settings.concrete or ConcreteDesign()
    report = PileReport()
    if not concrete.piles:
        return report
    # The foundations carry the full live load.
    full = settings.model_copy(update={"live_load_reduction": None})
    demands = load_set_demands(project, results, full)
    report.notes += demands.notes
    report.load_sets += demands.labels
    units = project.meta.units
    for spec in concrete.piles:
        result = PileResult(name=spec.name)
        members = _members(project, spec)
        if not members:
            result.notes.append("No frame member of the pile is in the model.")
        elif not demands.alternatives:
            result.notes.append("No load set with results.")
        else:
            _check(result, spec, members, demands, concrete, units)
            governing = max(result.checks, key=lambda c: c.ratio, default=None)
            if governing is not None:
                result.ratio, result.governing = governing.ratio, governing.name
                result.status = "NG" if result.ratio > settings.ratio_limit else "OK"
        report.piles.append(result)
    return report


def _check(
    result: PileResult,
    spec: PileDesign,
    members: list[tuple[Any, float, float]],
    demands: Any,
    concrete: ConcreteDesign,
    units: UnitSystem,
) -> None:
    mpa = stress_scale(UnitSystem.SI_MM_N, units)
    mm = length_scale(UnitSystem.SI_MM_N, units)
    lam = concrete.lam
    section = piles.pile_section(
        spec,
        es=ES_MPA * mpa,
        units=units,
        mpa=mpa,
        mm=mm,
        limit_phi=concrete.latest_edition,
    )
    curve = interaction_curve(section, "y")
    length = max(max(di, dj) for _e, di, dj in members)
    reinforced = spec.reinforced_length or length
    mcr = piles.cracking_moment(spec, lam, mpa)
    result.length, result.pn_max, result.spiral = (
        length,
        section.pn_max,
        section.transverse == "spiral",
    )
    flexure = 0.0
    shear = 0.0
    flexural_length = 0.0
    tension = False
    unreinforced = 0.0
    for label, alt in demands.alternatives:
        for element, di, dj in members:
            values = demands.values(alt, element.id)
            depths = np.linspace(di, dj, STATIONS)
            moments = np.hypot(values["M2"], values["M3"])
            shears = np.hypot(values["V2"], values["V3"])
            for k in range(STATIONS):
                pu, mu, vu, depth = (
                    -float(values["N"][k]),  # compression positive
                    float(moments[k]),
                    float(shears[k]),
                    float(depths[k]),
                )
                tension = tension or pu < 0.0
                if mu > 0.4 * mcr:
                    flexural_length = max(flexural_length, depth)
                if depth > reinforced + 1e-9:
                    unreinforced = max(unreinforced, mu / (0.4 * mcr) if mcr > 0.0 else math.inf)
                    continue
                phi_mn, _phi = design_moment_capacity(curve, pu, section, 1.0)
                ratio = mu / phi_mn if phi_mn > 0.0 else math.inf
                if pu > section.pn_max:
                    ratio = max(ratio, pu / section.pn_max)
                if ratio > flexure:
                    flexure = ratio
                    result.pu, result.mu, result.phi_mn = pu, mu, phi_mn
                    result.depth, result.load_set = depth, label
                phi_vn = 0.75 * piles.shear_strength(spec, pu, lam, units, mpa)
                if vu / phi_vn > shear:
                    shear = vu / phi_vn
                    result.vu, result.phi_vn = vu, phi_vn
    result.flexural_length = flexural_length
    result.required_length = piles.minimum_reinforced_length(spec, length, flexural_length, mm)
    checks = result.checks
    checks.append(Check("Flexure with axial force", flexure, "18.13.5, 22.4", "Mu / φMn at Pu"))
    checks.append(Check("Shear", shear, "22.5", "Vu / φVn, b = D, d = 0.8D"))
    _d, bar_area = bar_size(spec.bar, units)
    rho = spec.bars * bar_area / piles.gross_area(spec)
    checks.append(
        Check(
            "Longitudinal ratio", piles.minimum_ratio(spec) / rho, "Table 18.13.5.7.1", "ρ min / ρ"
        )
    )
    checks.append(
        Check("Number of bars", piles.minimum_bars(spec) / spec.bars, "10.7.3.1", "bars min / bars")
    )
    checks.append(
        Check(
            "Reinforced length",
            result.required_length / reinforced,
            "Table 18.13.5.7.1",
            "required / provided (flexural length to 0.4 Mcr > Mu)",
        )
    )
    if unreinforced > 1.0:
        checks.append(Check("Moment below the bars", unreinforced, "18.13.5.7.3", "Mu / 0.4 Mcr"))
    if tension and reinforced < length - 1e-9:
        checks.append(
            Check(
                "Bars over the length in tension",
                math.inf,
                "18.13.5.2",
                "uplift needs full-length bars",
            )
        )
    d_sp, _a = bar_size(spec.spiral, units)
    checks.append(
        Check(
            "Transverse bar size",
            piles.minimum_transverse_bar(spec, mm) / d_sp,
            "Table 18.13.5.7.1",
            "db min / db",
        )
    )
    checks.append(
        Check(
            "Spacing in the confinement zone",
            spec.pitch / piles.zone_spacing(spec, units, mm),
            "Table 18.13.5.7.1, 18.7.5.3",
            "s / s max",
        )
    )
    need = piles.zone_ratio(spec)
    if need > 0.0:
        checks.append(
            Check(
                "Confinement ρs",
                need / piles.spiral_ratio(spec, units),
                "Table 18.13.5.7.1, 18.7.5.4(e)",
                "ρs min / ρs",
            )
        )
    below = spec.pitch_below or spec.pitch
    checks.append(
        Check(
            "Spacing below the confinement zone",
            below / piles.remainder_spacing(spec, units, mm),
            "Table 18.13.5.7.1",
            "s / s max",
        )
    )
    if not result.spiral:
        result.notes.append(
            "The transverse steel is not a spiral of 25.7.3: φ and φPn,max of tied members."
        )
    result.notes.append(
        "Development of the bars beyond the flexural length (18.13.5.7.3) is not checked."
    )


__all__ = ["PileReport", "PileResult", "concrete_pile_check"]
