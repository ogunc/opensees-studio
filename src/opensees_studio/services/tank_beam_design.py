"""Reinforcement of the roof beams of a concrete tank (ACI 350-20), from the results.

A beam is every ``ElasticBeamColumn`` whose elastic section has a rectangle
(``RectShape``): the Concrete Tank wizard's roof beams. The members of one
line (same section, same direction, same position across) are one row. At
each end of each member and under each combination:

* the bottom bars take the sagging moment (``M2`` positive: local 3 of a
  horizontal member points up), the top bars the hogging one, each half of
  the axial tension (:mod:`opensees_studio.core.design.aci350_beam`): a
  combination whose terms all have factor 1 is a service one (``Mn ≥ fy/fs,max
  Ms``), any other a factored one (``φ Mn ≥ Mu``);
* the stirrups take ``V3`` of the factored combinations. ``Sd`` needs ``γ``,
  the factored over the unfactored shear (9.2.6): it is the shear of the
  combination over that of its service twin (the service combination of the
  same cases, as the wizard writes them); a combination with a peak term (the
  earthquake) takes ``Sd = 1`` (9.2.7.2), one without a twin ``γ = 1`` (the
  largest ``Sd``).

The forces are those of the member's flexible part, at its centroid; the
slab's share of a T beam is in the slab's shells and designed with them.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from opensees_studio.core.design.aci350 import Aci350Error, Exposure
from opensees_studio.core.design.aci350_beam import (
    PHI_SHEAR,
    BeamData,
    concrete_shear,
    durability_steel,
    max_stirrup_shear,
    minimum_flexural_steel,
    minimum_stirrups,
    stirrup_shear,
    stirrup_spacing_limit,
    strength_steel,
)
from opensees_studio.core.units import UnitSystem, force_scale, length_scale
from opensees_studio.services.combination import MissingCaseResultsError, combine_results

if TYPE_CHECKING:
    from opensees_studio.core import Project


@dataclass(frozen=True)
class BeamSettings:
    """Materials and bars of the beams, SI."""

    fc: float = 28e6
    fy: float = 420e6
    fyt: float = 420e6
    bar_diameter: float = 0.020
    stirrup_diameter: float = 0.010
    legs: int = 2
    exposure: Exposure = "normal"


@dataclass
class BeamRow:
    """One line of beams: the most each face and the stirrups need along it."""

    axis: str
    """``"X"`` or ``"Y"``: the direction the beams of the line run along."""
    position: float
    """Where the line stands across that direction, m."""
    section: str
    width: float
    height: float
    bottom: float = 0.0
    bottom_governs: str = "-"
    top: float = 0.0
    top_governs: str = "-"
    shear: float = 0.0
    """Largest factored shear, N."""
    stirrup_spacing: float = math.inf
    """The largest spacing of the stirrups the line may take, m."""
    errors: list[str] = field(default_factory=list)
    elements: list[int] = field(default_factory=list)

    @property
    def name(self) -> str:
        across = "Y" if self.axis == "X" else "X"
        return f"{self.axis} beam at {across} = {self.position:g} m"

    @property
    def ok(self) -> bool:
        return not self.errors

    def bars(self, area: float, diameter: float) -> int:
        return math.ceil(area / (math.pi * diameter**2 / 4.0) - 1e-9) if area > 0.0 else 0


@dataclass
class BeamReport:
    rows: list[BeamRow] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Set:
    name: str
    kind: str
    """``service``, ``strength`` or ``peak``."""
    twin: str | None
    forces: dict[int, Any]


def _beams(project: Project) -> dict[int, tuple[Any, Any]]:
    from opensees_studio.core.geometry.elements import ElasticBeamColumn
    from opensees_studio.core.sections import ElasticSection

    sections = {
        s.id: s
        for s in project.sections
        if isinstance(s, ElasticSection) and getattr(s.shape, "kind", "") == "rect"
    }
    return {
        e.id: (e, sections[e.section_id])
        for e in project.elements
        if isinstance(e, ElasticBeamColumn) and e.section_id in sections
    }


def _sets(project: Project, case_results: Mapping[int, Any]) -> tuple[list[_Set], list[str]]:
    from opensees_studio.services.element_forces import ForceComponent, extract_diagram_set

    combos = {c.id: c for c in project.combinations}

    def terms(combo: Any) -> frozenset[tuple[str, int]]:
        return frozenset((t.source, t.ref_id) for t in combo.terms)

    def peak(combo: Any) -> bool:
        if combo.combination_type != "LinearAdd":
            return True
        return any(t.source == "combination" and peak(combos[t.ref_id]) for t in combo.terms)

    service = {
        terms(c): c.name
        for c in project.combinations
        if c.combination_type == "LinearAdd" and all(abs(t.factor - 1.0) < 1e-12 for t in c.terms)
    }
    out: list[_Set] = []
    notes: list[str] = []
    wanted = [ForceComponent.N, ForceComponent.V3, ForceComponent.M2]
    for combo in project.combinations:
        if combo.combination_type == "Envelope":
            continue
        try:
            combined = combine_results(project, combo.id, case_results)
        except (MissingCaseResultsError, ValueError):
            notes.append(f"Combination '{combo.name}' skipped: run its cases first.")
            continue
        is_service = service.get(terms(combo)) == combo.name
        kind = "peak" if peak(combo) else "service" if is_service else "strength"
        twin = None if kind != "strength" else service.get(terms(combo))
        bounds = [combined.max] if combined.single_valued else [combined.max, combined.min]
        for bound in bounds:
            data = extract_diagram_set(project, bound, wanted)
            forces: dict[int, Any] = {}
            for component, diagram in data.items():
                for k, e in enumerate(diagram.element_ids):
                    pair = (float(diagram.values_i[k]), float(diagram.values_j[k]))
                    forces.setdefault(int(e), {})[component.value] = pair
            out.append(_Set(combo.name, kind, twin, forces))
    return out, notes


def _line_key(project: Project, element: Any, to_m: float) -> tuple[Any, ...]:
    coords = {n.id: n.coords for n in project.nodes}
    a, b = (coords[n] for n in element.nodes)
    axis = 0 if abs(b[0] - a[0]) >= abs(b[1] - a[1]) else 1
    across = round(a[1 - axis] * to_m, 3)
    return (element.section_id, axis, across, round(a[2] * to_m, 3))


def has_beams(project: Project) -> bool:
    """Whether the project has a beam this design takes."""
    return bool(_beams(project))


def tank_beam_design(
    project: Project, case_results: Mapping[int, Any], settings: BeamSettings | None = None
) -> BeamReport:
    """Design the bars and stirrups of every rectangular elastic beam."""
    settings = settings or BeamSettings()
    report = BeamReport()
    beams = _beams(project)
    if not beams:
        return report
    units = project.meta.units
    to_m = length_scale(units, UnitSystem.SI_M_N)
    to_n = force_scale(units, UnitSystem.SI_M_N)
    sets, notes = _sets(project, case_results)
    report.notes.extend(notes)
    if not sets:
        report.notes.append("No results to design the beams with: run the analysis cases first.")
        return report
    by_name: dict[str, list[_Set]] = {}
    rows: dict[tuple[Any, ...], BeamRow] = {}
    for element_id, (element, section) in sorted(beams.items()):
        key = _line_key(project, element, to_m)
        row = rows.get(key)
        if row is None:
            row = BeamRow(
                axis="XY"[key[1]],
                position=key[2],
                section=section.name or f"#{section.id}",
                width=float(section.shape.b) * to_m,
                height=float(section.shape.d) * to_m,
            )
            rows[key] = row
        row.elements.append(element_id)
    for s in sets:
        by_name.setdefault(s.name, []).append(s)
    for row in rows.values():
        beam = BeamData(
            width=row.width,
            height=row.height,
            fc=settings.fc,
            fy=settings.fy,
            fyt=settings.fyt,
            bar_diameter=settings.bar_diameter,
            stirrup_diameter=settings.stirrup_diameter,
            legs=settings.legs,
            exposure=settings.exposure,
        )
        try:
            beam.check()
            _design_row(row, beam, sets, by_name, to_n, to_m)
        except Aci350Error as exc:
            row.errors.append(str(exc))
    report.rows = sorted(rows.values(), key=lambda r: (r.axis, r.position))
    return report


def _design_row(
    row: BeamRow,
    beam: BeamData,
    sets: list[_Set],
    by_name: dict[str, list[_Set]],
    to_n: float,
    to_m: float,
) -> None:
    strength = {"bottom": 0.0, "top": 0.0}
    best = {"bottom": (0.0, "-"), "top": (0.0, "-")}
    least_spacing = math.inf
    av_s_min = minimum_stirrups(beam)
    vs_cap = max_stirrup_shear(beam)
    for s in sets:
        for element_id in row.elements:
            f = s.forces.get(element_id)
            if f is None:
                continue
            for end in (0, 1):
                moment = f["M2"][end] * to_n * to_m
                tension = max(f["N"][end] * to_n, 0.0)
                for face, m in (("bottom", max(moment, 0.0)), ("top", max(-moment, 0.0))):
                    if s.kind == "service":
                        need = durability_steel(beam, m, tension)
                        governs = "durability"
                    else:
                        need = strength_steel(beam, m, tension)
                        strength[face] = max(strength[face], need)
                        governs = "strength"
                    if need > best[face][0]:
                        best[face] = (need, governs)
                if s.kind == "service":
                    continue
                shear = abs(f["V3"][end]) * to_n
                row.shear = max(row.shear, shear)
                vc = concrete_shear(beam, tension)
                gamma = (
                    None if s.kind == "peak" else _gamma(s, by_name, element_id, end, shear / to_n)
                )
                vs = stirrup_shear(beam, shear, vc, gamma)
                if vs > vs_cap:
                    row.errors.append(
                        f"'{s.name}': the stirrups would carry more than 8 √f'c bw d "
                        "(11.4.7.9): the web is too small."
                    )
                    continue
                av_s = vs / (beam.stirrup_fy * beam.depth)
                if shear > 0.5 * PHI_SHEAR * vc:
                    av_s = max(av_s, av_s_min)
                spacing = stirrup_spacing_limit(beam, vs)
                if av_s > 0.0:
                    spacing = min(spacing, beam.stirrup_area / av_s)
                least_spacing = min(least_spacing, spacing)
    for face in ("bottom", "top"):
        need, governs = best[face]
        if need > 0.0:
            least = minimum_flexural_steel(beam, strength[face])
            if least > need:
                need, governs = least, "minimum"
        setattr(row, face, need)
        setattr(row, f"{face}_governs", governs)
    if least_spacing == math.inf:
        least_spacing = stirrup_spacing_limit(beam, 0.0)
    row.stirrup_spacing = least_spacing
    row.errors[:] = sorted(set(row.errors))


def _gamma(
    s: _Set, by_name: dict[str, list[_Set]], element_id: int, end: int, shear: float
) -> float:
    """Factored over unfactored shear at this end (both in project units); 1 without a
    service twin."""
    if s.twin is None:
        return 1.0
    twins = by_name.get(s.twin, [])
    values = [abs(t.forces[element_id]["V3"][end]) for t in twins if element_id in t.forces]
    service = max(values, default=0.0)
    if service <= 0.0:
        return math.inf
    return max(shear / service, 1e-9)


__all__ = ["BeamReport", "BeamRow", "BeamSettings", "has_beams", "tank_beam_design"]
