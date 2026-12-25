"""Steel half-through truss pedestrian bridges (AASHTO Guide Specifications, 2009).

The geometry is a rectangular Pratt pony truss from
:func:`core.bridges.truss.build_truss_bridge` (vertical end posts, the top
chord over every panel point, no overhead bracing, verticals rigid with the
floor beams as U-frames, X bracing under the deck). The rules are those of
:mod:`core.bridges.pedestrian`.

The loads:

* ``DEAD``: the steel (the project's self-weight pattern), the deck and floor
  over the width between trusses on the stringers, the railings on the bottom
  chords;
* ``PL``: 90 psf over the clear deck width (Art. 3.1), on the whole deck. The
  Guide patterns it for the worst effect: the influence lines of the
  stringer lines are there for that;
* ``WS +Y`` and ``WS -Y`` (Art. 3.4): ``Pz = 0.00256 Kz G V² Ir Cd`` psf (AASHTO
  Signs Eq. 3-1) on the projected area of every member of both trusses (their
  face in the truss's elevation: the smaller side of a tube) and on the
  depth of the deck and stringers; with it the vertical 0.020 ksf on the
  deck width at its windward quarter point, upward (AASHTO LRFD 3.8.2), shared
  between the trusses by statics;
* one influence line case per stringer line.

Combinations: Table 3.4.1-1 rows of Art. 3.7 with the factors the Guide's
Design Example uses (AASHTO LRFD 2007): Strength I ``1.25 DC + 1.75 PL``,
Strength III ``γp DC + 1.40 WS``, Service I ``DC + PL + 0.30 WS``.

The maintenance vehicle (Art. 3.2, H5 or H10) is no static case: it moves on
the stringer lines' influence lines in Design → Bridge Live Load
(:mod:`core.bridges.maintenance`).

Not generated: fatigue (Art. 3.5), the lateral frame force of Art.
7.1.1 (it needs the factored chord forces; :func:`pedestrian.lateral_frame_force`),
temperature and earthquake.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from opensees_studio.core.bridges import aashto_lrfd as lrfd
from opensees_studio.core.bridges import pedestrian as ped
from opensees_studio.core.bridges.truss import (
    BRIDGE_GROUP_COLOURS,
    BRIDGE_GROUPS,
    TRUSS_GROUPS,
    BridgeError,
    TrussBridge,
    TrussBridgeSpec,
    _gravity,
    _sections,
    build_truss_bridge,
)
from opensees_studio.core.generated import GeneratedModel
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.core.warehouse import force_from_kn, portable

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

#: The members a pony truss has: no overhead bracing or struts.
FOOTBRIDGE_GROUPS = tuple(g for g in BRIDGE_GROUPS if g not in ("top_bracing", "struts"))

#: Shapes of the Guide's Design Example (HSS trusses, W8x10 floor beams,
#: 3 x 3 x 1/4 tubes under the deck); the stringers are not in the example.
DEFAULT_FOOTBRIDGE_SHAPES: dict[str, str] = {
    "top_chords": "HSS6X3X5_16",
    "bottom_chords": "HSS6X3X5_16",
    "end_posts": "HSS6X3X5_16",
    "verticals": "HSS5X3X5_16",
    "diagonals": "HSS4X3X1_4",
    "floor_beams": "W8X10",
    "stringers": "W8X10",
    "bottom_bracing": "HSS3X3X1_4",
}

#: Load factors the Guide's Design Example takes from AASHTO LRFD (2007).
STRENGTH_I_PL = 1.75
STRENGTH_III_WS = 1.40
SERVICE_I_WS = 0.30


def footbridge_spec(
    span: float = 21.9456,
    panels: int = 12,
    depth: float = 1.524,
    width: float = 3.2004,
    deck: float = 3.048,
    stringers: int = 3,
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0),
    tubes: str = "across",
) -> TrussBridgeSpec:
    """A pony truss spec; the defaults are the Guide's example (72 ft, 12 panels, 5 ft deep,
    trusses 10.5 ft apart, a 10 ft deck, the tubes' wider side across the bridge), in metres."""
    return TrussBridgeSpec(
        span=span,
        panels=panels,
        depth=depth,
        truss_type="pratt",
        width=width,
        roadway=deck,
        stringers=stringers,
        origin=origin,
        end_posts="vertical",
        half_through=True,
        tubes=tubes,
    )


@dataclass(frozen=True)
class FootbridgeWind:
    """The wind of Art. 3.4 (AASHTO Signs Eq. 3-1)."""

    speed: float
    """Basic wind speed, m/s."""
    kz: float = 1.0
    gust: float = ped.MIN_GUST
    importance: float = ped.WIND_IMPORTANCE
    drag: float = 2.0
    """Cd of the trusses' members (AASHTO Signs Table 3-6)."""
    deck_drag: float = 2.0
    """Cd of the deck's edge (the example takes the trusses' 2.0)."""


@dataclass(frozen=True)
class FootbridgeLoads:
    """The loads of a pedestrian bridge, SI."""

    deck_load: float = 25.0 * ped.PSF
    """Deck and floor system, Pa over the width between trusses (the example's 25 psf)."""
    railing_weight: float = 0.0
    """kN/m on each side, on the bottom chords."""
    pedestrian_load: float = ped.PEDESTRIAN_LOAD
    """Pa over the clear deck (Art. 3.1)."""
    deck_depth: float = 10.0 * ped.INCH
    """Deck and stringers seen by the wind, m (the example's 10 in.)."""
    wind: FootbridgeWind | None = None
    influence_stations: int = 4


@dataclass
class FootbridgeSummary:
    dc_deck: float = 0.0
    """kN/m of bridge."""
    pl: float = 0.0
    """kN/m of bridge."""
    pressure: float = 0.0
    """``Pz`` of the trusses, Pa."""
    wind_shear: float = 0.0
    """kN."""
    wind_uplift: float = 0.0
    """kN."""
    vehicle: str = ""
    """H5, H10 or empty (Table 3.2-1)."""
    notes: list[str] = field(default_factory=list)


@dataclass
class FootbridgePlan:
    bridge: TrussBridge
    model: GeneratedModel
    summary: FootbridgeSummary = field(default_factory=FootbridgeSummary)


def _face(section: Any, metres: float, across: bool = True) -> float:
    """The width a member shows in the truss's elevation, m.

    A tube's depth ``d`` stands along local z: in the truss's plane it faces
    the wind; turned ``across`` (:data:`core.bridges.truss.TUBE_ORIENTATIONS`)
    its width ``b`` does.
    """
    shape = getattr(section, "shape", None)
    kind = getattr(shape, "kind", None)
    if kind == "pipe":
        return float(shape.od) * metres  # type: ignore[union-attr]
    if kind in ("rect", "tube"):
        return float(shape.b if across else shape.d) * metres  # type: ignore[union-attr]
    if kind == "angle":
        return float(min(shape.d, shape.b)) * metres  # type: ignore[union-attr]
    if kind in ("ishape", "channel", "tee"):
        return float(shape.d) * metres  # type: ignore[union-attr]
    raise BridgeError(
        "A truss member has no shape to take its face to the wind from: choose an AISC "
        "tube, pipe, angle or W shape."
    )


def _wind(
    spec: TrussBridgeSpec,
    bridge: TrussBridge,
    loads: FootbridgeLoads,
    site: FootbridgeWind,
    scratch: Project,
    sign: float,
    metres: float,
    units: UnitSystem,
    summary: FootbridgeSummary,
) -> list[Any]:
    from opensees_studio.core.loads import NodalLoad

    if site.speed <= 0.0:
        raise BridgeError("The wind speed must be positive.")
    try:
        pressure = ped.signs_wind_pressure(
            site.speed, kz=site.kz, gust=site.gust, importance=site.importance, drag=1.0
        )
    except lrfd.AashtoError as exc:
        raise BridgeError(str(exc)) from exc
    summary.pressure = pressure * site.drag
    sections = {s.id: s for s in scratch.sections}
    elements = {e.id: e for e in bridge.elements}
    coords = {n.id: n.coords for n in bridge.nodes}
    windward = 0 if sign > 0.0 else 1
    items: list[NodalLoad] = []
    shear = uplift = 0.0

    def push(node: int, fy: float, fz: float = 0.0) -> None:
        across = portable(force_from_kn(sign * fy / 1000.0, units))
        up = portable(force_from_kn(fz / 1000.0, units))
        items.append(NodalLoad(node_id=node, forces=(0.0, across, up, 0.0, 0.0, 0.0)))

    for t in (0, 1):
        for element_id in bridge.truss_members[t]:
            element = elements[element_id]
            i, j = element.nodes
            pi, pj = coords[i], coords[j]
            length = math.dist((pi[0], pi[2]), (pj[0], pj[2])) * metres
            face = _face(sections[element.section_id], metres, spec.tubes == "across")
            force = summary.pressure * face * length
            shear += force
            push(i, force / 2.0)
            push(j, force / 2.0)
    panel = spec.panel * metres
    width = spec.width * metres
    deck = spec.roadway * metres
    # The windward quarter point of the deck, from the windward truss.
    lever = width / 2.0 - deck / 4.0
    windward_share = 1.0 - lever / width
    line = ped.vertical_wind_line(deck)
    last = len(bridge.bottom[windward]) - 1
    for k in range(last + 1):
        tributary = panel / 2.0 if k in (0, last) else panel
        force = pressure * site.deck_drag * loads.deck_depth * tributary
        shear += force
        push(bridge.bottom[windward][k], force)
        up = line * tributary
        uplift += up
        push(bridge.bottom[windward][k], 0.0, windward_share * up)
        push(bridge.bottom[1 - windward][k], 0.0, (1.0 - windward_share) * up)
    summary.wind_shear = shear / 1000.0
    summary.wind_uplift = uplift / 1000.0
    return items


def plan_footbridge(
    project: Project,
    spec: TrussBridgeSpec,
    *,
    sections: Mapping[str, int | None] | None = None,
    loads: FootbridgeLoads | None = None,
    group_names: Mapping[str, str] | None = None,
) -> FootbridgePlan:
    """Plan the pony truss ``spec`` (see :func:`footbridge_spec`) without changing ``project``.

    Raises:
        BridgeError: not a 3D frame model, or numbers that are no bridge.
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
    if not spec.half_through or spec.end_posts != "vertical":
        raise BridgeError("A pedestrian bridge here is a half-through truss with vertical ends.")
    spec.check()
    scratch = project.model_copy(deep=True)
    ids, new_sections = _sections(project, scratch, dict(sections or {}), DEFAULT_FOOTBRIDGE_SHAPES)
    bridge = build_truss_bridge(
        spec, ids, first_node_id=project.next_node_id(), first_element_id=project.next_element_id()
    )
    model = GeneratedModel(
        sections=new_sections, nodes=bridge.nodes, elements=bridge.elements, workspace="bridge"
    )
    scratch.nodes.extend(bridge.nodes)
    scratch.elements.extend(bridge.elements)
    groups = section_groups(
        {g: m for g, m in bridge.members.items() if m},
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
    summary = FootbridgeSummary()
    vehicle = ped.maintenance_vehicle(spec.roadway * metres)
    summary.vehicle = vehicle.name if vehicle is not None else ""
    plan = FootbridgePlan(bridge=bridge, model=model, summary=summary)
    model.notes.append(
        f"Half-through Pratt truss, {spec.panels} panels of {format_number(spec.panel)}, "
        f"{len(bridge.elements)} members (AASHTO Guide Specifications for Pedestrian Bridges)."
    )
    if loads is None:
        return plan
    if min(loads.deck_load, loads.railing_weight, loads.pedestrian_load, loads.deck_depth) < 0.0:
        raise BridgeError("The deck, railing, pedestrian load and deck depth cannot be negative.")

    def per_length(kn_per_m: float) -> float:
        return force_from_kn(kn_per_m, units) * metres

    dead = dead_pattern(project, scratch, model)
    width_m = spec.width * metres
    deck_m = spec.roadway * metres
    summary.dc_deck = loads.deck_load * width_m / 1000.0 + 2.0 * loads.railing_weight
    summary.pl = loads.pedestrian_load * deck_m / 1000.0
    elements = {e.id: e for e in bridge.elements}
    coords = {n.id: n.coords for n in bridge.nodes}
    count = len(bridge.stringer_lines)
    stringers = bridge.members["stringers"]
    dc = _gravity(
        stringers, elements, coords, per_length(loads.deck_load * width_m / 1000.0 / count)
    )
    dc += _gravity(
        bridge.members["bottom_chords"], elements, coords, per_length(loads.railing_weight)
    )
    if dc:
        model.pattern_loads.append((dead.id, "element_loads", dc))

    bases = ["PL"] + (["WS +Y", "WS -Y"] if loads.wind is not None else [])
    names = unique_names(scratch, bases)
    series, patterns, cases = make_load_cases(scratch, names)
    by_base: dict[str, tuple[int, int]] = {}
    for base, one_series, pattern, case in zip(bases, series, patterns, cases, strict=True):
        add_planned_case(scratch, model, one_series, pattern, case)
        by_base[base] = (pattern.id, case.id)
    pl = _gravity(stringers, elements, coords, per_length(summary.pl / count))
    if pl:
        model.pattern_loads.append((by_base["PL"][0], "element_loads", pl))
    if loads.wind is not None:
        for sign, base in ((1.0, "WS +Y"), (-1.0, "WS -Y")):
            items = _wind(spec, bridge, loads, loads.wind, scratch, sign, metres, units, summary)
            model.pattern_loads.append((by_base[base][0], "nodal_loads", merged_nodal_loads(items)))
        model.notes.append(
            f"Guide Art. 3.4 wind (AASHTO Signs Eq. 3-1): V = {format_number(loads.wind.speed)} "
            f"m/s, Kz {format_number(loads.wind.kz)}, G {format_number(loads.wind.gust)}, Ir "
            f"{format_number(loads.wind.importance)}, Cd {format_number(loads.wind.drag)}: Pz = "
            f"{format_number(summary.pressure)} Pa on both trusses and the deck edge; vertical "
            f"0.020 ksf on the deck at its windward quarter point. Horizontal "
            f"{format_number(summary.wind_shear)} kN, uplift "
            f"{format_number(summary.wind_uplift)} kN."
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
        f"DC: steel, deck {format_number(summary.dc_deck)} kN/m. PL 90 psf: "
        f"{format_number(summary.pl)} kN/m on the whole deck (pattern it with the influence "
        "lines). Maintenance vehicle (Table 3.2-1): "
        + (summary.vehicle or "none under 7 ft")
        + ", only where vehicles are not kept off: Design → Bridge Live Load moves it on the "
        "influence lines (Strength I only). Check Art. 5 (L/360), "
        "Art. 6 (3.0 Hz vertical, 1.3 Hz lateral) and the U-frames of Art. 7.1."
    )
    return plan


def _combinations(
    project: Project,
    scratch: Project,
    model: GeneratedModel,
    dead_id: int,
    by_base: Mapping[str, tuple[int, int]],
) -> None:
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

    def combine(name: str, dc: float, extra: list[tuple[str, float]]) -> None:
        if name in used:
            return
        terms = [CombinationTerm(ref_id=i, factor=dc) for i in dead_cases]
        terms += [CombinationTerm(ref_id=by_base[b][1], factor=f) for b, f in extra]
        combination = LoadCombination(id=next_id + len(model.combinations), name=name, terms=terms)
        model.combinations.append(combination)
        if name.startswith("Strength"):
            strength.append(combination.id)

    combine("Strength I", dc_max, [("PL", STRENGTH_I_PL)])
    for base in ("WS +Y", "WS -Y"):
        if base in by_base:
            combine(f"Strength III {base} max", dc_max, [(base, STRENGTH_III_WS)])
            combine(f"Strength III {base} min", dc_min, [(base, STRENGTH_III_WS)])
    combine("Service I", 1.0, [("PL", 1.0)])
    for base in ("WS +Y", "WS -Y"):
        if base in by_base:
            combine(f"Service I {base}", 1.0, [("PL", 1.0), (base, SERVICE_I_WS)])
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
    "DEFAULT_FOOTBRIDGE_SHAPES",
    "FOOTBRIDGE_GROUPS",
    "TRUSS_GROUPS",
    "FootbridgeLoads",
    "FootbridgePlan",
    "FootbridgeSummary",
    "FootbridgeWind",
    "footbridge_spec",
    "plan_footbridge",
]
