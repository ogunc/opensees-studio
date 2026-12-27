"""Plan a self-supporting lattice telecom tower: its frame, TIA-222-H wind and combinations.

:func:`plan_tower` changes nothing; it returns a
:class:`~opensees_studio.core.generated.GeneratedModel` that
``commands.generated.insert_generated`` inserts as one undo step, or that a
script applies with ``GeneratedModel.apply``. The frame is
:func:`core.lattice_tower.build_lattice_tower`.

Wind (TIA-222-H 2.6, :mod:`core.towers.tia_wind`), one load case per direction
(0° and 45° on a square tower; 0°, 60° and 90° on a triangular one, measured
from the normal to face 1, the face on the -Y side):

* every panel is a section: its solidity ``ε`` is the projected area of the
  members of one face (both legs, the diagonals and the horizontal above it)
  over its gross area (height × mean width); ``F = qz Gh (EPA)S`` with ``qz`` at
  its mid-height, and ``(EPA)S = CF (Df ΣAf + Dr ΣAr Rr)``. Half of ``F`` goes
  to the legs at each of its two levels, shared equally between the legs;
* an appurtenance (antenna, dish, RRU) adds ``qz Gh Ka (EPA_N cos²θ + EPA_T
  sin²θ)`` at its elevation, on the legs of the nearest level; a feed line its
  EPA per length to the panels it runs along;
* the service wind, when given, has cases of its own.

The weights of appurtenances and feed lines go into the ``DEAD`` case (the
self weight of the members is that case's own) as joint loads on the legs.
The combinations are TIA-222-H 2.3.2: ``1.2 D + 1.0 W`` and ``0.9 D + 1.0 W``
per direction, ``1.0 D + 1.0 Ws`` under the service wind, with an envelope of
each.

Ice (:class:`TowerIce`, :mod:`core.towers.tia_ice`), when given: a case
``ICE`` (Di) with the weight of the ice on every member, appurtenance and feed
line, a ``WIND ICE`` case per direction at the wind speed with ice on members
``2 ti`` wider (round ones subcritical), and ``1.2 D + 1.0 Di + 1.0 Wi``.
Earthquake (:class:`TowerSeismic`, :mod:`core.towers.seismic_plan`), when
given: one case ``EQ <azimuth>°`` per wind direction with the equivalent
lateral forces of 2.7.7.1, and ``(1.2 ± 0.2 SDS) D + 1.0 E``. The pattern
loads of 3.7 are not generated.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from opensees_studio.core.generated import GeneratedModel
from opensees_studio.core.lattice_tower import (
    GROUP_COLOURS,
    GROUPS,
    LatticeTower,
    LatticeTowerError,
    LatticeTowerSpec,
    build_lattice_tower,
)
from opensees_studio.core.number_format import format_number
from opensees_studio.core.towers.seismic_plan import SeismicSummary, add_tia_seismic, joint_weights
from opensees_studio.core.towers.tia_ice import ICE_DENSITY, ice_area, ice_importance, ice_thickness
from opensees_studio.core.towers.tia_seismic import TowerSeismic, lattice_period
from opensees_studio.core.towers.tia_wind import (
    FT,
    MPH,
    PSF,
    Exposure,
    WindDirection,
    appurtenance_epa,
    direction_factors,
    gust_factor,
    ke,
    kz,
    kzt_method1,
    lattice_cf,
    round_reduction,
    velocity_pressure,
    wind_directions,
)
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.core.warehouse import force_from_kn, portable

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

#: AISC shapes the members take when no section is chosen.
DEFAULT_TOWER_SHAPES: dict[str, str] = {
    "legs": "L4X4X3_8",
    "diagonals": "L2X2X3_16",
    "horizontals": "L2X2X3_16",
}

#: The service wind speed of TIA-222-H 2.8.3, 60 mph, in m/s.
DEFAULT_SERVICE_SPEED = 60.0 * MPH


class TowerError(LatticeTowerError):
    """The tower or its loads cannot be planned."""


@dataclass(frozen=True)
class Appurtenance:
    """A discrete appurtenance: antennas, a dish, RRUs, a mount, at one elevation."""

    name: str
    elevation: float
    """Height above the base of the tower, in project units."""
    epa_front: float
    """EPA facing the wind (EPA_N), m², of one."""
    epa_side: float
    """EPA with the wind along its side (EPA_T), m², of one."""
    weight: float
    """kN, of one."""
    count: int = 1
    azimuth: float = 0.0
    """Degrees, from the normal to face 1 (the face on the -Y side) towards +X."""
    ka: float = 1.0
    """Ka of 2.6.9.2 (1.0 exposed, 0.8 three or more mounts at one level, 1 - ε inside a face)."""
    epa_front_ice: float | None = None
    """EPA_N with ice, m², of one; None: as without ice."""
    epa_side_ice: float | None = None
    """EPA_T with ice, m², of one; None: as without ice."""
    ice_weight: float = 0.0
    """Weight of the ice on one, kN."""

    def epa_with_ice(self) -> tuple[float, float]:
        front = self.epa_front if self.epa_front_ice is None else self.epa_front_ice
        side = self.epa_side if self.epa_side_ice is None else self.epa_side_ice
        return front, side


@dataclass(frozen=True)
class FeedLine:
    """A group of feed lines (coax, waveguides) or a ladder along the tower."""

    bottom: float
    top: float
    """Heights above the base, in project units."""
    epa: float
    """EPA per length, m²/m (the width of the group for a flat face)."""
    weight: float
    """kN/m."""
    ka: float = 1.0
    epa_ice: float | None = None
    """EPA per length with ice, m²/m; None: as without ice."""
    ice_weight: float = 0.0
    """Weight of the ice, kN/m."""


@dataclass(frozen=True)
class TowerWind:
    """The TIA-222-H wind of the site."""

    speed: float
    """Basic wind speed V of the risk category (3-s gust at 10 m), m/s."""
    exposure: Exposure = Exposure.C
    topographic_category: int = 1
    crest_height: float = 0.0
    """H of topographic categories 2 to 4, m."""
    site_elevation: float = 0.0
    """Ground elevation above sea level, m (the factor Ke)."""
    service_speed: float | None = DEFAULT_SERVICE_SPEED
    """m/s; None: no service cases."""
    patterns: bool = False
    """The pattern loads of TIA-222-H 3.7 (mean pressure on part of the height)."""


@dataclass(frozen=True)
class TowerIce:
    """The TIA-222-H ice of the site (it takes the exposure and topography of the wind)."""

    thickness: float
    """Design ice thickness ti of the map, m."""
    speed: float
    """Wind speed with ice Vi, m/s."""
    risk_category: int = 2
    """I to IV as 1 to 4: the importance factor Ii (no ice in I)."""


@dataclass(frozen=True)
class TowerLoads:
    wind: TowerWind | None = None
    ice: TowerIce | None = None
    seismic: TowerSeismic | None = None
    appurtenances: tuple[Appurtenance, ...] = ()
    feed_lines: tuple[FeedLine, ...] = ()


@dataclass(frozen=True)
class SectionWind:
    """The wind on one panel in one direction, SI."""

    panel: int
    z: float
    """Mid-height, m."""
    qz: float
    """Pa."""
    solidity: float
    cf: float
    epa: float
    """m², structure and feed lines."""
    force: float
    """N."""


@dataclass(frozen=True)
class WindRun:
    """A wind case the plan made."""

    case_id: int
    pattern_id: int
    azimuth: float
    speed: float
    """m/s."""
    kind: str
    """``"strength"``, ``"service"`` or ``"ice"``."""


@dataclass
class TowerPlan:
    tower: LatticeTower
    model: GeneratedModel = field(default_factory=GeneratedModel)
    wind: dict[str, list[SectionWind]] = field(default_factory=dict)
    """Case name -> its sections."""
    runs: list[WindRun] = field(default_factory=list)
    """The wind cases, in the order of the plan."""
    ice_pattern_id: int | None = None
    """The pattern of the weight of ice (Di), when there is ice."""
    seismic: SeismicSummary | None = None
    """What the earthquake of TIA-222-H 2.7 came to, when asked for."""


def _sections(
    project: Project, scratch: Project, chosen: Mapping[str, int | None]
) -> tuple[dict[str, int], list[Any]]:
    from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
    from opensees_studio.core.default_materials import find_default_material
    from opensees_studio.core.section_materials import linked
    from opensees_studio.core.units import stress_scale

    units = project.meta.units
    existing = {s.id for s in project.sections}
    ids: dict[str, int] = {}
    created: dict[str, int] = {}
    new: list[Any] = []
    e = 200e9 * stress_scale(UnitSystem.SI_M_N, units)
    material = find_default_material(project)
    for kind in GROUPS:
        section_id = chosen.get(kind)
        if section_id is not None:
            if section_id not in existing:
                raise TowerError(f"Section {section_id} ({kind}) is not in the project.")
            ids[kind] = int(section_id)
            continue
        name = DEFAULT_TOWER_SHAPES[kind]
        if name not in created:
            # No shear areas: slender lattice members (openXtorre's frame is Euler-Bernoulli
            # too), and the pinned braces then release their ends inside the element,
            # exactly, instead of by penalty springs that leave the legs' spin ill-conditioned.
            section = shape_to_elastic_section(
                get_shape(name),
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
            created[name] = section.id
        ids[kind] = created[name]
    return ids, new


def member_width(section: Any) -> tuple[float, bool]:
    """``(width facing the wind, round)`` of a section's shape, in its units."""
    shape = getattr(section, "shape", None)
    kind = getattr(shape, "kind", None)
    if kind == "pipe":
        return float(shape.od), True  # type: ignore[union-attr]
    if kind in ("angle", "rect", "tube"):
        return float(max(shape.d, shape.b)), False  # type: ignore[union-attr]
    if kind in ("ishape", "channel", "tee"):
        return float(max(shape.d, shape.bf)), False  # type: ignore[union-attr]
    name = getattr(section, "name", "") or f"#{getattr(section, 'id', '?')}"
    raise TowerError(
        f"Section {name} has no shape to take its width facing the wind from: "
        "choose an AISC angle, pipe or tube."
    )


@dataclass
class _Face:
    flat: float = 0.0
    rounds: list[tuple[float, float]] = field(default_factory=list)
    """(area, diameter) of each round member, m² and m."""
    parts: list[tuple[float, float, bool]] = field(default_factory=list)
    """(length, width, round) of each member, m."""

    @property
    def round_area(self) -> float:
        return sum(a for a, _d in self.rounds)

    def iced(self, thickness: float) -> _Face:
        """The face with ice of ``thickness`` (m) on every member: each ``2 ti`` wider."""
        face = _Face()
        for length, width, round_ in self.parts:
            wide = width + 2.0 * thickness
            if round_:
                face.rounds.append((length * wide, wide))
            else:
                face.flat += length * wide
        return face


def face_areas(tower: LatticeTower, scratch: Project, metres: float) -> list[_Face]:
    """The projected areas of the members of one face, per panel, m²."""
    spec = tower.spec
    levels = spec.levels()
    n = spec.legs
    nodes = {node.id: node.coords for node in scratch.nodes}
    sections = {s.id: s for s in scratch.sections}
    elements = {e.id: e for e in tower.elements}
    oz = spec.origin[2]
    faces = [_Face() for _ in spec.panels]

    def add(panel: int, element_id: int, share: float) -> None:
        element = elements[element_id]
        width, round_ = member_width(sections[element.section_id])
        i, j = element.nodes
        length = share * math.dist(nodes[i], nodes[j]) * metres
        area = length * width * metres
        faces[panel].parts.append((length, width * metres, round_))
        if round_:
            faces[panel].rounds.append((area, width * metres))
        else:
            faces[panel].flat += area

    def panel_of(z: float) -> int:
        for p in range(len(spec.panels)):
            if z <= levels[p + 1] + 1e-9:
                return p
        return len(spec.panels) - 1

    for element_id in tower.members["legs"]:
        i, j = elements[element_id].nodes
        z = (nodes[i][2] + nodes[j][2]) / 2.0 - oz
        add(panel_of(z), element_id, 2.0 / n)
    for element_id in tower.members["diagonals"]:
        panel, face = tower.face_of[element_id]
        if face == 0:
            add(panel, element_id, 1.0)
    for element_id in tower.members["horizontals"]:
        level, face = tower.face_of[element_id]
        if face == 0:
            add(max(level - 1, 0), element_id, 1.0)
    return faces


#: The mean pressure factor of the pattern loads (TIA-222-H 3.7) by exposure.
_MEAN_PRESSURE = {Exposure.B: 0.55, Exposure.C: 0.60, Exposure.D: 0.65}


def mean_pressure_factor(exposure: Exposure) -> float:
    """The factor on the wind in the mean-pressure zone of a pattern load."""
    return _MEAN_PRESSURE[exposure]


def pattern_zones(
    spec: LatticeTowerSpec, guy_elevations: Sequence[float] | None, ft: float
) -> list[tuple[str, float, float]]:
    """The zones of mean pressure of TIA-222-H 3.7, ``(label, from, to)`` above the base.

    ``ft`` is one project length in ft. A self-supporting lattice: above and
    below the change of slope of its legs (figure 3-2). A guyed mast with three
    spans or more, one of the top three longer than 80 ft: each of those three
    spans, the cantilever counting as one (figure 3-3).
    """
    height = spec.height
    if guy_elevations is None:
        z = spec.taper_height
        if 1e-9 < z < height - 1e-9 and not math.isclose(spec.base_width, spec.top_width):
            return [("above apex", z, height), ("below apex", 0.0, z)]
        return []
    tol = 1.0 / ft
    edges = sorted(
        {0.0, height, *(z for z in guy_elevations if tol < z < height - tol)}, reverse=True
    )
    spans = [(edges[k + 1], edges[k]) for k in range(len(edges) - 1)]
    if len(spans) >= 3 and any((b - a) * ft > 80.0 for a, b in spans[:3]):
        labels = ("top span", "2nd span", "3rd span")
        return [(labels[k], a, b) for k, (a, b) in enumerate(spans[:3])]
    return []


def _direction(azimuth: float) -> tuple[float, float]:
    th = math.radians(azimuth)
    return math.sin(th), math.cos(th)


def _overlap(lo: float, hi: float, a: float, b: float) -> float:
    return max(min(hi, b) - max(lo, a), 0.0)


def add_planned_case(scratch: Project, model: GeneratedModel, *items: Any) -> None:
    """A (time series, pattern, case) into the scratch project and into the plan."""
    series, pattern, case = items
    for target, planned, item in (
        (scratch.time_series, model.time_series, series),
        (scratch.load_patterns, model.patterns, pattern),
        (scratch.analyses, model.cases, case),
    ):
        target.append(item)
        planned.append(item)


def dead_pattern(project: Project, scratch: Project, model: GeneratedModel) -> Any:
    """The project's self-weight pattern, or a new ``DEAD`` case planned in ``model``."""
    from opensees_studio.core.defaults import make_dead_load_case
    from opensees_studio.core.loads import PlainLoadPattern

    dead = next(
        (p for p in project.load_patterns if isinstance(p, PlainLoadPattern) and p.self_weight),
        None,
    )
    if dead is None:
        add_planned_case(scratch, model, *make_dead_load_case(scratch))
        dead = model.patterns[-1]
    return dead


def add_tia_combinations(
    project: Project,
    scratch: Project,
    model: GeneratedModel,
    dead_id: int,
    strength: list[tuple[str, int]],
    service: list[tuple[str, int]],
    ice: Sequence[tuple[str, int]] = (),
    ice_case: int | None = None,
    patterns: Sequence[tuple[str, int]] = (),
) -> None:
    """TIA-222-H 2.3.2 combinations of the dead cases with each wind case, and envelopes.

    ``strength``, ``service`` and ``ice`` are ``(name, case id)`` of the wind
    cases; ``ice_case`` is the case of the weight of ice, ``Di``, which goes
    with each wind on ice as ``1.2 D + 1.0 Di + 1.0 Wi``; ``patterns`` are the
    pattern loads of 3.7, with ``1.2 D`` only.
    """
    from opensees_studio.core.combinations import CombinationTerm, LoadCombination

    dead_cases = [
        c.id
        for c in scratch.analyses
        if c.type == "Static" and dead_id in getattr(c, "pattern_ids", ())
    ]
    used = {c.name for c in project.combinations}
    next_id = scratch.next_combination_id()
    envelopes: dict[str, list[int]] = {"TIA-222-H strength": [], "TIA-222-H service": []}

    def combine(
        name: str, dead_factor: float, wind_id: int | None, group: str, extra: int | None = None
    ) -> None:
        if name in used:
            return
        terms = [CombinationTerm(ref_id=i, factor=dead_factor) for i in dead_cases]
        if extra is not None:
            terms.append(CombinationTerm(ref_id=extra, factor=1.0))
        if wind_id is not None:
            terms.append(CombinationTerm(ref_id=wind_id, factor=1.0))
        combination = LoadCombination(id=next_id + len(model.combinations), name=name, terms=terms)
        model.combinations.append(combination)
        envelopes[group].append(combination.id)

    if not strength:
        combine("1.2D", 1.2, None, "TIA-222-H strength")
    for base, case_id in strength:
        combine(f"1.2D + 1.0 {base}", 1.2, case_id, "TIA-222-H strength")
        combine(f"0.9D + 1.0 {base}", 0.9, case_id, "TIA-222-H strength")
    for base, case_id in patterns:
        combine(f"1.2D + 1.0 {base}", 1.2, case_id, "TIA-222-H strength")
    if ice_case is not None:
        for base, case_id in ice:
            combine(f"1.2D + 1.0Di + 1.0 {base}", 1.2, case_id, "TIA-222-H strength", ice_case)
    for base, case_id in service:
        combine(f"1.0D + 1.0 {base}", 1.0, case_id, "TIA-222-H service")
    for group, ids in envelopes.items():
        name = f"{group} envelope"
        if len(ids) > 1 and name not in used:
            model.combinations.append(
                LoadCombination(
                    id=next_id + len(model.combinations),
                    name=name,
                    combination_type="Envelope",
                    terms=[CombinationTerm(source="combination", ref_id=i) for i in ids],
                )
            )


def unique_names(scratch: Project, bases: list[str]) -> list[str]:
    """``bases`` made unique against the project's patterns and cases."""
    taken = {p.name for p in scratch.load_patterns} | {c.name for c in scratch.analyses}
    names: list[str] = []
    for base in bases:
        name, k = base, 2
        while name in taken:
            name, k = f"{base} ({k})", k + 1
        taken.add(name)
        names.append(name)
    return names


def merged_nodal_loads(items: list[Any]) -> list[Any]:
    """Joint loads summed per joint (12 significant digits)."""
    from opensees_studio.core.loads import NodalLoad

    totals: dict[int, list[float]] = {}
    for load in items:
        total = totals.setdefault(load.node_id, [0.0] * 6)
        for k, value in enumerate(load.forces):
            total[k] += value
    return [
        NodalLoad(node_id=node_id, forces=tuple(portable(v) for v in values))  # type: ignore[arg-type]
        for node_id, values in totals.items()
    ]


def check_loads(loads: TowerLoads, height: float) -> None:
    """Refuse appurtenances off the structure and feed lines that run backwards."""
    for item in loads.appurtenances:
        if not 0.0 <= item.elevation <= height + 1e-9:
            raise TowerError(f"{item.name or 'An appurtenance'} is not on the tower.")
        if item.count < 1 or item.epa_front < 0.0 or item.epa_side < 0.0 or item.weight < 0.0:
            raise TowerError(f"{item.name or 'An appurtenance'}: give positive numbers.")
    for line in loads.feed_lines:
        if line.top <= line.bottom or line.bottom < 0.0 or line.epa < 0.0 or line.weight < 0.0:
            raise TowerError("A feed line runs from a lower to a higher point with positive loads.")


def plan_tower(
    project: Project,
    spec: LatticeTowerSpec,
    *,
    sections: Mapping[str, int | None] | None = None,
    loads: TowerLoads | None = None,
    group_names: Mapping[str, str] | None = None,
    guyed: bool = False,
    guy_elevations: Sequence[float] | None = None,
) -> TowerPlan:
    """Plan ``spec`` for ``project`` without changing it.

    ``guyed`` takes the gust factor of a guyed mast (``Gh = 0.85``); the guys
    themselves are :func:`opensees_studio.core.towers.guyed.plan_guyed`'s, which
    passes their ``guy_elevations`` for the pattern loads.

    Raises:
        TowerError: when the project is not a 3D frame model or the numbers do
            not describe a tower.
    """
    from opensees_studio.core.defaults import make_load_cases
    from opensees_studio.core.loads import NodalLoad
    from opensees_studio.core.member_groups import section_groups

    if (project.ndm, project.ndf) != (3, 6):
        raise TowerError(
            "A tower needs a 3D frame model (ndm = 3, ndf = 6); this project is "
            f"ndm = {project.ndm}, ndf = {project.ndf}."
        )
    scratch = project.model_copy(deep=True)
    section_ids, new_sections = _sections(project, scratch, dict(sections or {}))
    try:
        tower = build_lattice_tower(
            spec,
            section_ids,
            first_node_id=project.next_node_id(),
            first_element_id=project.next_element_id(),
        )
    except LatticeTowerError as exc:
        raise TowerError(str(exc)) from exc
    model = GeneratedModel(
        sections=new_sections, nodes=tower.nodes, elements=tower.elements, workspace="tower"
    )
    plan = TowerPlan(tower=tower, model=model)
    scratch.nodes.extend(tower.nodes)
    scratch.elements.extend(tower.elements)
    groups = section_groups(
        tower.members,
        elements=tower.elements,
        sections=scratch.sections,
        names={**GROUPS, **(group_names or {})},
        colours=GROUP_COLOURS,
        taken={g.name for g in project.groups},
        first_id=scratch.next_group_id(),
    )
    scratch.groups.extend(groups)
    model.groups.extend(groups)
    model.notes.append(tower.summary())
    if loads is None:
        return plan

    units = project.meta.units
    metres = length_scale(units, UnitSystem.SI_M_N)
    levels = spec.levels()
    legs = spec.legs
    check_loads(loads, spec.height)

    def nearest_level(elevation: float) -> int:
        return min(range(len(levels)), key=lambda k: abs(levels[k] - elevation))

    def on_legs(level: int, fx: float, fy: float, fz: float) -> list[Any]:
        share = 1.0 / legs
        return [
            NodalLoad(
                node_id=node_id,
                forces=(
                    portable(fx * share),
                    portable(fy * share),
                    portable(fz * share),
                    0.0,
                    0.0,
                    0.0,
                ),
            )
            for node_id in tower.leg_nodes[level]
        ]

    def add_case(series: Any, pattern: Any, case: Any) -> None:
        add_planned_case(scratch, model, series, pattern, case)

    dead = dead_pattern(project, scratch, model)
    gravity: list[Any] = []
    for item in loads.appurtenances:
        weight = force_from_kn(item.weight * item.count, units)
        gravity += on_legs(nearest_level(item.elevation), 0.0, 0.0, -weight)
    for line in loads.feed_lines:
        for p in range(len(spec.panels)):
            length = _overlap(levels[p], levels[p + 1], line.bottom, line.top)
            if length > 0.0:
                weight = force_from_kn(line.weight * length * metres, units)
                gravity += on_legs(p, 0.0, 0.0, -weight / 2.0)
                gravity += on_legs(p + 1, 0.0, 0.0, -weight / 2.0)
    if gravity:
        model.pattern_loads.append((dead.id, "nodal_loads", merged_nodal_loads(gravity)))

    def ice_weights(ice_at: Any) -> list[Any]:
        """Joint loads of the weight of ice: on every member, appurtenance and feed line."""
        out: list[Any] = []
        sections = {s.id: s for s in scratch.sections}
        coords = {n.id: n.coords for n in tower.nodes}
        oz = spec.origin[2]
        for element in tower.elements:
            width, _round = member_width(sections[element.section_id])
            i, j = element.nodes
            length = math.dist(coords[i], coords[j]) * metres
            zm = ((coords[i][2] + coords[j][2]) / 2.0 - oz) * metres
            weight = ICE_DENSITY * ice_area(width * metres, ice_at(zm)) * length
            w = force_from_kn(weight / 2000.0, units)
            out += [NodalLoad(node_id=n, forces=(0.0, 0.0, -w, 0.0, 0.0, 0.0)) for n in (i, j)]
        for item in loads.appurtenances:
            weight = force_from_kn(item.ice_weight * item.count, units)
            out += on_legs(nearest_level(item.elevation), 0.0, 0.0, -weight)
        for line in loads.feed_lines:
            for p in range(len(spec.panels)):
                length = _overlap(levels[p], levels[p + 1], line.bottom, line.top)
                if length > 0.0 and line.ice_weight > 0.0:
                    weight = force_from_kn(line.ice_weight * length * metres, units)
                    out += on_legs(p, 0.0, 0.0, -weight / 2.0)
                    out += on_legs(p + 1, 0.0, 0.0, -weight / 2.0)
        return out

    strength: list[tuple[str, int]] = []
    service: list[tuple[str, int]] = []
    iced: list[tuple[str, int]] = []
    patterned: list[tuple[str, int]] = []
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
        faces = face_areas(tower, scratch, metres)
        height_ft = spec.height * metres / FT
        gh = gust_factor(height_ft, guyed=guyed)
        site = ke(wind.site_elevation / FT)
        directions = wind_directions(legs)
        runs: list[tuple[str, float, str, tuple[str, float, float] | None]] = [
            (f"WIND {format_number(az)}°", az, "strength", None) for _d, az in directions
        ]
        zones = pattern_zones(spec, guy_elevations, metres / FT) if wind.patterns else []
        runs += [
            (f"WIND {format_number(az)}° pattern {label}", az, "pattern", (label, lo, hi))
            for _d, az in directions
            for label, lo, hi in zones
        ]
        if ice is not None:
            runs += [(f"WIND ICE {format_number(az)}°", az, "ice", None) for _d, az in directions]
        if wind.service_speed:
            runs += [
                (f"WIND SERVICE {format_number(az)}°", az, "service", None) for _d, az in directions
            ]
        bases = [run[0] for run in runs] + (["ICE"] if ice is not None else [])
        names = unique_names(scratch, bases)
        series, patterns, cases = make_load_cases(scratch, names)
        kinds = {az: d for d, az in directions}

        def factors(z_m: float) -> tuple[float, float, float]:
            z_ft = z_m / FT
            k_zt = kzt_method1(
                z_ft, wind.exposure, wind.topographic_category, wind.crest_height / FT
            )
            return kz(z_ft, wind.exposure), k_zt, site

        def pressure(z_m: float, v_mph: float, is_service: bool) -> float:
            k_z, k_zt, k_e = factors(z_m)
            return velocity_pressure(k_z, k_zt, k_e, v_mph, service=is_service) * PSF

        def ice_at(z_m: float) -> float:
            """Design ice thickness at ``z_m`` above the base, m."""
            if ice is None:
                return 0.0
            return ice_thickness(ice.thickness, z_m / FT, ice.risk_category, factors(z_m)[1])

        for (base, azimuth, kind, zone), name, one_series, pattern, case in zip(
            runs, names, series, patterns, cases, strict=False
        ):
            add_case(one_series, pattern, case)
            {"strength": strength, "service": service, "ice": iced, "pattern": patterned}[
                kind
            ].append((base, case.id))
            is_service = kind == "service"
            with_ice = kind == "ice"

            def fp(
                z: float,
                zone: tuple[str, float, float] | None = zone,
                mean: float = mean_pressure_factor(wind.exposure),
            ) -> float:
                """The pattern factor at ``z`` (project length above the base)."""
                if zone is not None and zone[1] < z <= zone[2]:
                    return mean
                return 1.0

            speed = {
                "strength": wind.speed,
                "pattern": wind.speed,
                "service": wind.service_speed or 0.0,
                "ice": ice.speed if ice is not None else 0.0,
            }[kind]
            plan.runs.append(WindRun(case.id, pattern.id, azimuth, speed, kind))
            v_mph = speed / MPH
            direction: WindDirection = kinds[azimuth]
            ux, uy = _direction(azimuth)
            items: list[Any] = []
            records: list[SectionWind] = []
            for p, dry in enumerate(faces):
                z0, z1 = levels[p] * metres, levels[p + 1] * metres
                zm = (z0 + z1) / 2.0
                face = dry.iced(ice_at(zm)) if with_ice else dry
                qz = pressure(zm, v_mph, is_service)
                gross = (z1 - z0) * (spec.width_at(levels[p]) + spec.width_at(levels[p + 1]))
                gross *= metres / 2.0
                e = min((face.flat + face.round_area) / gross, 1.0)
                cf = lattice_cf(e, legs)
                df, dr = direction_factors(legs, direction, e)
                k_z, k_zt, k_e = factors(zm)
                root = math.sqrt(k_zt * k_z * k_e) * v_mph
                ar_rr = sum(
                    a * min(round_reduction(e, root * d / FT, ice=with_ice), 1.0)
                    for a, d in face.rounds
                )
                epa = cf * (df * face.flat + dr * ar_rr)
                for line in loads.feed_lines:
                    length = _overlap(z0, z1, line.bottom * metres, line.top * metres)
                    per_metre = line.epa_ice if with_ice and line.epa_ice is not None else line.epa
                    epa += line.ka * per_metre * length
                force = qz * gh * epa * fp(zm / metres)
                records.append(SectionWind(p, zm, qz, e, cf, epa, force))
                f = force_from_kn(force / 1000.0, units) / 2.0
                items += on_legs(p, f * ux, f * uy, 0.0) + on_legs(p + 1, f * ux, f * uy, 0.0)
            for item in loads.appurtenances:
                front, side = item.epa_with_ice() if with_ice else (item.epa_front, item.epa_side)
                epa = appurtenance_epa(
                    front, side, azimuth - item.azimuth, ka=item.ka, count=item.count
                )
                force = pressure(item.elevation * metres, v_mph, is_service) * gh * epa
                force *= fp(item.elevation)
                f = force_from_kn(force / 1000.0, units)
                items += on_legs(nearest_level(item.elevation), f * ux, f * uy, 0.0)
            model.pattern_loads.append((pattern.id, "nodal_loads", merged_nodal_loads(items)))
            plan.wind[name] = records
        if ice is not None:
            add_case(series[-1], patterns[-1], cases[-1])
            ice_case = cases[-1].id
            plan.ice_pattern_id = patterns[-1].id
            model.pattern_loads.append(
                (patterns[-1].id, "nodal_loads", merged_nodal_loads(ice_weights(ice_at)))
            )
        model.notes.append(
            f"TIA-222-H wind: V = {format_number(wind.speed)} m/s, exposure "
            f"{wind.exposure.value}, Gh = {format_number(gh)}, "
            f"{len(directions)} direction(s)"
            + (
                f", pattern loads (3.7, mean factor {format_number(mean_pressure_factor(wind.exposure))}) "
                f"in {len(zones)} zone(s)"
                if zones
                else ""
            )
            + (
                f", service V = {format_number(wind.service_speed)} m/s."
                if wind.service_speed
                else "."
            )
        )
        if ice is not None:
            model.notes.append(
                f"TIA-222-H ice: ti = {format_number(ice.thickness * 1000.0)} mm "
                f"(risk category {ice.risk_category}, Ii = "
                f"{format_number(ice_importance(ice.risk_category))}), "
                f"{format_number(ice_at(spec.height * metres) * 1000.0)} mm at the top, "
                f"Vi = {format_number(ice.speed)} m/s: the case ICE (Di) and one wind on ice "
                "per direction, 1.2D + 1.0Di + 1.0Wi."
            )

    add_tia_combinations(
        project, scratch, model, dead.id, strength, service, iced, ice_case, patterned
    )
    if loads.seismic is not None and not guyed:
        # A guyed mast's earthquake waits for its guys (plan_guyed).
        weights = joint_weights(scratch, model, [e.id for e in tower.elements], dead.id)

        def period(weights: dict[int, float]) -> tuple[float, str]:
            coords = {n.id: n.coords for n in tower.nodes}
            ft = metres / FT
            height = spec.height
            mean = (
                sum(
                    (spec.width_at(levels[p]) + spec.width_at(levels[p + 1]))
                    / 2.0
                    * (levels[p + 1] - levels[p])
                    for p in range(len(spec.panels))
                )
                / height
            )
            top = sum(
                w for n, w in weights.items() if coords[n][2] - spec.origin[2] >= 0.95 * height
            )
            t = lattice_period(
                height * ft, mean * ft, spec.width_at(0.0) * ft, sum(weights.values()), top
            )
            return t, "TIA-222-H 2.7.7.1.3.2"

        try:
            plan.seismic = add_tia_seismic(
                project,
                scratch,
                model,
                seismic=loads.seismic,
                weights=weights,
                base_elevation=spec.origin[2],
                azimuths=[az for _d, az in wind_directions(legs)],
                period=period,
                pole=False,
                dead_id=dead.id,
            )
        except ValueError as exc:
            raise TowerError(str(exc)) from exc
    model.notes.append(
        "Not generated: the pattern loads of TIA-222-H 3.7. "
        "Design → Tower Members (TIA-222-H) checks the members."
    )
    return plan


__all__ = [
    "DEFAULT_SERVICE_SPEED",
    "DEFAULT_TOWER_SHAPES",
    "Appurtenance",
    "FeedLine",
    "SectionWind",
    "TowerError",
    "TowerIce",
    "TowerLoads",
    "TowerPlan",
    "TowerWind",
    "WindRun",
    "face_areas",
    "mean_pressure_factor",
    "member_width",
    "pattern_zones",
    "plan_tower",
]
