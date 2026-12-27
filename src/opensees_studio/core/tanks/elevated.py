"""Cross-braced, column-supported elevated water tanks (AWWA D100-21 Sec. 4.4 and 13.3).

:func:`plan_elevated_tank` changes nothing; it returns a
:class:`~opensees_studio.core.generated.GeneratedModel` that
``commands.generated.insert_generated`` inserts as one undo step, or that a
script applies with ``GeneratedModel.apply``.

The tower:

* ``columns`` columns on a circle, ``base_radius`` at the foundation and
  ``top_radius`` at the tank (battered when they differ), column 1 on +X;
  continuous from the base (pinned) to the tank;
* ``panels`` equal panels; a strut between neighbouring columns at every
  level above the base (pinned at the columns, torsion kept);
* in every face of every panel two crossing rods, from the foot of each column
  to the head of the other, not joined where they cross, working in tension
  only (Sec. 13.1.3.1: tension-only bracing is what the standard covers);
* the tank: a ring between the column heads, spokes to the centre and a
  vertical line to the centroid of the water and of the shell, all of one
  stiff, weightless section (the shell and bottom are not modelled; they are
  designed by Sec. 4.5).

The loads (service level, the standard's λ factors applied):

* ``DEAD``: the members' self weight and the weight of the empty tank at the
  middle of its shell;
* ``WATER``: the water of a cylinder ``tank_diameter`` wide and
  ``water_depth`` deep (the heads of the tank are not counted), at its
  centroid;
* wind (Sec. 3.1.6) from four directions, the two main axes of the tower and
  their opposites: ``pw = qz G Cf ≥ 1,436 Cf`` on the tank (a moderately
  smooth cylinder) and on every member's projected area (``qz`` at its
  middle), the leeward struts shielded 50 % (3.1.6.7.1);
* earthquake (Sec. 13.2.8.1 and 13.3) from the same four directions:
  ``Ai = λE Sai IE / Ri`` with ``Ri = 3``, on the weight of every joint and of
  the water (all impulsive); ``Sai`` is the plateau ``SDS`` unless a period is
  given; and ``EQ V``, ``Av = 0.48 SDS`` on the same weights, combined ±0.40.

Combinations (ASD, Sec. 3.3.3 and 4.7): ``D + WATER``; each wind with the
tank empty and full; each earthquake with the tank full and ``± 0.4 EQ V``.
Every combination is a Newton case of its own (``core.combination_cases``),
because the rods work in tension only.

Not generated: the P-delta of three times the elastic drift (13.3.3.2), the
ductility check of the connections at 4/3 Fy of the rods (13.3.3.3), the
foundation under the rods' yield (13.3.3.4), a riser, the balcony and roof
loads (3.1.8), and wind on the roof and bottom of the tank.

No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from opensees_studio.core.generated import GeneratedModel
from opensees_studio.core.geometry.elements import ElasticBeamColumn
from opensees_studio.core.geometry.frame_options import EndRelease, FrameReleases
from opensees_studio.core.geometry.node import Node, Restraint6
from opensees_studio.core.number_format import format_number
from opensees_studio.core.tanks import awwa_d100 as d100
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.core.warehouse import force_from_kn, portable

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

#: Member groups: key -> label (translated by the caller).
TANK_GROUPS: dict[str, str] = {
    "columns": "Columns",
    "struts": "Struts",
    "rods": "Rods",
    "tank": "Tank",
}
TANK_GROUP_COLOURS: dict[str, str] = {
    "columns": "#1f4e79",
    "struts": "#548235",
    "rods": "#c55a11",
    "tank": "#7f7f7f",
}

#: AISC shapes the columns and struts take when no section is chosen (walls of
#: at least 1/4 in., Sec. 3.10.2).
DEFAULT_TANK_SHAPES: dict[str, str] = {"columns": "Pipe12STD", "struts": "Pipe5STD"}

#: Default rod diameter, 1 in. (25.4 mm); at least 3/4 in. (Sec. 3.10.4).
DEFAULT_ROD_DIAMETER = 25.4e-3

#: The stiff section of the tank, SI: area m², inertias m⁴.
_RIGID_AREA = 1.0
_RIGID_INERTIA = 1.0

_FREE: Restraint6 = (False, False, False, False, False, False)
_PINNED_BASE: Restraint6 = (True, True, True, False, False, False)
_FIXED_BASE: Restraint6 = (True, True, True, True, True, True)
_PINNED = EndRelease(released=("M2", "M3"))


class TankError(ValueError):
    """The tank or its loads cannot be planned."""


@dataclass(frozen=True)
class ElevatedTankSpec:
    """The geometry of a cross-braced elevated tank, in project units."""

    columns: int = 4
    base_radius: float = 4.0
    """Radius of the circle of the columns at the foundation."""
    top_radius: float = 3.0
    """Radius of the circle of the columns at the tank."""
    height: float = 20.0
    """From the top of the foundation to the tank (the column heads)."""
    panels: int = 3
    tank_diameter: float = 7.0
    tank_height: float = 6.0
    """Height of the container above the column heads."""
    water_depth: float = 5.5
    """Depth of water at the maximum operating level, above the column heads."""
    fixed_base: bool = False
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0)

    def check(self) -> None:
        if self.columns < 4:
            raise TankError("A cross-braced tank needs at least 4 columns (Eq 13-15).")
        if self.panels < 1:
            raise TankError("The tower needs at least one panel.")
        if min(self.base_radius, self.top_radius, self.height) <= 0.0:
            raise TankError("The radii and the height of the tower must be positive.")
        if self.top_radius > self.base_radius:
            raise TankError("The columns cannot spread out towards the tank.")
        if min(self.tank_diameter, self.tank_height) <= 0.0:
            raise TankError("The tank needs a diameter and a height.")
        if not 0.0 < self.water_depth <= self.tank_height:
            raise TankError("The water depth must be positive and within the tank.")
        if self.top_radius > self.tank_diameter / 2.0:
            raise TankError("The columns must meet the tank inside its diameter.")

    def radius_at(self, z: float) -> float:
        return self.base_radius + (self.top_radius - self.base_radius) * z / self.height

    def levels(self) -> list[float]:
        return [self.height * k / self.panels for k in range(self.panels + 1)]

    def column_angle(self, i: int) -> float:
        """Plan angle of column ``i`` (from 0), radians from +X."""
        return 2.0 * math.pi * i / self.columns

    def capacity(self, metres: float) -> float:
        """Water volume, m³ (the cylinder, ``metres`` m per project unit)."""
        return math.pi * (self.tank_diameter * metres) ** 2 / 4.0 * self.water_depth * metres


@dataclass(frozen=True)
class TankWind:
    """The wind of the site (Sec. 3.1.6)."""

    speed: float
    """Basic wind speed V, m/s."""
    exposure: str = "C"
    kzt: float = 1.0
    surface: str = "smooth"
    """Surface of the tank's shell in Table 3 (``smooth``, ``rough``, ``very rough``)."""


@dataclass(frozen=True)
class TankSeismic:
    """The earthquake of the site (Sec. 13.2)."""

    ss: float
    s1: float
    site_class: str = "D"
    risk_category: int = 4
    """IV by default (Sec. 3.1.1): water supply for fire suppression."""
    tl: float = 8.0
    period: float | None = None
    """``Ti`` in s; ``None`` takes the plateau ``SDS`` (the period is not known
    until the model is analysed)."""


@dataclass(frozen=True)
class TankLoads:
    """The loads of the tank."""

    tank_weight: float = 100.0
    """Weight of the empty tank (shell, bottom, roof, accessories), kN."""
    wind: TankWind | None = None
    seismic: TankSeismic | None = None


@dataclass
class ElevatedTank:
    """The joints and members of the tank's structure."""

    nodes: list[Node]
    elements: list[ElasticBeamColumn]
    members: dict[str, list[int]]
    column_feet: list[int]
    centre_node: int
    water_node: int
    shell_node: int


@dataclass
class TankSummary:
    """What the plan computed, for the wizard's last page and the notes."""

    capacity: float = 0.0
    """m³."""
    water_weight: float = 0.0
    """kN."""
    wind_base_shear: dict[str, float] = field(default_factory=dict)
    """Case name -> base shear, kN."""
    sds: float = 0.0
    sd1: float = 0.0
    ai: float = 0.0
    av: float = 0.0
    seismic_weight: float = 0.0
    """kN."""


@dataclass
class ElevatedTankPlan:
    """The tank and what the project gains with it."""

    tank: ElevatedTank
    model: GeneratedModel
    summary: TankSummary = field(default_factory=TankSummary)


def _rod_section(project: Project, section_id: int, diameter: float) -> Any:
    from opensees_studio.core.default_materials import find_default_material
    from opensees_studio.core.section_materials import linked
    from opensees_studio.core.sections import ElasticSection
    from opensees_studio.core.units import stress_scale

    units = project.meta.units
    m = length_scale(UnitSystem.SI_M_N, units)
    e = 200e9 * stress_scale(UnitSystem.SI_M_N, units)
    area = math.pi * diameter**2 / 4.0
    inertia = math.pi * diameter**4 / 64.0
    section = ElasticSection(
        id=section_id,
        name=f"Ø{format_number(diameter * 1000.0)} mm",
        E=e,
        G=e / 2.6,
        A=portable(area * m**2),
        Iz=portable(inertia * m**4),
        Iy=portable(inertia * m**4),
        J=portable(2.0 * inertia * m**4),
    )
    material = find_default_material(project)
    return linked(section, material, units) if material is not None else section


def _rigid_section(project: Project, section_id: int) -> Any:
    from opensees_studio.core.sections import ElasticSection
    from opensees_studio.core.units import stress_scale

    units = project.meta.units
    m = length_scale(UnitSystem.SI_M_N, units)
    e = 200e9 * stress_scale(UnitSystem.SI_M_N, units)
    return ElasticSection(
        id=section_id,
        name="Rigid",
        E=e,
        G=e / 2.6,
        A=portable(_RIGID_AREA * m**2),
        Iz=portable(_RIGID_INERTIA * m**4),
        Iy=portable(_RIGID_INERTIA * m**4),
        J=portable(_RIGID_INERTIA * m**4),
    )


def _sections(
    project: Project, scratch: Project, chosen: Mapping[str, int | None], rod_diameter: float
) -> tuple[dict[str, int], list[Any]]:
    from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
    from opensees_studio.core.default_materials import find_default_material
    from opensees_studio.core.section_materials import linked
    from opensees_studio.core.units import stress_scale

    units = project.meta.units
    existing = {s.id for s in project.sections}
    e = 200e9 * stress_scale(UnitSystem.SI_M_N, units)
    material = find_default_material(project)
    ids: dict[str, int] = {}
    new: list[Any] = []
    for kind in ("columns", "struts", "rods"):
        section_id = chosen.get(kind)
        if section_id is not None:
            if section_id not in existing:
                raise TankError(f"Section {section_id} ({kind}) is not in the project.")
            ids[kind] = int(section_id)
            continue
        if kind == "rods":
            if rod_diameter < d100.MIN_ROD_DIAMETER - 1e-12:
                raise TankError("Brace rods need a diameter of at least 3/4 in. (Sec. 3.10.4).")
            section = _rod_section(project, scratch.next_section_id(), rod_diameter)
        else:
            section = shape_to_elastic_section(
                get_shape(DEFAULT_TANK_SHAPES[kind]),
                elastic_modulus=e,
                shear_modulus=e / 2.6,
                section_id=scratch.next_section_id(),
                units=units,
                ndm=project.ndm,
                with_shear_areas=False,
            )
            if material is not None:
                section = linked(section, material, units)
        scratch.sections.append(section)
        new.append(section)
        ids[kind] = section.id
    rigid = _rigid_section(project, scratch.next_section_id())
    scratch.sections.append(rigid)
    new.append(rigid)
    ids["tank"] = rigid.id
    return ids, new


def build_elevated_tank(
    spec: ElevatedTankSpec,
    sections: Mapping[str, int],
    *,
    first_node_id: int = 1,
    first_element_id: int = 1,
) -> ElevatedTank:
    """Joints and members of ``spec`` (section ids by :data:`TANK_GROUPS` key)."""
    spec.check()
    ox, oy, oz = spec.origin
    nodes: list[Node] = []
    elements: list[ElasticBeamColumn] = []
    members: dict[str, list[int]] = {g: [] for g in TANK_GROUPS}
    counter = {"node": first_node_id, "element": first_element_id}

    def add_node(x: float, y: float, z: float, restraint: Restraint6 = _FREE) -> int:
        node_id = counter["node"]
        counter["node"] += 1
        point = (portable(ox + x), portable(oy + y), portable(oz + z))
        nodes.append(Node(id=node_id, coords=point, restraint=restraint))
        return node_id

    def add_element(group: str, i: int, j: int, *, pinned: bool = False, **extra: Any) -> None:
        element_id = counter["element"]
        counter["element"] += 1
        if pinned:
            extra["releases"] = FrameReleases(i=_PINNED, j=_PINNED)
        elements.append(
            ElasticBeamColumn(
                id=element_id,
                nodes=(i, j),
                section_id=int(sections[group]),
                auto_mesh=False,
                **extra,
            )
        )
        members[group].append(element_id)

    n = spec.columns
    base = _FIXED_BASE if spec.fixed_base else _PINNED_BASE
    grid: list[list[int]] = []
    for k, z in enumerate(spec.levels()):
        r = spec.radius_at(z)
        grid.append(
            [
                add_node(
                    r * math.cos(spec.column_angle(i)),
                    r * math.sin(spec.column_angle(i)),
                    z,
                    base if k == 0 else _FREE,
                )
                for i in range(n)
            ]
        )
    top = spec.height
    centre = add_node(0.0, 0.0, top)
    heights = sorted({spec.water_depth / 2.0, spec.tank_height / 2.0})
    stack = [add_node(0.0, 0.0, top + h) for h in heights]
    water_node = stack[heights.index(spec.water_depth / 2.0)]
    shell_node = stack[heights.index(spec.tank_height / 2.0)]

    for i in range(n):
        for k in range(spec.panels):
            add_element("columns", grid[k][i], grid[k + 1][i])
    for k in range(1, spec.panels + 1):
        if k == spec.panels:
            continue
        for i in range(n):
            add_element("struts", grid[k][i], grid[k][(i + 1) % n], pinned=True)
    for k in range(spec.panels):
        for i in range(n):
            j = (i + 1) % n
            add_element("rods", grid[k][i], grid[k + 1][j], tension_only=True)
            add_element("rods", grid[k][j], grid[k + 1][i], tension_only=True)
    for i in range(n):
        add_element("tank", grid[-1][i], grid[-1][(i + 1) % n])
        add_element("tank", grid[-1][i], centre)
    for a, b in itertools.pairwise([centre, *stack]):
        add_element("tank", a, b)
    return ElevatedTank(
        nodes=nodes,
        elements=elements,
        members=members,
        column_feet=list(grid[0]),
        centre_node=centre,
        water_node=water_node,
        shell_node=shell_node,
    )


def _widths(
    scratch: Project, ids: Mapping[str, int], metres: float
) -> dict[str, tuple[float, bool]]:
    """Group -> (width facing the wind in m, round) of its section."""
    from opensees_studio.core.towers.plan import member_width

    out: dict[str, tuple[float, bool]] = {}
    sections: dict[int, Any] = {s.id: s for s in scratch.sections}
    for kind in ("columns", "struts", "rods"):
        section = sections[ids[kind]]
        if kind == "rods" and getattr(section, "shape", None) is None:
            out[kind] = (math.sqrt(4.0 * section.A / math.pi) * metres, True)
            continue
        try:
            width, round_ = member_width(section)
        except ValueError as exc:
            raise TankError(str(exc)) from exc
        out[kind] = (width * metres, round_)
    return out


def plan_elevated_tank(
    project: Project,
    spec: ElevatedTankSpec,
    *,
    sections: Mapping[str, int | None] | None = None,
    rod_diameter: float = DEFAULT_ROD_DIAMETER,
    loads: TankLoads | None = None,
    group_names: Mapping[str, str] | None = None,
) -> ElevatedTankPlan:
    """Plan ``spec`` for ``project`` without changing it.

    Raises:
        TankError: when the project is not a 3D frame model or the numbers do
            not describe a tank.
    """
    from opensees_studio.core.combination_cases import analysed_combinations
    from opensees_studio.core.defaults import make_load_cases
    from opensees_studio.core.loads import NodalLoad
    from opensees_studio.core.member_groups import section_groups
    from opensees_studio.core.towers.plan import (
        add_planned_case,
        dead_pattern,
        merged_nodal_loads,
        unique_names,
    )
    from opensees_studio.core.towers.seismic_plan import joint_weights

    if (project.ndm, project.ndf) != (3, 6):
        raise TankError(
            "A tank needs a 3D frame model (ndm = 3, ndf = 6); this project is "
            f"ndm = {project.ndm}, ndf = {project.ndf}."
        )
    spec.check()
    scratch = project.model_copy(deep=True)
    ids, new_sections = _sections(project, scratch, dict(sections or {}), rod_diameter)
    tank = build_elevated_tank(
        spec,
        ids,
        first_node_id=project.next_node_id(),
        first_element_id=project.next_element_id(),
    )
    model = GeneratedModel(
        sections=new_sections, nodes=tank.nodes, elements=tank.elements, workspace="tank"
    )
    scratch.nodes.extend(tank.nodes)
    scratch.elements.extend(tank.elements)
    groups = section_groups(
        tank.members,
        elements=tank.elements,
        sections=scratch.sections,
        names={**TANK_GROUPS, **(group_names or {})},
        colours=TANK_GROUP_COLOURS,
        taken={g.name for g in project.groups},
        first_id=scratch.next_group_id(),
    )
    scratch.groups.extend(groups)
    model.groups.extend(groups)
    units = project.meta.units
    metres = length_scale(units, UnitSystem.SI_M_N)
    summary = TankSummary(capacity=spec.capacity(metres))
    summary.water_weight = summary.capacity * d100.WATER_DENSITY * d100.GRAVITY / 1000.0
    plan = ElevatedTankPlan(tank=tank, model=model, summary=summary)
    model.notes.append(
        f"Elevated tank on {spec.columns} columns, {spec.panels} panel(s), "
        f"{format_number(summary.capacity)} m³: {len(tank.elements)} members; the rods work "
        "in tension only."
    )
    if loads is None:
        return plan
    if loads.tank_weight < 0.0:
        raise TankError("The weight of the tank cannot be negative.")

    def nodal(node_id: int, fx: float, fy: float, fz: float) -> NodalLoad:
        return NodalLoad(node_id=node_id, forces=(fx, fy, fz, 0.0, 0.0, 0.0))

    dead = dead_pattern(project, scratch, model)
    if loads.tank_weight > 0.0:
        weight = force_from_kn(loads.tank_weight, units)
        model.pattern_loads.append(
            (dead.id, "nodal_loads", [nodal(tank.shell_node, 0.0, 0.0, -portable(weight))])
        )
    directions = _directions(spec.columns)
    bases = ["WATER"]
    if loads.wind is not None:
        bases += [f"WIND {format_number(a)}°" for a in directions]
    seismic = loads.seismic
    if seismic is not None and not d100.seismic_design_required(seismic.ss, seismic.s1):
        model.notes.append("No earthquake: S1 ≤ 0.04 and Ss ≤ 0.15 (Sec. 3.1.7.1).")
        seismic = None
    if seismic is not None:
        bases += [f"EQ {format_number(a)}°" for a in directions] + ["EQ V"]
    names = unique_names(scratch, bases)
    series, patterns, cases = make_load_cases(scratch, names)
    by_base: dict[str, tuple[int, int]] = {}
    for base, one_series, pattern, case in zip(bases, series, patterns, cases, strict=True):
        add_planned_case(scratch, model, one_series, pattern, case)
        by_base[base] = (pattern.id, case.id)

    water = force_from_kn(summary.water_weight, units)
    model.pattern_loads.append(
        (by_base["WATER"][0], "nodal_loads", [nodal(tank.water_node, 0.0, 0.0, -portable(water))])
    )

    if loads.wind is not None:
        _wind_loads(spec, tank, loads.wind, scratch, ids, by_base, model, summary, metres, units)

    if seismic is not None:
        try:
            sds, sd1 = d100.design_accelerations(seismic.site_class, seismic.ss, seismic.s1)
            importance = d100.seismic_importance(seismic.risk_category)
        except d100.AwwaError as exc:
            raise TankError(str(exc)) from exc
        period = seismic.period if seismic.period is not None else 0.0
        ai = d100.impulsive_acceleration(
            period, sds, sd1, seismic.s1, seismic.tl, importance, d100.RI_CROSS_BRACED
        )
        av = d100.vertical_acceleration(sds, buckling=True)
        weights = joint_weights(scratch, model, [e.id for e in tank.elements], dead.id)
        weights[tank.water_node] = weights.get(tank.water_node, 0.0) + water
        summary.sds, summary.sd1, summary.ai, summary.av = sds, sd1, ai, av
        summary.seismic_weight = sum(weights.values()) / force_from_kn(1.0, units)
        for angle in directions:
            ux, uy = math.cos(math.radians(angle)), math.sin(math.radians(angle))
            items = [
                nodal(node, portable(ai * w * ux), portable(ai * w * uy), 0.0)
                for node, w in sorted(weights.items())
                if w
            ]
            pattern_id = by_base[f"EQ {format_number(angle)}°"][0]
            model.pattern_loads.append((pattern_id, "nodal_loads", items))
        vertical = [
            nodal(node, 0.0, 0.0, -portable(av * w)) for node, w in sorted(weights.items()) if w
        ]
        model.pattern_loads.append((by_base["EQ V"][0], "nodal_loads", vertical))
        model.notes.append(
            f"AWWA D100-21 earthquake: SDS = {format_number(sds)}, SD1 = {format_number(sd1)}, "
            f"IE = {format_number(importance)}, Ri = 3, Ai = {format_number(ai)} g "
            + (
                f"at Ti = {format_number(seismic.period)} s"
                if seismic.period is not None
                else "(Sai = SDS: no period given)"
            )
            + f", Av = 0.48 SDS = {format_number(av)} g, on "
            f"{format_number(summary.seismic_weight)} kN with the tank full."
        )

    _combinations(project, scratch, model, dead.id, by_base, directions)
    for _pattern_id, kind, items in model.pattern_loads:
        if kind == "nodal_loads":
            items[:] = merged_nodal_loads(items)
    analysed = analysed_combinations(
        scratch.analyses, model.combinations, first_case_id=scratch.next_analysis_id()
    )
    model.cases.extend(analysed.cases)
    model.combinations = analysed.combinations
    model.notes.extend(analysed.notes)
    model.notes.append(
        "Each combination is a Newton case of its own (tension-only rods). Not generated: "
        "the P-delta of 3x the elastic drift (13.3.3.2), the ductility of the rod "
        "connections at 4/3 Fy (13.3.3.3), the foundation under the rods' yield (13.3.3.4), "
        "a riser, balcony and roof loads, wind on the roof and bottom."
    )
    return plan


def _directions(columns: int) -> list[float]:
    """The two main axes of the tower and their opposites, degrees from +X."""
    half = 180.0 / columns
    return [0.0, half, 180.0, 180.0 + half]


def _wind_loads(
    spec: ElevatedTankSpec,
    tank: ElevatedTank,
    wind: TankWind,
    scratch: Project,
    ids: Mapping[str, int],
    by_base: Mapping[str, tuple[int, int]],
    model: GeneratedModel,
    summary: TankSummary,
    metres: float,
    units: UnitSystem,
) -> None:
    from opensees_studio.core.loads import NodalLoad

    if wind.speed <= 0.0:
        raise TankError("The basic wind speed must be positive.")
    oz = spec.origin[2]
    coords = {n.id: n.coords for n in tank.nodes}
    widths = _widths(scratch, ids, metres)
    group_of = {e: g for g, members in tank.members.items() for e in members}
    elements = {e.id: e for e in tank.elements}
    shell_z = (spec.height + spec.tank_height / 2.0) * metres
    try:
        q_shell = d100.velocity_pressure(wind.speed, shell_z, wind.exposure, wind.kzt)
        cf_shell = d100.force_coefficient(
            wind.surface,
            length=spec.tank_height * metres,
            diameter=spec.tank_diameter * metres,
            qz=q_shell,
        )
    except d100.AwwaError as exc:
        raise TankError(str(exc)) from exc
    shell_force = (
        d100.design_wind_pressure(q_shell, cf_shell)
        * spec.tank_diameter
        * spec.tank_height
        * metres**2
    )
    for angle in _directions(spec.columns):
        ux, uy = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        items: list[NodalLoad] = []
        total = shell_force

        def push(
            node: int,
            force: float,
            ux: float = ux,
            uy: float = uy,
            items: list[NodalLoad] = items,
        ) -> None:
            f = force_from_kn(force / 1000.0, units)
            items.append(
                NodalLoad(
                    node_id=node, forces=(portable(f * ux), portable(f * uy), 0.0, 0.0, 0.0, 0.0)
                )
            )

        push(tank.shell_node, shell_force)
        for element_id, group in group_of.items():
            if group == "tank":
                continue
            i, j = elements[element_id].nodes
            pi, pj = coords[i], coords[j]
            d = [(b - a) * metres for a, b in zip(pi, pj, strict=True)]
            length = math.sqrt(sum(c * c for c in d))
            along = (d[0] * ux + d[1] * uy) / length
            width, round_ = widths[group]
            z = ((pi[2] + pj[2]) / 2.0 - oz) * metres
            qz = d100.velocity_pressure(wind.speed, z, wind.exposure, wind.kzt)
            if round_:
                cf = d100.force_coefficient("smooth", length=length, diameter=width, qz=qz)
            else:
                cf = d100.force_coefficient("structural")
            area = width * length * math.sqrt(max(1.0 - along * along, 0.0))
            if group == "struts":
                mx = (pi[0] + pj[0]) / 2.0 - spec.origin[0]
                my = (pi[1] + pj[1]) / 2.0 - spec.origin[1]
                if mx * ux + my * uy > 1e-9:
                    area *= 0.5
            force = d100.design_wind_pressure(qz, cf) * area
            total += force
            push(i, force / 2.0)
            push(j, force / 2.0)
        name = f"WIND {format_number(angle)}°"
        model.pattern_loads.append((by_base[name][0], "nodal_loads", items))
        summary.wind_base_shear[name] = total / 1000.0
    model.notes.append(
        f"AWWA D100-21 wind: V = {format_number(wind.speed)} m/s, exposure {wind.exposure}, "
        f"λw = 0.6, G = 0.85, Cf of the tank {format_number(cf_shell)}; pw ≥ 30 psf; "
        "leeward struts shielded 50 %."
    )


def _combinations(
    project: Project,
    scratch: Project,
    model: GeneratedModel,
    dead_id: int,
    by_base: Mapping[str, tuple[int, int]],
    directions: list[float],
) -> None:
    from opensees_studio.core.combinations import CombinationTerm, LoadCombination

    dead_cases = [
        c.id
        for c in scratch.analyses
        if c.type == "Static" and dead_id in getattr(c, "pattern_ids", ())
    ]
    used = {c.name for c in project.combinations}
    next_id = scratch.next_combination_id()
    lateral: list[int] = []

    def combine(name: str, parts: list[tuple[str, float]], group: list[int] | None) -> None:
        if name in used:
            return
        terms = [CombinationTerm(ref_id=i, factor=1.0) for i in dead_cases]
        terms += [CombinationTerm(ref_id=by_base[b][1], factor=f) for b, f in parts]
        combination = LoadCombination(id=next_id + len(model.combinations), name=name, terms=terms)
        model.combinations.append(combination)
        if group is not None:
            group.append(combination.id)

    combine("D + WATER", [("WATER", 1.0)], None)
    for angle in directions:
        base = f"WIND {format_number(angle)}°"
        if base in by_base:
            combine(f"D + {base}", [(base, 1.0)], lateral)
            combine(f"D + WATER + {base}", [("WATER", 1.0), (base, 1.0)], lateral)
    for angle in directions:
        base = f"EQ {format_number(angle)}°"
        if base in by_base:
            for sign, text in ((0.4, "+"), (-0.4, "-")):
                combine(
                    f"D + WATER + {base} {text} 0.4 EQ V",
                    [("WATER", 1.0), (base, 1.0), ("EQ V", sign)],
                    lateral,
                )
    name = "AWWA D100 wind and earthquake envelope"
    if len(lateral) > 1 and name not in used:
        model.combinations.append(
            LoadCombination(
                id=next_id + len(model.combinations),
                name=name,
                combination_type="Envelope",
                terms=[CombinationTerm(source="combination", ref_id=i) for i in lateral],
            )
        )


__all__ = [
    "DEFAULT_ROD_DIAMETER",
    "DEFAULT_TANK_SHAPES",
    "TANK_GROUPS",
    "ElevatedTank",
    "ElevatedTankPlan",
    "ElevatedTankSpec",
    "TankError",
    "TankLoads",
    "TankSeismic",
    "TankSummary",
    "TankWind",
    "build_elevated_tank",
    "plan_elevated_tank",
]
