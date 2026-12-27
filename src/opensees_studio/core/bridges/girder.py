"""A straight continuous steel I-girder bridge with a composite concrete deck.

The line-girder analysis of AASHTO LRFD 4.6.2.2 (the approximate method the
Steel Bridge Design Handbook design examples use): every girder of the
cross-section is a continuous beam of its own, on bearings at the abutments
and piers, and the live load reaches it through the distribution factors of
:mod:`core.bridges.distribution`. As the girders are equal and share the
permanent loads equally, one girder line is modelled for all of them (at
``y`` of the origin); the interior and exterior girders differ only in their
distribution factors and effective deck width, which the check applies. The
cross-frames are joints along the line, at equal spacing in each span, and are
the brace points of the bottom flange (``GirderBridgeDesign.bracing``).

Loads, each spread equally over the girders (4.6.2.2.1):

* ``DC1`` (the project's self-weight pattern; on the steel alone): the steel,
  the deck slab over the full width (with its integral wearing surface), the
  haunch over each top flange, the overhang taper (a triangle of the haunch
  depth from the exterior flange tip to the deck edge), stay-in-place forms
  between the flanges and an allowance for cross-frames and details;
* ``DC2`` (long-term composite): the barriers;
* ``DW`` (long-term composite): the future wearing surface over the roadway;
* an influence line case on the girder (a unit load walking along it).

Combinations: Strength I and Service I of Table 3.4.1-1 with the permanent
loads only; the live load is applied by the girder check from the influence
lines. The girders are the steel section alone: a prismatic girder's moments
do not depend on its stiffness, its deflections do.

Units: the geometry in project units, the loads SI, like the other bridge
planners. No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from opensees_studio.core.bridges import aashto_lrfd as lrfd
from opensees_studio.core.bridges.truss import BridgeError, _gravity, _sections
from opensees_studio.core.generated import GeneratedModel
from opensees_studio.core.geometry.elements import ElasticBeamColumn
from opensees_studio.core.geometry.node import Node, Restraint6
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import UnitSystem, length_scale, stress_scale
from opensees_studio.core.warehouse import force_from_kn, portable

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

GIRDER_GROUPS = {"girders": "Girders"}
GIRDER_GROUP_COLOURS = {"girders": "#1f4e79"}
DEFAULT_GIRDER_SHAPE = "W40X249"

#: Table 3.5.1-1: normal-weight concrete, f'c up to 5.0 ksi (N/m³).
CONCRETE_UNIT_WEIGHT = 0.145 * lrfd.KIP / lrfd.FOOT**3
PSF = lrfd.KIP / 1000.0 / lrfd.FOOT**2
KSI = lrfd.KIP / (lrfd.FOOT / 12.0) ** 2

_FREE: Restraint6 = (False, False, False, False, False, False)
_PINNED_BEARING: Restraint6 = (True, True, True, True, False, False)
_ROLLER_BEARING: Restraint6 = (False, True, True, True, False, False)


@dataclass(frozen=True)
class GirderBridgeSpec:
    """The geometry, in project units."""

    spans: tuple[float, ...] = (27.432, 27.432)
    girders: int = 4
    spacing: float = 3.048
    overhang: float = 1.0668
    """Deck edge beyond the centre of an exterior girder."""
    barrier_width: float = 0.4572
    """Base of each barrier: the roadway ends at its inside face."""
    cross_frames: int = 6
    """Bays of cross-frames in each span (equal spacing)."""
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0)

    def check(self) -> None:
        if not self.spans or min(self.spans) <= 0.0:
            raise BridgeError("Every span must be positive.")
        if self.girders < 4:
            raise BridgeError(
                "Four or more girders: the distribution factors of AASHTO 4.6.2.2 need them."
            )
        if self.spacing <= 0.0 or self.overhang < 0.0 or self.barrier_width < 0.0:
            raise BridgeError(
                "The spacing must be positive, the overhang and barriers not negative."
            )
        if self.cross_frames < 1:
            raise BridgeError("At least one cross-frame bay per span.")

    @property
    def width(self) -> float:
        return (self.girders - 1) * self.spacing + 2.0 * self.overhang

    @property
    def roadway(self) -> float:
        return self.width - 2.0 * self.barrier_width

    @property
    def de(self) -> float:
        return self.overhang - self.barrier_width

    def offsets(self) -> list[float]:
        """``y`` of each girder, from one exterior girder to the other."""
        half = (self.girders - 1) * self.spacing / 2.0
        return [-half + k * self.spacing for k in range(self.girders)]


@dataclass(frozen=True)
class GirderBridgeLoads:
    """Deck and permanent loads, SI (m, Pa, N/m³, kN/m)."""

    deck_thickness: float = 0.2159
    """Total, with the integral wearing surface."""
    integral_wearing: float = 0.0127
    haunch: float = 0.0508
    """From the bottom of the top flange to the bottom of the deck."""
    concrete_unit_weight: float = CONCRETE_UNIT_WEIGHT
    fc: float = 4.0 * KSI
    modular_ratio: float = 8.0
    forms: float = 15.0 * PSF
    """Stay-in-place forms between the flanges, Pa."""
    details: float = 0.018 * lrfd.KLF / 1000.0
    """Cross-frames, stiffeners and details per girder, kN/m."""
    barrier_weight: float = 0.520 * lrfd.KLF / 1000.0
    """Each barrier, kN/m."""
    future_wearing: float = 25.0 * PSF
    """Future wearing surface over the roadway, Pa."""
    rebar_ratio: float = 0.01
    """Longitudinal bars as a fraction of the deck area, two thirds on top (6.10.1.7)."""
    rebar_top_depth: float = 0.0757
    rebar_bottom_depth: float = 0.1547
    """From the top of the structural deck to each layer (Example 2B: 2.98 and 6.09 in.)."""
    rebar_fy: float = 60.0 * KSI
    stations: int = 10
    """Stops of the unit load in each cross-frame bay."""


@dataclass
class GirderBridgeSummary:
    lanes: int = 0
    dc1: float = 0.0
    """kN/m per girder, without the steel."""
    dc2: float = 0.0
    dw: float = 0.0
    breakdown: dict[str, float] = field(default_factory=dict)


@dataclass
class GirderBridgePlan:
    model: GeneratedModel
    lines: list[list[int]]
    summary: GirderBridgeSummary


def _flange(section: Any, metres: float) -> tuple[float, float]:
    shape = getattr(section, "shape", None)
    bf, tf = getattr(shape, "bf", None), getattr(shape, "tf", None)
    if bf is None or tf is None:
        raise BridgeError("The girders must be I-shapes (a flange width and thickness).")
    return float(bf) * metres, float(tf) * metres


@dataclass
class GirderLines:
    """The joints and members of the girder line."""

    nodes: list[Node]
    elements: list[ElasticBeamColumn]
    members: dict[str, list[int]]
    lines: list[list[int]]
    """The members of the girder line from the first bearing (one line)."""


def build_girders(
    spec: GirderBridgeSpec,
    section_id: int,
    *,
    first_node_id: int = 1,
    first_element_id: int = 1,
) -> GirderLines:
    """The girder line of ``spec``: a joint at each cross-frame, bearings at the supports."""
    spec.check()
    ox, oy, oz = spec.origin
    nodes: list[Node] = []
    elements: list[ElasticBeamColumn] = []
    members: dict[str, list[int]] = {"girders": []}
    lines: list[list[int]] = []
    next_node, next_element = first_node_id, first_element_id
    stations = [0.0]
    supports = [0]
    for span in spec.spans:
        start = stations[-1]
        for k in range(1, spec.cross_frames + 1):
            stations.append(start + span * k / spec.cross_frames)
        supports.append(len(stations) - 1)
    for y in (0.0,):
        kind = "girders"
        line_nodes = []
        for k, x in enumerate(stations):
            restraint = _FREE
            if k in supports:
                restraint = _PINNED_BEARING if k == 0 else _ROLLER_BEARING
            nodes.append(
                Node(
                    id=next_node,
                    coords=(portable(ox + x), portable(oy + y), portable(oz)),
                    restraint=restraint,
                )
            )
            line_nodes.append(next_node)
            next_node += 1
        line = []
        for i, j in itertools.pairwise(line_nodes):
            elements.append(
                ElasticBeamColumn(
                    id=next_element, nodes=(i, j), section_id=section_id, auto_mesh=False
                )
            )
            members[kind].append(next_element)
            line.append(next_element)
            next_element += 1
        lines.append(line)
    return GirderLines(nodes=nodes, elements=elements, members=members, lines=lines)


def plan_girder_bridge(
    project: Project,
    spec: GirderBridgeSpec,
    loads: GirderBridgeLoads | None = None,
    *,
    section: int | None = None,
    group_names: Mapping[str, str] | None = None,
) -> GirderBridgePlan:
    """Plan ``spec`` for ``project`` without changing it."""
    from opensees_studio.core.analysis import InfluenceLineCase
    from opensees_studio.core.defaults import make_load_cases
    from opensees_studio.core.design.girder_bridge_model import GirderBridgeDesign, GirderLine
    from opensees_studio.core.design.settings import DesignSettings
    from opensees_studio.core.member_groups import section_groups
    from opensees_studio.core.towers.plan import add_planned_case, dead_pattern, unique_names

    if (project.ndm, project.ndf) != (3, 6):
        raise BridgeError(
            "A bridge needs a 3D frame model (ndm = 3, ndf = 6); this project is "
            f"ndm = {project.ndm}, ndf = {project.ndf}."
        )
    spec.check()
    loads = loads or GirderBridgeLoads()
    if loads.deck_thickness <= loads.integral_wearing or loads.deck_thickness <= 0.0:
        raise BridgeError("The deck must be thicker than its integral wearing surface.")
    units = project.meta.units
    metres = length_scale(units, UnitSystem.SI_M_N)
    scratch = project.model_copy(deep=True)
    ids, new_sections = _sections(
        project, scratch, {"girders": section}, defaults={"girders": DEFAULT_GIRDER_SHAPE}
    )
    girder_section = next(s for s in scratch.sections if s.id == ids["girders"])
    bf, tf = _flange(girder_section, metres)

    built = build_girders(
        spec,
        ids["girders"],
        first_node_id=project.next_node_id(),
        first_element_id=project.next_element_id(),
    )
    nodes, elements, members, lines = built.nodes, built.elements, built.members, built.lines

    model = GeneratedModel(
        sections=new_sections, nodes=nodes, elements=elements, workspace="bridge"
    )
    scratch.nodes.extend(nodes)
    scratch.elements.extend(elements)
    groups = section_groups(
        {k: v for k, v in members.items() if v},
        elements=elements,
        sections=scratch.sections,
        names={**GIRDER_GROUPS, **(group_names or {})},
        colours=GIRDER_GROUP_COLOURS,
        taken={g.name for g in project.groups},
        first_id=scratch.next_group_id(),
    )
    scratch.groups.extend(groups)
    model.groups.extend(groups)

    # Loads per girder, SI.
    gamma = loads.concrete_unit_weight
    nb = spec.girders
    width = spec.width * metres
    roadway = spec.roadway * metres
    spacing = spec.spacing * metres
    overhang = spec.overhang * metres
    haunch_depth = max(loads.haunch - tf, 0.0)
    breakdown = {
        "slab": gamma * loads.deck_thickness * width / nb / 1000.0,
        "haunch": gamma * haunch_depth * bf / 1000.0,
        "overhang taper": gamma
        * 2.0
        * 0.5
        * max(overhang - bf / 2.0, 0.0)
        * loads.haunch
        / nb
        / 1000.0,
        "forms": loads.forms * max((nb - 1) * spacing - (nb - 1) * bf, 0.0) / nb / 1000.0,
        "details": loads.details,
    }
    summary = GirderBridgeSummary(breakdown=breakdown)
    summary.dc1 = sum(breakdown.values())
    summary.dc2 = 2.0 * loads.barrier_weight / nb
    summary.dw = loads.future_wearing * roadway / nb / 1000.0
    try:
        summary.lanes, _lane = lrfd.design_lanes(roadway)
    except lrfd.AashtoError as exc:
        raise BridgeError(str(exc)) from exc

    def per_length(kn_per_m: float) -> float:
        return force_from_kn(kn_per_m, units) * metres

    all_girders = [e for line in lines for e in line]
    element_map = {e.id: e for e in elements}
    coords = {n.id: n.coords for n in nodes}
    dead = dead_pattern(project, scratch, model)
    dc1_loads = _gravity(all_girders, element_map, coords, per_length(summary.dc1))
    if dc1_loads:
        model.pattern_loads.append((dead.id, "element_loads", dc1_loads))
    names = unique_names(scratch, ["DC2", "DW"])
    series, patterns, cases = make_load_cases(scratch, names)
    case_ids = {}
    for base, one_series, pattern, case in zip(("DC2", "DW"), series, patterns, cases, strict=True):
        add_planned_case(scratch, model, one_series, pattern, case)
        case_ids[base] = case.id
        load = summary.dc2 if base == "DC2" else summary.dw
        items = _gravity(all_girders, element_map, coords, per_length(load))
        if items:
            model.pattern_loads.append((pattern.id, "element_loads", items))
    dead_cases = [
        c.id
        for c in scratch.analyses
        if c.type == "Static" and dead.id in getattr(c, "pattern_ids", ())
    ]

    girder_lines = []
    first_case = scratch.next_analysis_id()
    for g, line in enumerate(lines):
        influence = InfluenceLineCase(
            id=first_case + g,
            name=unique_names(scratch, ["Influence girder"])[0],
            path=list(line),
            stations=max(1, min(int(loads.stations), 50)),
            load=-1.0,
        )
        scratch.analyses.append(influence)
        model.cases.append(influence)
        girder_lines.append(GirderLine(elements=line, influence_case=influence.id))

    _combinations(project, scratch, model, dead_cases, case_ids)

    to_stress = stress_scale(UnitSystem.SI_M_N, units)
    deck = GirderBridgeDesign(
        lines=girder_lines,
        spans=list(spec.spans),
        girders=nb,
        spacing=spec.spacing,
        overhang=spec.overhang,
        de=spec.de,
        slab=portable((loads.deck_thickness - loads.integral_wearing) / metres),
        haunch=portable(haunch_depth / metres),
        fc=portable(loads.fc * to_stress),
        modular_ratio=loads.modular_ratio,
        rebar_top=portable(
            loads.rebar_ratio * (loads.deck_thickness - loads.integral_wearing) * 2.0 / 3.0 / metres
        ),
        rebar_top_depth=portable(loads.rebar_top_depth / metres),
        rebar_bottom=portable(
            loads.rebar_ratio * (loads.deck_thickness - loads.integral_wearing) / 3.0 / metres
        ),
        rebar_bottom_depth=portable(loads.rebar_bottom_depth / metres),
        rebar_fy=portable(loads.rebar_fy * to_stress),
        bracing=portable(min(spec.spans) / spec.cross_frames),
        dc1_cases=dead_cases,
        dc2_cases=[case_ids["DC2"]],
        dw_cases=[case_ids["DW"]],
    )
    settings = (project.design or DesignSettings()).model_copy(update={"girder_bridge": deck})
    model.design = settings
    model.notes.append(
        f"Line-girder model of {nb} girders at {format_number(spec.spacing)} (one line), spans "
        + ", ".join(format_number(s) for s in spec.spans)
        + f"; {summary.lanes} design lane(s). Per girder: DC1 {format_number(summary.dc1)} kN/m "
        f"plus the steel, DC2 {format_number(summary.dc2)} kN/m, DW "
        f"{format_number(summary.dw)} kN/m. Run the cases, then Design → Girder Bridge puts "
        "HL-93 on the 'Influence girder' case, times the distribution factors of AASHTO "
        "4.6.2.2, and checks the girders."
    )
    return GirderBridgePlan(model=model, lines=lines, summary=summary)


def _combinations(
    project: Project,
    scratch: Project,
    model: GeneratedModel,
    dead_cases: list[int],
    case_ids: Mapping[str, int],
) -> None:
    """Strength I and Service I (Table 3.4.1-1) with the permanent loads only."""
    from opensees_studio.core.combinations import CombinationTerm, LoadCombination

    used = {c.name for c in project.combinations}
    next_id = scratch.next_combination_id()
    dc, _ = lrfd.PERMANENT_FACTORS["DC"]
    dw, _ = lrfd.PERMANENT_FACTORS["DW"]
    for name, f_dc, f_dw in (("Strength I (DC, DW)", dc, dw), ("Service I (DC, DW)", 1.0, 1.0)):
        if name in used:
            continue
        terms = [CombinationTerm(ref_id=i, factor=f_dc) for i in dead_cases]
        terms.append(CombinationTerm(ref_id=case_ids["DC2"], factor=f_dc))
        terms.append(CombinationTerm(ref_id=case_ids["DW"], factor=f_dw))
        model.combinations.append(
            LoadCombination(id=next_id + len(model.combinations), name=name, terms=terms)
        )


__all__ = [
    "DEFAULT_GIRDER_SHAPE",
    "GIRDER_GROUPS",
    "GIRDER_GROUP_COLOURS",
    "GirderBridgeLoads",
    "GirderBridgePlan",
    "GirderBridgeSpec",
    "GirderBridgeSummary",
    "GirderLines",
    "build_girders",
    "plan_girder_bridge",
]
