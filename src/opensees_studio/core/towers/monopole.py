"""Monopoles: a tapered round or polygonal steel pole with TIA-222-H wind.

:func:`plan_monopole` changes nothing; it returns a
:class:`~opensees_studio.core.generated.GeneratedModel` like
:func:`core.towers.plan.plan_tower`.

The pole is a stack of **segments** (shafts), each tapering linearly from its
bottom to its top diameter (across flats for a polygon) with one wall
thickness; a segment slips ``lap`` over the one below, so its visible part
starts at the top of the one below (as openXtorre takes it). The stick is cut
into members no longer than ``element_length``, each with an elastic section
of its mid-height diameter, with ``PDelta`` transformations and a fixed base.

Polygon properties (``n`` sides, outside width across flats ``d``, wall
``t``): with the mid-wall apothem ``a = (d - t)/2`` and side ``s = 2 a
tan(π/n)``, ``A = n s t``, ``I = n t (a² s + s³/12)/2`` (both axes), ``J = 4
Am² t / (n s) = n s a² t``. A round pole (``sides`` 0) is a tube.

Wind (TIA-222-H 2.6): on every member ``qz Gh CF D L`` with ``Kd = 0.95``,
``Gh = 1.10`` and ``CF`` of tables 2-8a/2-8b by ``C = √(Kzt Kz Ke) V D``
(2-8a when there are feed lines outside the pole), half to each end; feed
lines add their EPA, appurtenances ``qz Gh Ka EPA`` at the nearest joint.
The wind blows along +Y (0°) and along +X (90°). The combinations are those
of TIA-222-H 2.3.2, each solved as a Newton case of its own
(``core.combination_cases``) so the P-Delta of the pole is in every one.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from opensees_studio.core.generated import GeneratedModel
from opensees_studio.core.geometry.elements import ElasticBeamColumn
from opensees_studio.core.geometry.node import Node
from opensees_studio.core.number_format import format_number
from opensees_studio.core.towers.plan import (
    TowerError,
    TowerLoads,
    add_planned_case,
    add_tia_combinations,
    check_loads,
    dead_pattern,
    merged_nodal_loads,
    unique_names,
)
from opensees_studio.core.towers.seismic_plan import SeismicSummary, add_tia_seismic, joint_weights
from opensees_studio.core.towers.tia_ice import ICE_DENSITY, ice_area, ice_importance, ice_thickness
from opensees_studio.core.towers.tia_seismic import cantilever_deflections, rayleigh_period
from opensees_studio.core.towers.tia_wind import (
    FT,
    MPH,
    PSF,
    appurtenance_epa,
    gust_factor,
    ke,
    kz,
    kzt_method1,
    pole_cf,
    velocity_pressure,
)
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.core.warehouse import force_from_kn, portable

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

#: Number of sides a pole can have (0: round).
POLE_SIDES = (0, 8, 12, 16, 18)

POLE_COLOUR = "#1f4e79"

_FIXED = (True, True, True, True, True, True)
_FREE = (False, False, False, False, False, False)


@dataclass(frozen=True)
class PoleSegment:
    """One shaft of the pole, lengths in project units."""

    length: float
    bottom_diameter: float
    top_diameter: float
    thickness: float
    lap: float = 0.0
    """How far it slips over the segment below (0 for the bottom one)."""


@dataclass(frozen=True)
class MonopoleSpec:
    segments: tuple[PoleSegment, ...]
    """From the base up."""
    sides: int = 12
    element_length: float = 1.5
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0)

    def elevations(self) -> list[tuple[float, float]]:
        """``(bottom, top)`` of every segment above the base."""
        out: list[tuple[float, float]] = []
        for k, segment in enumerate(self.segments):
            bottom = 0.0 if k == 0 else out[-1][1] - segment.lap
            out.append((portable(bottom), portable(bottom + segment.length)))
        return out

    @property
    def height(self) -> float:
        return self.elevations()[-1][1] if self.segments else 0.0

    def check(self) -> None:
        if self.sides not in POLE_SIDES:
            raise TowerError("A pole is round (0 sides) or has 8, 12, 16 or 18 sides.")
        if not self.segments:
            raise TowerError("Give the pole at least one segment.")
        if self.element_length <= 0.0:
            raise TowerError("The member length must be positive.")
        below: PoleSegment | None = None
        for k, s in enumerate(self.segments, start=1):
            if s.length <= 0.0 or s.thickness <= 0.0:
                raise TowerError(f"Segment {k}: give a positive length and wall thickness.")
            if min(s.bottom_diameter, s.top_diameter) <= 2.0 * s.thickness:
                raise TowerError(f"Segment {k}: the diameter must exceed twice the wall.")
            if s.top_diameter > s.bottom_diameter + 1e-12:
                raise TowerError(f"Segment {k}: the top cannot be wider than the bottom.")
            if k == 1 and s.lap != 0.0:
                raise TowerError("The bottom segment has no lap.")
            if below is not None and not 0.0 <= s.lap < min(s.length, below.length):
                raise TowerError(f"Segment {k}: the lap must be shorter than both segments.")
            below = s


def pole_properties(sides: int, d: float, t: float) -> tuple[float, float, float]:
    """``(A, I, J)`` of a round (``sides`` 0) or regular polygonal tube."""
    if sides == 0:
        di = d - 2.0 * t
        inertia = math.pi * (d**4 - di**4) / 64.0
        return math.pi * (d * d - di * di) / 4.0, inertia, 2.0 * inertia
    n = float(sides)
    a = (d - t) / 2.0
    side = 2.0 * a * math.tan(math.pi / n)
    area = n * side * t
    inertia = n * t * (a * a * side + side**3 / 12.0) / 2.0
    return area, inertia, n * side * a * a * t


@dataclass
class Monopole:
    spec: MonopoleSpec
    nodes: list[Node]
    elements: list[ElasticBeamColumn]
    sections: list[Any]
    diameters: dict[int, float] = field(default_factory=dict)
    """Element id -> its mid-height diameter, project units."""


def build_monopole(
    spec: MonopoleSpec,
    project: Project,
    *,
    first_node_id: int,
    first_element_id: int,
    first_section_id: int,
) -> Monopole:
    """Joints, members and their sections (made of the project's default steel)."""
    from opensees_studio.core.default_materials import find_default_material
    from opensees_studio.core.section_materials import linked
    from opensees_studio.core.sections import ElasticSection, PipeShape, PolygonShape
    from opensees_studio.core.units import stress_scale

    spec.check()
    units = project.meta.units
    e = 200e9 * stress_scale(UnitSystem.SI_M_N, units)
    material = find_default_material(project)
    ox, oy, oz = spec.origin
    nodes = [Node(id=first_node_id, coords=(ox, oy, oz), restraint=_FIXED)]
    elements: list[ElasticBeamColumn] = []
    sections: list[Any] = []
    diameters: dict[int, float] = {}
    z = 0.0
    for segment, (bottom, top) in zip(spec.segments, spec.elevations(), strict=True):
        pieces = max(math.ceil((top - z) / spec.element_length - 1e-9), 1)
        start = z
        for k in range(pieces):
            z0 = start + (top - start) * k / pieces
            z1 = start + (top - start) * (k + 1) / pieces
            zm = (z0 + z1) / 2.0
            d = portable(
                segment.bottom_diameter
                + (segment.top_diameter - segment.bottom_diameter) * (zm - bottom) / segment.length
            )
            area, inertia, torsion = pole_properties(spec.sides, d, segment.thickness)
            section = ElasticSection(
                id=first_section_id + len(sections),
                name=f"Pole {format_number(d)}x{format_number(segment.thickness)} "
                f"z {format_number(portable(zm))}",
                E=e,
                A=portable(area),
                Iz=portable(inertia),
                Iy=portable(inertia),
                G=e / 2.6,
                J=portable(torsion),
                shape=(
                    PipeShape(od=d, t=segment.thickness)
                    if spec.sides == 0
                    else PolygonShape(sides=spec.sides, d=d, t=segment.thickness)
                ),
            )
            if material is not None:
                section = linked(section, material, units)
            sections.append(section)
            node = Node(id=nodes[-1].id + 1, coords=(ox, oy, portable(oz + z1)), restraint=_FREE)
            nodes.append(node)
            element = ElasticBeamColumn(
                id=first_element_id + len(elements),
                nodes=(nodes[-2].id, node.id),
                section_id=section.id,
                geom_transf="PDelta",
                auto_mesh=False,
            )
            elements.append(element)
            diameters[element.id] = d
        z = top
    return Monopole(spec, nodes, elements, sections, diameters)


@dataclass
class MonopolePlan:
    pole: Monopole
    model: GeneratedModel = field(default_factory=GeneratedModel)
    wind: dict[str, float] = field(default_factory=dict)
    """Case name -> wind on the pole and its feed lines, N."""
    seismic: SeismicSummary | None = None


def plan_monopole(
    project: Project,
    spec: MonopoleSpec,
    *,
    loads: TowerLoads | None = None,
    group_name: str = "Pole",
) -> MonopolePlan:
    """Plan ``spec`` for ``project`` without changing it.

    Raises:
        TowerError: when the project is not a 3D frame model or the numbers do
            not describe a pole.
    """
    from opensees_studio.core.combination_cases import analysed_combinations
    from opensees_studio.core.defaults import make_load_cases
    from opensees_studio.core.groups import Group
    from opensees_studio.core.loads import NodalLoad

    if (project.ndm, project.ndf) != (3, 6):
        raise TowerError(
            "A tower needs a 3D frame model (ndm = 3, ndf = 6); this project is "
            f"ndm = {project.ndm}, ndf = {project.ndf}."
        )
    scratch = project.model_copy(deep=True)
    pole = build_monopole(
        spec,
        project,
        first_node_id=project.next_node_id(),
        first_element_id=project.next_element_id(),
        first_section_id=project.next_section_id(),
    )
    taken = {g.name for g in project.groups}
    name, k = group_name, 2
    while name in taken:
        name, k = f"{group_name} ({k})", k + 1
    group = Group(
        id=scratch.next_group_id(),
        name=name,
        element_ids=[e.id for e in pole.elements],
        colour=POLE_COLOUR,
    )
    model = GeneratedModel(
        sections=pole.sections,
        nodes=pole.nodes,
        elements=pole.elements,
        groups=[group],
        workspace="tower",
    )
    plan = MonopolePlan(pole=pole, model=model)
    scratch.sections.extend(pole.sections)
    scratch.nodes.extend(pole.nodes)
    scratch.elements.extend(pole.elements)
    scratch.groups.append(group)
    height = spec.height
    model.notes.append(
        f"Monopole {format_number(height)} high, "
        + (f"{spec.sides} sides" if spec.sides else "round")
        + f", {len(spec.segments)} segment(s): {len(pole.elements)} members (P-Delta)."
    )
    if loads is None:
        return plan

    check_loads(loads, height)
    units = project.meta.units
    metres = length_scale(units, UnitSystem.SI_M_N)
    oz = spec.origin[2]
    heights = [n.coords[2] - oz for n in pole.nodes]

    def nearest(elevation: float) -> int:
        return min(range(len(heights)), key=lambda i: abs(heights[i] - elevation))

    def at(index: int, fx: float, fy: float, fz: float) -> NodalLoad:
        return NodalLoad(
            node_id=pole.nodes[index].id,
            forces=(portable(fx), portable(fy), portable(fz), 0.0, 0.0, 0.0),
        )

    dead = dead_pattern(project, scratch, model)
    gravity: list[Any] = []
    for item in loads.appurtenances:
        weight = force_from_kn(item.weight * item.count, units)
        gravity.append(at(nearest(item.elevation), 0.0, 0.0, -weight))
    for line in loads.feed_lines:
        for i in range(len(pole.elements)):
            length = max(min(heights[i + 1], line.top) - max(heights[i], line.bottom), 0.0)
            if length > 0.0:
                w = force_from_kn(line.weight * length * metres, units) / 2.0
                gravity += [at(i, 0.0, 0.0, -w), at(i + 1, 0.0, 0.0, -w)]
    if gravity:
        model.pattern_loads.append((dead.id, "nodal_loads", merged_nodal_loads(gravity)))

    strength: list[tuple[str, int]] = []
    service: list[tuple[str, int]] = []
    iced: list[tuple[str, int]] = []
    ice_case: int | None = None
    wind = loads.wind
    ice = loads.ice
    if ice is not None and wind is None:
        raise TowerError("Ice needs the wind of the site (exposure and topography).")
    if ice is not None and (ice.thickness < 0.0 or ice.speed <= 0.0):
        raise TowerError("Give the ice a thickness and a wind speed with ice.")
    if ice is not None and (ice.thickness == 0.0 or ice_importance(ice.risk_category) == 0.0):
        model.notes.append("No ice: risk category I or no thickness (TIA-222-H table 2-3).")
        ice = None
    if wind is not None:
        if wind.speed <= 0.0:
            raise TowerError("The basic wind speed must be positive.")
        gh = gust_factor(height * metres / FT, pole=True)
        site = ke(wind.site_elevation / FT)
        outside_lines = any(line.epa > 0.0 for line in loads.feed_lines)
        runs: list[tuple[str, float, str]] = [
            (f"WIND {format_number(az)}°", az, "strength") for az in (0.0, 90.0)
        ]
        if ice is not None:
            runs += [(f"WIND ICE {format_number(az)}°", az, "ice") for az in (0.0, 90.0)]
        if wind.service_speed:
            runs += [(f"WIND SERVICE {format_number(az)}°", az, "service") for az in (0.0, 90.0)]
        bases = [base for base, _az, _k in runs] + (["ICE"] if ice is not None else [])
        names = unique_names(scratch, bases)
        series, patterns, cases = make_load_cases(scratch, names)

        def factors(z_m: float) -> tuple[float, float]:
            z_ft = z_m / FT
            k_zt = kzt_method1(
                z_ft, wind.exposure, wind.topographic_category, wind.crest_height / FT
            )
            return kz(z_ft, wind.exposure), k_zt

        def ice_at(z_m: float) -> float:
            """Design ice thickness at ``z_m`` above the base, m."""
            if ice is None:
                return 0.0
            return ice_thickness(ice.thickness, z_m / FT, ice.risk_category, factors(z_m)[1])

        for (base, azimuth, kind), name, one_series, pattern, case in zip(
            runs, names, series, patterns, cases, strict=False
        ):
            add_planned_case(scratch, model, one_series, pattern, case)
            {"strength": strength, "service": service, "ice": iced}[kind].append((base, case.id))
            is_service = kind == "service"
            with_ice = kind == "ice"
            speed = {
                "strength": wind.speed,
                "service": wind.service_speed or 0.0,
                "ice": ice.speed if ice is not None else 0.0,
            }[kind]
            v_mph = speed / MPH
            ux, uy = math.sin(math.radians(azimuth)), math.cos(math.radians(azimuth))

            def pressure(z_m: float, v: float = v_mph, s: bool = is_service) -> float:
                k_z, k_zt = factors(z_m)
                return velocity_pressure(k_z, k_zt, site, v, pole=True, service=s) * PSF

            items: list[Any] = []
            total = 0.0
            for i, element in enumerate(pole.elements):
                z0, z1 = heights[i] * metres, heights[i + 1] * metres
                zm = (z0 + z1) / 2.0
                d = pole.diameters[element.id] * metres
                if with_ice:
                    d += 2.0 * ice_at(zm)
                k_z, k_zt = factors(zm)
                c = math.sqrt(k_zt * k_z * site) * v_mph * d / FT
                cf = pole_cf(spec.sides, c, with_lines=outside_lines, ice=with_ice)
                epa = cf * d * (z1 - z0)
                for line in loads.feed_lines:
                    overlap = min(z1, line.top * metres) - max(z0, line.bottom * metres)
                    per_metre = line.epa_ice if with_ice and line.epa_ice is not None else line.epa
                    epa += line.ka * per_metre * max(overlap, 0.0)
                force = pressure(zm) * gh * epa
                total += force
                f = force_from_kn(force / 1000.0, units) / 2.0
                items += [at(i, f * ux, f * uy, 0.0), at(i + 1, f * ux, f * uy, 0.0)]
            for item in loads.appurtenances:
                front, side = item.epa_with_ice() if with_ice else (item.epa_front, item.epa_side)
                epa = appurtenance_epa(
                    front, side, azimuth - item.azimuth, ka=item.ka, count=item.count
                )
                f = force_from_kn(pressure(item.elevation * metres) * gh * epa / 1000.0, units)
                items.append(at(nearest(item.elevation), f * ux, f * uy, 0.0))
            model.pattern_loads.append((pattern.id, "nodal_loads", merged_nodal_loads(items)))
            plan.wind[name] = total
        if ice is not None:
            add_planned_case(scratch, model, series[-1], patterns[-1], cases[-1])
            ice_case = cases[-1].id
            weights: list[Any] = []
            for i, element in enumerate(pole.elements):
                z0, z1 = heights[i] * metres, heights[i + 1] * metres
                d = pole.diameters[element.id] * metres
                weight = ICE_DENSITY * ice_area(d, ice_at((z0 + z1) / 2.0)) * (z1 - z0)
                w = force_from_kn(weight / 2000.0, units)
                weights += [at(i, 0.0, 0.0, -w), at(i + 1, 0.0, 0.0, -w)]
            for item in loads.appurtenances:
                weight = force_from_kn(item.ice_weight * item.count, units)
                weights.append(at(nearest(item.elevation), 0.0, 0.0, -weight))
            for line in loads.feed_lines:
                for i in range(len(pole.elements)):
                    length = max(min(heights[i + 1], line.top) - max(heights[i], line.bottom), 0.0)
                    if length > 0.0 and line.ice_weight > 0.0:
                        w = force_from_kn(line.ice_weight * length * metres, units) / 2.0
                        weights += [at(i, 0.0, 0.0, -w), at(i + 1, 0.0, 0.0, -w)]
            model.pattern_loads.append(
                (patterns[-1].id, "nodal_loads", merged_nodal_loads(weights))
            )
            model.notes.append(
                f"TIA-222-H ice: ti = {format_number(ice.thickness * 1000.0)} mm (risk category "
                f"{ice.risk_category}), {format_number(ice_at(height * metres) * 1000.0)} mm at "
                f"the top, Vi = {format_number(ice.speed)} m/s: the case ICE (Di) and a wind on "
                "ice per direction, 1.2D + 1.0Di + 1.0Wi."
            )
        model.notes.append(
            f"TIA-222-H wind on the pole: V = {format_number(wind.speed)} m/s, exposure "
            f"{wind.exposure.value}, Gh = {format_number(gh)}, along +Y (0°) and +X (90°)."
        )

    add_tia_combinations(project, scratch, model, dead.id, strength, service, iced, ice_case)
    if loads.seismic is not None:
        joint_loads = joint_weights(scratch, model, [e.id for e in pole.elements], dead.id)
        sections = {s.id: s for s in pole.sections}

        def period(weights: dict[int, float]) -> tuple[float, str]:
            levels = [n.coords[2] for n in pole.nodes]
            stiffness = [
                sections[e.section_id].E * sections[e.section_id].Iz for e in pole.elements
            ]
            forces = [weights.get(n.id, 0.0) for n in pole.nodes]
            deflections = cantilever_deflections(levels, stiffness, forces)
            t = rayleigh_period(forces, deflections, 9.80665 / metres)
            return t, "Rayleigh, the pole as a cantilever"

        try:
            plan.seismic = add_tia_seismic(
                project,
                scratch,
                model,
                seismic=loads.seismic,
                weights=joint_loads,
                base_elevation=oz,
                azimuths=[0.0, 90.0],
                period=period,
                pole=True,
                dead_id=dead.id,
            )
        except ValueError as exc:
            raise TowerError(str(exc)) from exc
    analysed = analysed_combinations(
        scratch.analyses + [c for c in model.cases if c not in scratch.analyses],
        model.combinations,
        first_case_id=scratch.next_analysis_id(),
    )
    model.cases.extend(analysed.cases)
    model.combinations = analysed.combinations
    model.notes.extend(analysed.notes)
    model.notes.append(
        "Each combination is a Newton case of its own with P-Delta members; Design → Tower "
        "Members (TIA-222-H) checks the shaft. Not generated: the twist limits of the "
        "antennas."
    )
    return plan


__all__ = [
    "POLE_SIDES",
    "Monopole",
    "MonopolePlan",
    "MonopoleSpec",
    "PoleSegment",
    "build_monopole",
    "plan_monopole",
    "pole_properties",
]
