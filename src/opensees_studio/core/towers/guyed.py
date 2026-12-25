"""Guyed masts: a straight lattice mast held by guy levels (TIA-222-H).

The mast is :func:`opensees_studio.core.towers.plan.plan_tower`'s lattice with
the gust factor of a guyed mast (``Gh = 0.85``). Each guy level adds one guy per
leg, from the leg's joint at the level nearest its elevation out to an anchor
in the direction of that leg, ``anchor_radius`` from the mast's axis; guys of
several levels share an anchor when they reach the same point.

A guy is a co-rotational truss of extra-high-strength strand (EHS, 7 wires,
the table of openXtorre) that works in tension only: ``uniaxialMaterial
Elastic E 0 0`` wrapped in an ``InitStressMaterial`` with the initial tension
(a percentage of the breaking strength). ``E`` is Ernst's equivalent modulus
at that tension, ``E / (1 + (w Lh)² A E / (12 T0³))``, which counts the sag of
the guy under its own weight ``w`` over its horizontal projection ``Lh``, as
openXtorre does (``E`` 23,000 ksi). The initial tension is in the material, so
it acts in every case.

Wind on a guy (openXtorre): ``F = qz Gh 1.2 D L |wn| (wn · w)`` along the wind,
``wn`` the part of the wind's direction normal to the chord, ``qz`` at the
guy's mid height; half goes to the mast, half to the anchor. Half the guy's
weight goes to the mast in the dead load. Every case runs by Newton iteration
in load steps, and every combination is a case of its own (the guys do not
superpose).

Pure: no Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from opensees_studio.core.lattice_tower import LatticeTowerSpec
from opensees_studio.core.number_format import format_number
from opensees_studio.core.towers.plan import (
    TowerError,
    TowerLoads,
    TowerPlan,
    _direction,
    merged_nodal_loads,
    plan_tower,
)
from opensees_studio.core.towers.seismic_plan import add_tia_seismic, joint_weights
from opensees_studio.core.towers.tia_ice import ICE_DENSITY, ice_area, ice_thickness
from opensees_studio.core.towers.tia_seismic import guyed_period
from opensees_studio.core.towers.tia_wind import (
    FT,
    MPH,
    PSF,
    gust_factor,
    ke,
    kz,
    kzt_method1,
    velocity_pressure,
    wind_directions,
)
from opensees_studio.core.units import UnitSystem, length_scale, stress_scale
from opensees_studio.core.warehouse import force_from_kn, portable

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

_IN = 0.0254
_LB = 4.4482216152605
_LB_FT = _LB / 0.3048
#: Elastic modulus of a strand, 23,000 ksi, in Pa.
STRAND_E = 23000.0 * 6.894757293168e6
#: Force coefficient of a guy (openXtorre).
GUY_CF = 1.2
#: The guys' groups are named this and their strand (``Guys EHS 1/2``).
GUY_GROUP_PREFIX = "Guys"
#: The same name in English and as the Spanish interface gives it.
GUY_GROUP_PREFIXES = ("Guys", "Vientos")
#: Resistance factor of a guy on its breaking strength (TIA-222-H 4.9.7, openXtorre).
PHI_GUY = 0.6
#: Load steps of every case of a guyed mast.
GUYED_STEPS = 10


@dataclass(frozen=True)
class Strand:
    """An EHS strand: diameter (m), breaking strength (N), weight (N/m)."""

    name: str
    diameter: float
    breaking: float
    weight: float

    @property
    def area(self) -> float:
        """Metallic area, ``0.60 d²`` (m²)."""
        return 0.60 * self.diameter**2


#: Extra-high-strength 7-wire strand: (name, d in, breaking lb, weight lb/ft).
_EHS = (
    ("EHS 1/4", 0.25, 6650.0, 0.121),
    ("EHS 5/16", 0.3125, 11200.0, 0.205),
    ("EHS 3/8", 0.375, 15400.0, 0.273),
    ("EHS 7/16", 0.4375, 20800.0, 0.399),
    ("EHS 1/2", 0.5, 26900.0, 0.517),
    ("EHS 9/16", 0.5625, 35000.0, 0.671),
    ("EHS 5/8", 0.625, 42400.0, 0.813),
    ("EHS 3/4", 0.75, 58300.0, 1.155),
    ("EHS 7/8", 0.875, 79700.0, 1.581),
    ("EHS 1", 1.0, 104500.0, 2.073),
)

STRANDS: dict[str, Strand] = {
    name: Strand(name, d * _IN, breaking * _LB, weight * _LB_FT)
    for name, d, breaking, weight in _EHS
}


@dataclass(frozen=True)
class GuyLevel:
    """One level of guys. Lengths in project units."""

    elevation: float
    anchor_radius: float
    strand: str = "EHS 1/2"
    initial_tension: float = 10.0
    """Percent of the breaking strength."""
    anchor_elevation: float = 0.0
    """Of the anchors, from the base of the mast."""


def ernst_modulus(e: float, area: float, weight: float, span: float, tension: float) -> float:
    """Ernst's equivalent modulus of a guy at ``tension`` (any consistent units).

    ``E / (1 + (w Lh)² A E / (12 T³))``, the secant modulus between equal
    tensions of openXtorre's ``Ancla::modulo``.
    """
    if tension <= 0.0:
        raise TowerError("A guy needs a positive initial tension.")
    wl = weight * span
    return e / (1.0 + wl * wl * area * e / (12.0 * tension**3))


@dataclass
class GuyedPlan:
    mast: TowerPlan
    guys: list[int]
    """Element ids of the guys."""
    anchors: list[int]
    """Node ids of the anchors."""
    tensions: dict[int, float]
    """Guy element id -> initial tension, in the project's force unit."""

    @property
    def model(self) -> Any:
        return self.mast.model

    @property
    def wind(self) -> Any:
        return self.mast.wind


def plan_guyed(
    project: Project,
    spec: LatticeTowerSpec,
    guys: Sequence[GuyLevel],
    *,
    sections: Mapping[str, int | None] | None = None,
    loads: TowerLoads | None = None,
    group_names: Mapping[str, str] | None = None,
) -> GuyedPlan:
    """Plan a guyed mast for ``project`` without changing it."""
    from opensees_studio.core.combination_cases import analysed_combinations
    from opensees_studio.core.geometry.elements import CorotTrussElement
    from opensees_studio.core.geometry.node import Node
    from opensees_studio.core.groups import Group
    from opensees_studio.core.loads import NodalLoad
    from opensees_studio.core.materials import ElasticUniaxial
    from opensees_studio.core.materials.library import InitStressMaterial

    if not guys:
        raise TowerError("A guyed mast needs at least one level of guys.")
    if spec.taper_height > 0.0 or not math.isclose(spec.base_width, spec.top_width):
        raise TowerError("A guyed mast is straight: give it the same base and top width.")
    for level in guys:
        if level.strand not in STRANDS:
            raise TowerError(f"Unknown strand {level.strand!r}.")
        if not 0.0 < level.elevation <= spec.height + 1e-9:
            raise TowerError("Every guy level must be on the mast.")
        if level.anchor_radius <= spec.base_width:
            raise TowerError("The anchors must stand outside the mast.")
        if not 0.0 < level.initial_tension < 100.0:
            raise TowerError("The initial tension is a percentage of the breaking strength.")

    names = dict(group_names or {})
    mast = plan_tower(
        project,
        spec,
        sections=sections,
        loads=loads,
        group_names=names,
        guyed=True,
        guy_elevations=[level.elevation for level in guys],
    )
    model = mast.model
    tower = mast.tower
    units = project.meta.units
    metres = length_scale(units, UnitSystem.SI_M_N)
    pascal = stress_scale(UnitSystem.SI_M_N, units)
    newton = force_from_kn(1e-3, units)
    levels = spec.levels()
    ox, oy, oz = spec.origin

    next_node = max([n.id for n in project.nodes] + [n.id for n in model.nodes], default=0) + 1
    next_element = (
        max([e.id for e in project.elements] + [e.id for e in model.elements], default=0) + 1
    )
    next_material = max([m.id for m in project.materials], default=0) + 1
    anchors: dict[tuple[float, float, float], int] = {}
    anchor_nodes: list[Any] = []
    guy_ids: list[int] = []
    tensions: dict[int, float] = {}
    #: (mast node, anchor xyz in m, strand) per guy, for the loads.
    chords: list[tuple[int, tuple[float, ...], tuple[float, ...], Strand]] = []
    nodes = {n.id: n for n in model.nodes}

    for level in guys:
        strand = STRANDS[level.strand]
        k = min(range(len(levels)), key=lambda i: abs(levels[i] - level.elevation))
        tension = level.initial_tension / 100.0 * strand.breaking
        for node_id in tower.leg_nodes[k]:
            node = nodes[node_id]
            dx, dy = node.coords[0] - ox, node.coords[1] - oy
            r = math.hypot(dx, dy)
            xyz = (
                portable(ox + dx / r * level.anchor_radius),
                portable(oy + dy / r * level.anchor_radius),
                portable(oz + level.anchor_elevation),
            )
            if xyz not in anchors:
                anchors[xyz] = next_node
                anchor_nodes.append(
                    Node(id=next_node, coords=xyz, restraint=(True, True, True, True, True, True))
                )
                next_node += 1
            top = tuple(c * metres for c in node.coords)
            bottom = tuple(c * metres for c in xyz)
            span = math.hypot(top[0] - bottom[0], top[1] - bottom[1])
            e_eq = ernst_modulus(STRAND_E, strand.area, strand.weight, span, tension)
            elastic = ElasticUniaxial(
                id=next_material,
                name=f"Guy {level.strand} E {format_number(e_eq / 1e9)} GPa",
                E=portable(e_eq * pascal),
                Eneg=0.0,
            )
            stressed = InitStressMaterial(
                id=next_material + 1,
                name=f"Guy {level.strand} T0 {format_number(tension / 1000.0)} kN",
                material_id=elastic.id,
                initStress=portable(tension / strand.area * pascal),
            )
            next_material += 2
            model.materials.extend([elastic, stressed])
            element = CorotTrussElement(
                id=next_element,
                nodes=(node_id, anchors[xyz]),
                area=portable(strand.area / metres**2),
                material_id=stressed.id,
            )
            model.elements.append(element)
            guy_ids.append(element.id)
            tensions[element.id] = portable(tension * newton)
            chords.append((node_id, top, bottom, strand))
            next_element += 1
    model.nodes.extend(anchor_nodes)
    first_group = max([g.id for g in project.groups] + [g.id for g in model.groups], default=0)
    by_strand: dict[str, list[int]] = {}
    for element_id, (_node, _top, _bottom, strand) in zip(guy_ids, chords, strict=True):
        by_strand.setdefault(strand.name, []).append(element_id)
    for k, (name, ids) in enumerate(by_strand.items(), start=1):
        model.groups.append(
            Group(
                id=first_group + k,
                name=f"{names.get('guys', GUY_GROUP_PREFIX)} {name}",
                element_ids=ids,
                node_ids=[n.id for n in anchor_nodes] if k == 1 else [],
                colour="#7f7f7f",
            )
        )

    # Half the weight of every guy hangs on the mast.
    dead_id = _dead_pattern_id([*project.load_patterns, *model.patterns])
    weights = [
        NodalLoad(
            node_id=mast_node,
            forces=(
                0.0,
                0.0,
                portable(-0.5 * strand.weight * math.dist(top, bottom) * newton),
                0.0,
                0.0,
                0.0,
            ),
        )
        for mast_node, top, bottom, strand in chords
    ]
    if dead_id is not None:
        model.pattern_loads.append((dead_id, "nodal_loads", merged_nodal_loads(weights)))

    wind = loads.wind if loads is not None else None
    ice = loads.ice if loads is not None else None
    if wind is not None:
        gh = gust_factor(spec.height * metres / FT, guyed=True)
        site = ke(wind.site_elevation / FT)

        def kzt_at(z_ft: float) -> float:
            return kzt_method1(
                z_ft, wind.exposure, wind.topographic_category, wind.crest_height / FT
            )

        def ice_on(top: tuple[float, ...], bottom: tuple[float, ...]) -> float:
            """Design ice thickness at the guy's mid-height, m."""
            if ice is None or mast.ice_pattern_id is None:
                return 0.0
            z_ft = max((top[2] + bottom[2]) / 2.0 - oz * metres, 0.0) / FT
            return ice_thickness(ice.thickness, z_ft, ice.risk_category, kzt_at(z_ft))

        if mast.ice_pattern_id is not None:
            # Half the weight of the ice on every guy hangs on the mast too.
            ice_items = [
                NodalLoad(
                    node_id=mast_node,
                    forces=(
                        0.0,
                        0.0,
                        portable(
                            -0.5
                            * ICE_DENSITY
                            * ice_area(strand.diameter, ice_on(top, bottom))
                            * math.dist(top, bottom)
                            * newton
                        ),
                        0.0,
                        0.0,
                        0.0,
                    ),
                )
                for mast_node, top, bottom, strand in chords
            ]
            model.pattern_loads.append(
                (mast.ice_pattern_id, "nodal_loads", merged_nodal_loads(ice_items))
            )
        for run in mast.runs:
            w = _direction(run.azimuth)
            items = []
            for mast_node, top, bottom, strand in chords:
                length = math.dist(top, bottom)
                e = [(b - t) / length for t, b in zip(top, bottom, strict=True)]
                we = w[0] * e[0] + w[1] * e[1]
                wn = (w[0] - we * e[0], w[1] - we * e[1], -we * e[2])
                sine = math.sqrt(sum(c * c for c in wn))
                z_ft = max((top[2] + bottom[2]) / 2.0 - oz * metres, 0.0) / FT
                qz = (
                    velocity_pressure(
                        kz(z_ft, wind.exposure),
                        kzt_at(z_ft),
                        site,
                        run.speed / MPH,
                        service=run.kind == "service",
                    )
                    * PSF
                )
                diameter = strand.diameter
                if run.kind == "ice":
                    diameter += 2.0 * ice_on(top, bottom)
                along = (
                    0.5
                    * qz
                    * gh
                    * GUY_CF
                    * diameter
                    * length
                    * sine
                    * (wn[0] * w[0] + wn[1] * w[1])
                )
                f = along * newton
                items.append(
                    NodalLoad(
                        node_id=mast_node,
                        forces=(portable(f * w[0]), portable(f * w[1]), 0.0, 0.0, 0.0, 0.0),
                    )
                )
            model.pattern_loads.append((run.pattern_id, "nodal_loads", merged_nodal_loads(items)))

    seismic = loads.seismic if loads is not None else None
    if seismic is not None and dead_id is not None:
        import copy

        scratch = project.model_copy(deep=True)
        copy.deepcopy(model).apply(scratch)
        joint_loads = joint_weights(scratch, model, [e.id for e in tower.elements], dead_id)

        def period(_weights: dict[int, float]) -> tuple[float, str]:
            return guyed_period(spec.height * metres / FT), "TIA-222-H 2.7.7.1.3.4"

        try:
            seismic_summary = add_tia_seismic(
                project,
                scratch,
                model,
                seismic=seismic,
                weights=joint_loads,
                base_elevation=oz,
                azimuths=[az for _d, az in wind_directions(spec.legs)],
                period=period,
                pole=False,
                dead_id=dead_id,
            )
        except ValueError as exc:
            raise TowerError(str(exc)) from exc
        mast.seismic = seismic_summary

    # The guys do not superpose: every case is a Newton analysis in steps, every
    # combination a case of its own.
    for case in model.cases:
        case.algorithm = "Newton"
        case.n_steps = GUYED_STEPS
        case.load_factor_increment = 1.0 / GUYED_STEPS
    analysed = analysed_combinations(
        list(project.analyses) + list(model.cases),
        model.combinations,
        first_case_id=max([c.id for c in project.analyses] + [c.id for c in model.cases], default=0)
        + 1,
    )
    model.cases.extend(analysed.cases)
    model.combinations = analysed.combinations
    model.notes.extend(analysed.notes)
    model.notes.append(
        f"{len(guy_ids)} guys on {len(guys)} level(s), {len(anchor_nodes)} anchor(s): "
        "tension-only co-rotational trusses with their initial tension and Ernst's modulus; "
        "every case runs by Newton iteration and every combination is a case of its own."
    )
    return GuyedPlan(mast, guy_ids, [n.id for n in anchor_nodes], tensions)


def _dead_pattern_id(patterns: Sequence[Any]) -> int | None:
    """The self-weight pattern, the project's or the one the mast's plan adds."""
    from opensees_studio.core.loads import PlainLoadPattern

    dead = next((p for p in patterns if isinstance(p, PlainLoadPattern) and p.self_weight), None)
    return dead.id if dead is not None else None


__all__ = [
    "GUYED_STEPS",
    "GUY_GROUP_PREFIX",
    "GUY_GROUP_PREFIXES",
    "PHI_GUY",
    "STRANDS",
    "GuyLevel",
    "GuyedPlan",
    "Strand",
    "ernst_modulus",
    "plan_guyed",
]
