"""Simply supported steel through-truss road bridges (AASHTO LRFD 9th edition, 2020).

:func:`plan_truss_bridge` changes nothing; it returns a
:class:`~opensees_studio.core.generated.GeneratedModel` that
``commands.generated.insert_generated`` inserts as one undo step, or that a
script applies with ``GeneratedModel.apply``.

The bridge runs along +X from ``origin``, the two trusses at ``y = ∓ width/2``:

* ``panels`` equal panels; a Pratt truss (verticals at every inner panel
  point, diagonals sloping down towards mid-span, both diagonals of the middle
  panel of an odd count, not joined) or a Warren truss (no verticals, the top
  chord's joints over the middle of the panels); inclined end posts (Art.
  6.14.2.1), or vertical ones for a rectangular Pratt truss;
* ``half_through``: a pony truss (pedestrian bridges): no overhead bracing or
  struts, the verticals and floor beams rigid together as U-frames that hold
  the top chords (Guide Specifications for Pedestrian Bridges, Art. 7.1);
* continuous chords and end posts (6.14.2.2); verticals and diagonals pinned
  at both ends (torsion kept);
* a floor beam at every bottom panel point, pinned to the trusses, and
  ``stringers`` lines of stringers on it, each panel a simple span, equally
  spaced over the roadway;
* top and bottom lateral bracing (6.7.5.4): an X in every panel, joined where
  its diagonals cross and pinned at the chords; a strut at every top joint,
  pinned, except the two portal struts, rigid with the end posts (6.14.2.7.2);
* one end on pinned bearings, the other free to slide along the bridge, one of
  its bearings held across.

The loads:

* ``DC``: the self weight of the steel (the project's self-weight pattern),
  the slab over the whole width between trusses on the stringers and the
  barriers on the bottom chords;
* ``DW``: the wearing surface over the roadway, on the stringers;
* ``WS +Y`` and ``WS -Y`` (Art. 3.8, Strength III): wind across the bridge,
  ``PZ = 2.56e-6 V² KZ G CD``, on every member of both trusses (CD 2.0
  windward and 1.0 leeward for sharp-edged members, 1.0 and 0.5 for round
  ones) and on the floor system as a girder superstructure (1.3), with the
  vertical wind of 3.8.2 (0.020 ksf on the deck width, at the windward
  quarter point);
* one influence line case per stringer line, a unit load walking along it:
  Display → Influence Line puts HL-93 on it.

Combinations (Tables 3.4.1-1 and 3.4.1-2): Strength I with the permanent
loads at their maximum factors, Strength III with each wind and the
permanent loads at their maximum and minimum factors, Service I. The live
load stays on the influence lines: it is not a static case here.

Not generated: the vehicular live load as static cases, braking (BR), wind on
the live load (WL) and with it Strength V, Service I wind, skewed wind, wind
on the bracing, struts and floor beams, fatigue, temperature, earthquake.

No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from opensees_studio.core.bridges import aashto_lrfd as lrfd
from opensees_studio.core.bridges import aashto_wind as wind
from opensees_studio.core.generated import GeneratedModel
from opensees_studio.core.geometry.elements import ElasticBeamColumn
from opensees_studio.core.geometry.frame_options import EndRelease, FrameReleases
from opensees_studio.core.geometry.node import Node, Restraint6
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.core.warehouse import force_from_kn, portable

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

#: Member groups: key -> label (translated by the caller).
BRIDGE_GROUPS: dict[str, str] = {
    "top_chords": "Top chords",
    "bottom_chords": "Bottom chords",
    "end_posts": "End posts",
    "verticals": "Verticals",
    "diagonals": "Diagonals",
    "floor_beams": "Floor beams",
    "stringers": "Stringers",
    "bottom_bracing": "Bottom bracing",
    "top_bracing": "Top bracing",
    "struts": "Struts",
}
BRIDGE_GROUP_COLOURS: dict[str, str] = {
    "top_chords": "#1f4e79",
    "bottom_chords": "#2e75b6",
    "end_posts": "#203864",
    "verticals": "#548235",
    "diagonals": "#c55a11",
    "floor_beams": "#7030a0",
    "stringers": "#bf9000",
    "bottom_bracing": "#7f7f7f",
    "top_bracing": "#a5a5a5",
    "struts": "#843c0c",
}
#: The members of a truss: what the wind acts on, windward or leeward.
TRUSS_GROUPS = ("top_chords", "bottom_chords", "end_posts", "verticals", "diagonals")

#: AISC shapes the members take when no section is chosen: starting points for
#: a 50 to 70 m span, to be checked.
DEFAULT_BRIDGE_SHAPES: dict[str, str] = {
    "top_chords": "W14X120",
    "bottom_chords": "W14X90",
    "end_posts": "W14X120",
    "verticals": "W12X53",
    "diagonals": "W14X90",
    "floor_beams": "W36X150",
    "stringers": "W21X62",
    "bottom_bracing": "L6X6X1_2",
    "top_bracing": "L5X5X1_2",
    "struts": "W12X53",
}

TRUSS_TYPES = ("pratt", "warren")
END_POSTS = ("inclined", "vertical")
#: How the truss members' sections stand: ``in_plane`` puts their depth in the
#: truss's plane, ``across`` turns them 90° so their wider side runs across the
#: bridge (the tubes of the AASHTO pedestrian Guide's Design Example).
TUBE_ORIENTATIONS = ("in_plane", "across")

#: Unit weights of Table 3.5.1-1, N/m³: normal-weight concrete with f'c up to
#: 5.0 ksi and bituminous wearing surfaces.
CONCRETE_UNIT_WEIGHT = 0.145 * lrfd.KIP / lrfd.FOOT**3
BITUMINOUS_UNIT_WEIGHT = 0.140 * lrfd.KIP / lrfd.FOOT**3

#: Drag coefficient of the floor system (an I-girder superstructure, Table 3.8.1.2.1-2).
_DECK_DRAG = wind.DRAG_COEFFICIENTS["girder"][0]

_FREE: Restraint6 = (False, False, False, False, False, False)
_FIXED_BEARING: Restraint6 = (True, True, True, False, False, False)
_GUIDED_BEARING: Restraint6 = (False, True, True, False, False, False)
_SLIDING_BEARING: Restraint6 = (False, False, True, False, False, False)
_PINNED = EndRelease(released=("M2", "M3"))


class BridgeError(ValueError):
    """The bridge or its loads cannot be planned."""


@dataclass(frozen=True)
class TrussBridgeSpec:
    """The geometry of a through-truss bridge, in project units."""

    span: float = 60.0
    """From bearing to bearing."""
    panels: int = 8
    depth: float = 7.5
    """Between the chords' working lines."""
    truss_type: str = "pratt"
    width: float = 9.0
    """Between the trusses' centre lines."""
    roadway: float = 7.4
    """Clear roadway between barriers, centred on the bridge."""
    stringers: int = 4
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0)
    end_posts: str = "inclined"
    """``inclined`` or ``vertical`` (a rectangular Pratt truss, top chord over every panel point)."""
    half_through: bool = False
    """No overhead bracing: the top chords are held by U-frames, verticals rigid with the
    floor beams (a pony truss, Guide Spec. for Pedestrian Bridges Art. 7.1)."""
    tubes: str = "in_plane"
    """:data:`TUBE_ORIENTATIONS`: chords, posts, verticals and diagonals with their depth
    in the truss's plane, or turned 90° (``across``)."""

    def check(self) -> None:
        if self.truss_type not in TRUSS_TYPES:
            raise BridgeError(f"Unknown truss type {self.truss_type!r} (pratt or warren).")
        if self.panels < 3:
            raise BridgeError("A through truss needs at least 3 panels.")
        if min(self.span, self.depth, self.width, self.roadway) <= 0.0:
            raise BridgeError("The span, depth, width and roadway must be positive.")
        if self.roadway > self.width:
            raise BridgeError("The roadway must fit between the trusses.")
        if self.stringers < 2:
            raise BridgeError("The floor needs at least 2 lines of stringers.")
        if self.end_posts not in END_POSTS:
            raise BridgeError(f"Unknown end posts {self.end_posts!r} (inclined or vertical).")
        if self.tubes not in TUBE_ORIENTATIONS:
            raise BridgeError(f"Unknown tube orientation {self.tubes!r} (in_plane or across).")
        if self.truss_type == "warren" and (self.end_posts == "vertical" or self.half_through):
            raise BridgeError(
                "Vertical end posts and half-through trusses need verticals: use a Pratt truss."
            )

    @property
    def panel(self) -> float:
        return self.span / self.panels

    def stringer_offsets(self) -> list[float]:
        """``y`` of every stringer line from the bridge's axis, equally spaced over the roadway."""
        n = self.stringers
        return [-self.roadway / 2.0 + self.roadway * (i + 0.5) / n for i in range(n)]

    def top_stations(self) -> list[float]:
        """``x`` of the top chord's joints from the first bearing."""
        p = self.panel
        if self.truss_type == "warren":
            return [(k + 0.5) * p for k in range(self.panels)]
        if self.end_posts == "vertical":
            return [k * p for k in range(self.panels + 1)]
        return [k * p for k in range(1, self.panels)]


@dataclass(frozen=True)
class BridgeWind:
    """The wind of the site for Strength III (Art. 3.8.1)."""

    speed: float
    """3-second gust wind speed of the map (Fig. 3.8.1.1.2-1), m/s."""
    exposure: str = "C"
    elevation: float = 10.0
    """Height of the bearings above the surrounding ground or water, m."""
    barrier_height: float = 0.0
    """Height of the barriers above the slab that the wind sees, m."""


@dataclass(frozen=True)
class BridgeLoads:
    """The permanent loads and the wind of the bridge, SI."""

    slab_thickness: float = 0.20
    """m; the slab spans the whole width between the trusses."""
    concrete_unit_weight: float = CONCRETE_UNIT_WEIGHT
    """N/m³."""
    wearing_thickness: float = 0.05
    """m, over the roadway."""
    wearing_unit_weight: float = BITUMINOUS_UNIT_WEIGHT
    """N/m³."""
    barrier_weight: float = 0.0
    """kN/m on each side, carried by the bottom chord."""
    wind: BridgeWind | None = None
    influence_stations: int = 4
    """Stops of the unit load in each stringer."""


@dataclass
class TrussBridge:
    """The joints and members of the bridge."""

    nodes: list[Node]
    elements: list[ElasticBeamColumn]
    members: dict[str, list[int]]
    truss_members: tuple[list[int], list[int]]
    """Members of the truss at ``-width/2`` and of the one at ``+width/2``."""
    bottom: tuple[list[int], list[int]]
    """Bottom panel points of each truss, from the first bearing."""
    stringer_lines: list[list[int]]
    """The stringers of each line, from the first bearing."""


@dataclass
class BridgeSummary:
    """What the plan computed, for the wizard's last page and the notes."""

    lanes: int = 0
    multiple_presence: float = 0.0
    dc_deck: float = 0.0
    """Slab and barriers, kN/m of bridge."""
    dw: float = 0.0
    """kN/m of bridge."""
    kz: float = 0.0
    pressure: float = 0.0
    """``PZ`` with CD = 1, Pa."""
    wind_shear: float = 0.0
    """Horizontal wind on the bridge, kN."""
    wind_uplift: float = 0.0
    """Vertical wind on the bridge, kN."""
    advice: list[str] = field(default_factory=list)
    """What :func:`geometry_advice` found, as text."""


@dataclass
class TrussBridgePlan:
    """The bridge and what the project gains with it."""

    bridge: TrussBridge
    model: GeneratedModel
    summary: BridgeSummary = field(default_factory=BridgeSummary)


#: Least vertical clearance from the roadway to the overhead bracing of a
#: through truss (Art. 2.3.3.2), m.
MIN_BRACING_CLEARANCE = 17.5 * lrfd.FOOT
#: Traditional least depth of a truss, a fraction of its span (Table 2.5.2.6.3-1).
MIN_DEPTH_RATIO = 0.100
#: Slope of the diagonals the Steel Bridge Design Handbook (2022, ch. 5)
#: recommends, degrees from the horizontal.
DIAGONAL_SLOPES = (40.0, 60.0)


def geometry_advice(spec: TrussBridgeSpec, metres: float = 1.0) -> list[tuple[str, dict[str, str]]]:
    """``(template, values)`` of what ``spec`` does not meet among the usual limits.

    Advice, not errors: Art. 2.3.3.2 (17.5 ft from the roadway to the overhead
    bracing, measured here to the top chord's working line, an upper bound),
    the optional depth of Table 2.5.2.6.3-1 (0.100 L) and the 40° to 60°
    diagonals of the Steel Bridge Design Handbook. ``metres`` is metres per
    project length unit.
    """
    spec.check()
    out: list[tuple[str, dict[str, str]]] = []
    if not spec.half_through and spec.depth * metres < MIN_BRACING_CLEARANCE:
        out.append(
            (
                "The top bracing is less than 17.5 ft ({limit} m) above the roadway "
                "(AASHTO 2.3.3.2).",
                {"limit": format_number(MIN_BRACING_CLEARANCE)},
            )
        )
    if not spec.half_through and spec.depth < MIN_DEPTH_RATIO * spec.span:
        out.append(
            (
                "The depth is less than 0.100 L = {depth} (AASHTO Table 2.5.2.6.3-1, optional).",
                {"depth": format_number(MIN_DEPTH_RATIO * spec.span)},
            )
        )
    run = spec.panel / 2.0 if spec.truss_type == "warren" else spec.panel
    slope = math.degrees(math.atan2(spec.depth, run))
    low, high = DIAGONAL_SLOPES
    if not low - 1e-9 <= slope <= high + 1e-9:
        out.append(
            (
                "The diagonals slope {slope}°, outside the 40° to 60° the Steel Bridge "
                "Design Handbook recommends.",
                {"slope": format_number(slope)},
            )
        )
    return out


def _sections(
    project: Project,
    scratch: Project,
    chosen: Mapping[str, int | None],
    defaults: Mapping[str, str] = DEFAULT_BRIDGE_SHAPES,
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
    made: dict[str, int] = {}
    for kind in defaults:
        section_id = chosen.get(kind)
        if section_id is not None:
            if section_id not in existing:
                raise BridgeError(f"Section {section_id} ({kind}) is not in the project.")
            ids[kind] = int(section_id)
            continue
        name = defaults[kind]
        if name in made:
            ids[kind] = made[name]
            continue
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
        ids[kind] = made[name] = section.id
    return ids, new


def build_truss_bridge(
    spec: TrussBridgeSpec,
    sections: Mapping[str, int],
    *,
    first_node_id: int = 1,
    first_element_id: int = 1,
) -> TrussBridge:
    """Joints and members of ``spec`` (section ids by :data:`BRIDGE_GROUPS` key)."""
    spec.check()
    ox, oy, oz = spec.origin
    nodes: list[Node] = []
    elements: list[ElasticBeamColumn] = []
    members: dict[str, list[int]] = {g: [] for g in BRIDGE_GROUPS}
    trusses: tuple[list[int], list[int]] = ([], [])
    counter = {"node": first_node_id, "element": first_element_id}

    def add_node(x: float, y: float, z: float, restraint: Restraint6 = _FREE) -> int:
        node_id = counter["node"]
        counter["node"] += 1
        point = (portable(ox + x), portable(oy + y), portable(oz + z))
        nodes.append(Node(id=node_id, coords=point, restraint=restraint))
        return node_id

    def add_element(
        group: str, i: int, j: int, *, pin_i: bool = False, pin_j: bool = False, angle: float = 0.0
    ) -> int:
        element_id = counter["element"]
        counter["element"] += 1
        extra: dict[str, Any] = {"local_axis_angle": angle} if angle else {}
        if pin_i or pin_j:
            extra["releases"] = FrameReleases(
                i=_PINNED if pin_i else EndRelease(), j=_PINNED if pin_j else EndRelease()
            )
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
        return element_id

    n = spec.panels
    p = spec.panel
    half = spec.width / 2.0
    sides = (-half, half)
    bearings = (
        (_FIXED_BEARING, _FIXED_BEARING),
        (_GUIDED_BEARING, _SLIDING_BEARING),
    )
    bottom: tuple[list[int], list[int]] = ([], [])
    top: tuple[list[int], list[int]] = ([], [])
    stations = spec.top_stations()
    for t, y in enumerate(sides):
        for k in range(n + 1):
            restraint = bearings[0][t] if k == 0 else bearings[1][t] if k == n else _FREE
            bottom[t].append(add_node(k * p, y, 0.0, restraint))
        for x in stations:
            top[t].append(add_node(x, y, spec.depth))
    offsets = spec.stringer_offsets()
    floor = [[add_node(k * p, y, 0.0) for y in offsets] for k in range(n + 1)]

    turned = 90.0 if spec.tubes == "across" else 0.0

    def truss(t: int, group: str, i: int, j: int, **pins: bool) -> None:
        trusses[t].append(add_element(group, i, j, angle=turned, **pins))

    vertical_ends = spec.end_posts == "vertical"
    # A half-through truss's verticals are the legs of its U-frames.
    pin_verticals = not spec.half_through
    for t in range(2):
        b, u = bottom[t], top[t]
        # Top joint over bottom panel point k (Pratt).
        shift = 0 if vertical_ends else 1
        for k in range(n):
            truss(t, "bottom_chords", b[k], b[k + 1])
        for a, c in itertools.pairwise(u):
            truss(t, "top_chords", a, c)
        truss(t, "end_posts", b[0], u[0])
        truss(t, "end_posts", u[-1], b[n])
        if spec.truss_type == "pratt":
            for k in range(1, n):
                truss(t, "verticals", b[k], u[k - shift], pin_i=pin_verticals, pin_j=pin_verticals)
            for k in range(shift, n - shift):
                centre = k + 0.5
                if centre < n / 2.0 or centre == n / 2.0:
                    truss(t, "diagonals", u[k - shift], b[k + 1], pin_i=True, pin_j=True)
                if centre > n / 2.0 or centre == n / 2.0:
                    truss(t, "diagonals", u[k + 1 - shift], b[k], pin_i=True, pin_j=True)
        else:
            for k in range(n):
                if k > 0:
                    truss(t, "diagonals", b[k], u[k], pin_i=True, pin_j=True)
                if k < n - 1:
                    truss(t, "diagonals", u[k], b[k + 1], pin_i=True, pin_j=True)

    for k in range(n + 1):
        line = [bottom[0][k], *floor[k], bottom[1][k]]
        last = len(line) - 2
        for s, (a, c) in enumerate(itertools.pairwise(line)):
            # Rigid with the verticals in a half-through truss: the U-frame.
            pinned = not spec.half_through
            add_element("floor_beams", a, c, pin_i=pinned and s == 0, pin_j=pinned and s == last)
    stringer_lines: list[list[int]] = []
    for s in range(len(offsets)):
        stringer_lines.append(
            [
                add_element("stringers", floor[k][s], floor[k + 1][s], pin_i=True, pin_j=True)
                for k in range(n)
            ]
        )

    def x_bracing(group: str, a: list[int], c: list[int], xs: list[float], z: float) -> None:
        for k in range(len(xs) - 1):
            middle = add_node((xs[k] + xs[k + 1]) / 2.0, 0.0, z)
            for i, j in ((a[k], c[k + 1]), (c[k], a[k + 1])):
                add_element(group, i, middle, pin_i=True)
                add_element(group, middle, j, pin_j=True)

    x_bracing("bottom_bracing", bottom[0], bottom[1], [k * p for k in range(n + 1)], 0.0)
    if not spec.half_through:
        x_bracing("top_bracing", top[0], top[1], stations, spec.depth)
        last = len(stations) - 1
        for k in range(len(stations)):
            portal = k in (0, last)
            add_element("struts", top[0][k], top[1][k], pin_i=not portal, pin_j=not portal)
    return TrussBridge(
        nodes=nodes,
        elements=elements,
        members=members,
        truss_members=trusses,
        bottom=bottom,
        stringer_lines=stringer_lines,
    )


def plan_truss_bridge(
    project: Project,
    spec: TrussBridgeSpec,
    *,
    sections: Mapping[str, int | None] | None = None,
    loads: BridgeLoads | None = None,
    group_names: Mapping[str, str] | None = None,
) -> TrussBridgePlan:
    """Plan ``spec`` for ``project`` without changing it.

    Raises:
        BridgeError: when the project is not a 3D frame model or the numbers
            do not describe a bridge.
    """
    from opensees_studio.core.analysis import InfluenceLineCase
    from opensees_studio.core.defaults import make_load_cases
    from opensees_studio.core.member_groups import section_groups
    from opensees_studio.core.towers.plan import (
        add_planned_case,
        dead_pattern,
        merged_nodal_loads,
        unique_names,
    )

    if (project.ndm, project.ndf) != (3, 6):
        raise BridgeError(
            "A bridge needs a 3D frame model (ndm = 3, ndf = 6); this project is "
            f"ndm = {project.ndm}, ndf = {project.ndf}."
        )
    spec.check()
    scratch = project.model_copy(deep=True)
    ids, new_sections = _sections(project, scratch, dict(sections or {}))
    bridge = build_truss_bridge(
        spec,
        ids,
        first_node_id=project.next_node_id(),
        first_element_id=project.next_element_id(),
    )
    model = GeneratedModel(
        sections=new_sections, nodes=bridge.nodes, elements=bridge.elements, workspace="bridge"
    )
    scratch.nodes.extend(bridge.nodes)
    scratch.elements.extend(bridge.elements)
    groups = section_groups(
        bridge.members,
        elements=bridge.elements,
        sections=scratch.sections,
        names={**BRIDGE_GROUPS, **(group_names or {})},
        colours=BRIDGE_GROUP_COLOURS,
        taken={g.name for g in project.groups},
        first_id=scratch.next_group_id(),
    )
    scratch.groups.extend(groups)
    model.groups.extend(groups)
    units = project.meta.units
    metres = length_scale(units, UnitSystem.SI_M_N)
    summary = BridgeSummary()
    try:
        summary.lanes, _lane = lrfd.design_lanes(spec.roadway * metres)
        summary.multiple_presence = lrfd.multiple_presence(summary.lanes)
    except lrfd.AashtoError as exc:
        raise BridgeError(str(exc)) from exc
    for template, values in geometry_advice(spec, metres):
        text = template.format(**values)
        summary.advice.append(text)
        model.notes.append(text)
    plan = TrussBridgePlan(bridge=bridge, model=model, summary=summary)
    model.notes.append(
        f"{spec.truss_type.capitalize()} through truss, {spec.panels} panels of "
        f"{format_number(spec.panel)}, {len(bridge.elements)} members; "
        f"{summary.lanes} design lane(s) of AASHTO LRFD 3.6.1.1.1, m = "
        f"{format_number(summary.multiple_presence)}."
    )
    if loads is None:
        return plan
    if min(loads.slab_thickness, loads.wearing_thickness, loads.barrier_weight) < 0.0:
        raise BridgeError("The slab, the wearing surface and the barriers cannot be negative.")
    if min(loads.concrete_unit_weight, loads.wearing_unit_weight) < 0.0:
        raise BridgeError("The unit weights cannot be negative.")

    def per_length(kn_per_m: float) -> float:
        """kN/m to the project's force per length."""
        return force_from_kn(kn_per_m, units) * metres

    dead = dead_pattern(project, scratch, model)
    width_m = spec.width * metres
    roadway_m = spec.roadway * metres
    slab = loads.concrete_unit_weight * loads.slab_thickness * width_m / 1000.0
    surfacing = loads.wearing_unit_weight * loads.wearing_thickness * roadway_m / 1000.0
    summary.dc_deck = slab + 2.0 * loads.barrier_weight
    summary.dw = surfacing
    elements = {e.id: e for e in bridge.elements}
    coords = {n.id: n.coords for n in bridge.nodes}
    count = len(bridge.stringer_lines)
    dc_loads = _gravity(bridge.members["stringers"], elements, coords, per_length(slab / count))
    dc_loads += _gravity(
        bridge.members["bottom_chords"], elements, coords, per_length(loads.barrier_weight)
    )
    if dc_loads:
        model.pattern_loads.append((dead.id, "element_loads", dc_loads))

    bases = ["DW"]
    if loads.wind is not None:
        bases += ["WS +Y", "WS -Y"]
    names = unique_names(scratch, bases)
    series, patterns, cases = make_load_cases(scratch, names)
    by_base: dict[str, tuple[int, int]] = {}
    for base, one_series, pattern, case in zip(bases, series, patterns, cases, strict=True):
        add_planned_case(scratch, model, one_series, pattern, case)
        by_base[base] = (pattern.id, case.id)
    dw_loads = _gravity(
        bridge.members["stringers"], elements, coords, per_length(surfacing / count)
    )
    if dw_loads:
        model.pattern_loads.append((by_base["DW"][0], "element_loads", dw_loads))

    if loads.wind is not None:
        for sign, base in ((1.0, "WS +Y"), (-1.0, "WS -Y")):
            items = _wind_loads(
                spec, bridge, loads, loads.wind, scratch, ids, sign, metres, units, summary
            )
            model.pattern_loads.append((by_base[base][0], "nodal_loads", merged_nodal_loads(items)))
        model.notes.append(
            f"AASHTO LRFD 3.8 wind (Strength III): V = {format_number(loads.wind.speed)} m/s, "
            f"exposure {loads.wind.exposure.upper()}, KZ = {format_number(summary.kz)}, G = 1.0, "
            f"PZ = {format_number(summary.pressure)} Pa x CD; CD 2.0 / 1.0 on the trusses "
            "(round 1.0 / 0.5), 1.3 on the floor system; vertical wind 0.020 ksf at the "
            f"windward quarter point. Horizontal {format_number(summary.wind_shear)} kN, "
            f"uplift {format_number(summary.wind_uplift)} kN."
        )

    first_case = scratch.next_analysis_id()
    stations = max(1, min(int(loads.influence_stations), 50))
    for s, line in enumerate(bridge.stringer_lines):
        line_case = InfluenceLineCase(
            id=first_case + s,
            name=unique_names(scratch, [f"Influence stringer {s + 1}"])[0],
            path=list(line),
            stations=stations,
            load=-1.0,
        )
        scratch.analyses.append(line_case)
        model.cases.append(line_case)

    _combinations(project, scratch, model, dead.id, by_base)
    model.notes.append(
        f"DC: steel, slab {format_number(slab)} kN/m and barriers; DW "
        f"{format_number(surfacing)} kN/m. HL-93: Display → Influence Line on an "
        "'Influence stringer' case, the lanes and m in its HL-93 row. Not generated: the "
        "live load as static cases, BR, WL and Strength V, Service I wind, skewed wind, wind "
        "on the bracing and floor beams, fatigue, temperature, earthquake."
    )
    return plan


def _gravity(
    element_ids: list[int],
    elements: Mapping[int, ElasticBeamColumn],
    coords: Mapping[int, tuple[float, float, float]],
    load: float,
) -> list[Any]:
    """A uniform downward ``load`` per length on each of ``element_ids``."""
    from opensees_studio.core.geometry.local_axes import frame_local_axes
    from opensees_studio.core.loads import UniformElementLoad
    from opensees_studio.core.warehouse import _components

    if load == 0.0:
        return []
    out: list[Any] = []
    for element_id in element_ids:
        element = elements[element_id]
        axes = frame_local_axes(3, coords[element.nodes[0]], coords[element.nodes[1]])
        assert axes is not None  # no member of the bridge has zero length
        wx, wy, wz = _components([-float(axis[2]) * load for axis in axes])
        out.append(
            UniformElementLoad(
                element_id=element_id, wx=portable(wx), wy=portable(wy), wz=portable(wz)
            )
        )
    return out


def _member_widths(
    scratch: Project, ids: Mapping[str, int], metres: float
) -> dict[str, tuple[float, bool]]:
    """Group -> (width facing the wind in m, round) of its section."""
    from opensees_studio.core.towers.plan import member_width

    sections: dict[int, Any] = {s.id: s for s in scratch.sections}
    out: dict[str, tuple[float, bool]] = {}
    for kind in (*TRUSS_GROUPS, "stringers"):
        try:
            width, round_ = member_width(sections[ids[kind]])
        except ValueError as exc:
            raise BridgeError(str(exc)) from exc
        out[kind] = (width * metres, round_)
    return out


def _stringer_depth(scratch: Project, ids: Mapping[str, int], metres: float) -> float:
    section = next(s for s in scratch.sections if s.id == ids["stringers"])
    shape = getattr(section, "shape", None)
    depth = getattr(shape, "d", None) or getattr(shape, "od", None)
    if depth is None:
        raise BridgeError("The stringers' section has no depth for the wind on the floor.")
    return float(depth) * metres


def _wind_loads(
    spec: TrussBridgeSpec,
    bridge: TrussBridge,
    loads: BridgeLoads,
    site: BridgeWind,
    scratch: Project,
    ids: Mapping[str, int],
    sign: float,
    metres: float,
    units: UnitSystem,
    summary: BridgeSummary,
) -> list[Any]:
    """Nodal loads of the wind across the bridge towards ``sign`` × Y."""
    from opensees_studio.core.loads import NodalLoad

    if site.speed <= 0.0:
        raise BridgeError("The wind speed must be positive.")
    if site.elevation < 0.0 or site.barrier_height < 0.0:
        raise BridgeError("The elevation and the barrier height cannot be negative.")
    height = site.elevation + spec.depth * metres
    try:
        summary.kz = wind.exposure_coefficient(height, site.exposure)
    except lrfd.AashtoError as exc:
        raise BridgeError(str(exc)) from exc
    summary.pressure = wind.design_pressure(site.speed, summary.kz, wind.GUST_FACTOR["other"])
    widths = _member_widths(scratch, ids, metres)
    group_of = {e: g for g, members in bridge.members.items() for e in members}
    elements = {e.id: e for e in bridge.elements}
    coords = {n.id: n.coords for n in bridge.nodes}
    windward = 0 if sign > 0.0 else 1
    items: list[NodalLoad] = []
    shear = uplift = 0.0

    def push(node: int, fy: float, fz: float = 0.0) -> None:
        """``fy`` (along the wind) and ``fz`` (up) in N."""
        items.append(
            NodalLoad(
                node_id=node,
                forces=(
                    0.0,
                    portable(force_from_kn(sign * fy / 1000.0, units)),
                    portable(force_from_kn(fz / 1000.0, units)),
                    0.0,
                    0.0,
                    0.0,
                ),
            )
        )

    for t in (windward, 1 - windward):
        for element_id in bridge.truss_members[t]:
            group = group_of[element_id]
            width, round_ = widths[group]
            windward_cd, leeward_cd = wind.DRAG_COEFFICIENTS[
                "truss round" if round_ else "truss sharp-edged"
            ]
            cd = windward_cd if t == windward else leeward_cd
            assert cd is not None
            i, j = elements[element_id].nodes
            pi, pj = coords[i], coords[j]
            length = math.dist((pi[0], pi[2]), (pj[0], pj[2])) * metres
            force = summary.pressure * cd * width * length
            shear += force
            push(i, force / 2.0)
            push(j, force / 2.0)

    deck_depth = loads.slab_thickness + _stringer_depth(scratch, ids, metres) + site.barrier_height
    panel = spec.panel * metres
    width_m = spec.width * metres
    lift = wind.VERTICAL_WIND["Strength III"] * width_m
    last = len(bridge.bottom[windward]) - 1
    for k in range(last + 1):
        tributary = panel / 2.0 if k in (0, last) else panel
        force = summary.pressure * _DECK_DRAG * deck_depth * tributary
        shear += force
        push(bridge.bottom[windward][k], force)
        # The line load at the windward quarter point: 3/4 to the windward
        # truss, 1/4 to the leeward one.
        up = lift * tributary
        uplift += up
        push(bridge.bottom[windward][k], 0.0, 0.75 * up)
        push(bridge.bottom[1 - windward][k], 0.0, 0.25 * up)
    summary.wind_shear = shear / 1000.0
    summary.wind_uplift = uplift / 1000.0
    return items


def _combinations(
    project: Project,
    scratch: Project,
    model: GeneratedModel,
    dead_id: int,
    by_base: Mapping[str, tuple[int, int]],
) -> None:
    """Strength I, Strength III and Service I of Table 3.4.1-1 without the live load."""
    from opensees_studio.core.combinations import CombinationTerm, LoadCombination

    dead_cases = [
        c.id
        for c in scratch.analyses
        if c.type == "Static" and dead_id in getattr(c, "pattern_ids", ())
    ]
    used = {c.name for c in project.combinations}
    next_id = scratch.next_combination_id()
    strength: list[int] = []
    dc_max, dc_min = lrfd.PERMANENT_FACTORS["DC"]
    dw_max, dw_min = lrfd.PERMANENT_FACTORS["DW"]
    ws = lrfd.limit_state("Strength III").ws
    assert ws is not None

    def combine(name: str, dc: float, dw: float, extra: list[tuple[str, float]]) -> None:
        if name in used:
            return
        terms = [CombinationTerm(ref_id=i, factor=dc) for i in dead_cases]
        terms.append(CombinationTerm(ref_id=by_base["DW"][1], factor=dw))
        terms += [CombinationTerm(ref_id=by_base[b][1], factor=f) for b, f in extra]
        combination = LoadCombination(id=next_id + len(model.combinations), name=name, terms=terms)
        model.combinations.append(combination)
        if name.startswith("Strength"):
            strength.append(combination.id)

    combine("Strength I (DC, DW)", dc_max, dw_max, [])
    for base in ("WS +Y", "WS -Y"):
        if base in by_base:
            combine(f"Strength III {base} max", dc_max, dw_max, [(base, ws)])
            combine(f"Strength III {base} min", dc_min, dw_min, [(base, ws)])
    combine("Service I (DC, DW)", 1.0, 1.0, [])
    name = "AASHTO strength envelope"
    if len(strength) > 1 and name not in used:
        model.combinations.append(
            LoadCombination(
                id=next_id + len(model.combinations),
                name=name,
                combination_type="Envelope",
                terms=[CombinationTerm(source="combination", ref_id=i) for i in strength],
            )
        )


__all__ = [
    "BITUMINOUS_UNIT_WEIGHT",
    "BRIDGE_GROUPS",
    "CONCRETE_UNIT_WEIGHT",
    "DEFAULT_BRIDGE_SHAPES",
    "END_POSTS",
    "MIN_BRACING_CLEARANCE",
    "TRUSS_TYPES",
    "BridgeError",
    "BridgeLoads",
    "BridgeSummary",
    "BridgeWind",
    "TrussBridge",
    "TrussBridgePlan",
    "TrussBridgeSpec",
    "build_truss_bridge",
    "geometry_advice",
    "plan_truss_bridge",
]
