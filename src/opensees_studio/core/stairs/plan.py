"""Plan a stair for a project: its frame, its loads and the code's combinations.

:func:`plan_stair` changes nothing; it returns a
:class:`~opensees_studio.core.generated.GeneratedModel` that
``commands.generated.insert_generated`` inserts as one undo step, or that a
script applies with ``GeneratedModel.apply``.

* The finishes (a dead load per area of plan) and the live load go on the
  stringers, half the flight's width to each, as a vertical load per length of
  plan; on the landing they go on the beams along the flights, each taking the
  strip of landing half way to its neighbours. The treads carry none of it as
  members: they only tie the stringers.
* The self weight is the project's ``DEAD`` case (created when it has none);
  the live load is a case of its own.
* The concentrated load on a tread and the loads on the handrails are local
  checks of the tread and of the rail, not of the frame: they are listed in the
  notes with the values of the code.

Live loads, read from the codes:

* ASCE 7-22 Table 4.3-1: stairs and exit ways 100 psf (4.79 kPa), one- and
  two-family dwellings 40 psf (1.92 kPa); 300 lb (1.33 kN) on a tread over
  2 in. × 2 in., not with the uniform load (4.15). Handrails 4.5.1: 200 lb
  (0.89 kN) in any direction, or 50 lb/ft (0.73 kN/m) along the rail (not for
  one- and two-family dwellings), not together.
* RNC-07 Arto. 10, Tabla 1: escaleras 500 kg/m² (CV), 250 (CVR); Arto. 10 b):
  barandas around stair wells 60 kg/m horizontal and 60 kg/m vertical at the
  top, together (single-family houses 30 and 30).
* NSCM Tabla 7.1.1: escaleras 500 kg/m²; Tabla 7.1.2: barandas of stair wells
  100 kg/m horizontal and 60 kg/m vertical (viviendas unifamiliares 100 and 30).

No Qt, no OpenSees.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import numpy as np

from opensees_studio.core.design.footfall import (
    BARE_STAIR_DAMPING,
    WALKER_KN,
    StairVibration,
    stair_vibration,
)
from opensees_studio.core.generated import GeneratedModel
from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.core.number_format import format_number
from opensees_studio.core.stairs.geometry import (
    STAIR_MEMBERS,
    Stair,
    StairError,
    StairSpec,
    build_stair,
)
from opensees_studio.core.units import UnitSystem
from opensees_studio.core.warehouse import force_from_kn, portable, pressure_from_kpa

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

#: AISC shapes the members take when no section is chosen.
DEFAULT_STAIR_SHAPES: dict[str, str] = {
    "stringer": "C10X15_3",
    "tread": "C4X5_4",
    "landing": "C8X11_5",
    "post": "HSS4X4X1_4",
}

#: Group names of the member kinds (translated by the caller).
STAIR_GROUPS: dict[str, str] = {
    "stringer": "Stringers",
    "tread": "Treads",
    "landing": "Landing beams",
    "post": "Landing posts",
}
STAIR_GROUP_COLOURS: dict[str, str] = {
    "stringer": "#1f77b4",
    "tread": "#ff7f0e",
    "landing": "#2ca02c",
    "post": "#d62728",
}

#: The codes whose combinations a stair takes, and where its live load comes from.
STAIR_CODES: tuple[str, ...] = ("asce7_lrfd", "asce7_asd", "rnc07", "nscm")

#: kgf in kN.
_KGF_KN = 9.80665e-3

#: Live load on stairs, kPa: (public, one- or two-family dwelling).
STAIR_LIVE_KPA: dict[str, tuple[float, float]] = {
    "asce7": (4.79, 1.92),  # ASCE 7-22 Table 4.3-1
    "rnc07": (500 * _KGF_KN, 500 * _KGF_KN),  # RNC-07 Tabla 1
    "nscm": (500 * _KGF_KN, 500 * _KGF_KN),  # NSCM Tabla 7.1.1
}

#: The local loads the code asks of a tread and a handrail (notes for the user).
STAIR_LOCAL_LOADS: dict[str, str] = {
    "asce7": (
        "ASCE 7-22: check each tread for 1.33 kN on 50 × 50 mm (4.15), not with the "
        "uniform load, and the handrails for 0.89 kN in any direction or 0.73 kN/m "
        "along the rail (4.5.1), not together."
    ),
    "rnc07": (
        "RNC-07 Arto. 10 b): check the handrails for 60 kg/m horizontal and 60 kg/m "
        "vertical together at their top (30 and 30 in a single-family house)."
    ),
    "nscm": (
        "NSCM Table 7.1.2: check the handrails for 100 kg/m horizontal and 60 kg/m "
        "vertical at their top (100 and 30 in a single-family house)."
    ),
}

#: Default dead load of treads and landing (grating or checker plate and its fixings), kPa.
DEFAULT_FINISH_KPA = 0.5


def code_family(code: str) -> str:
    """``asce7``, ``rnc07`` or ``nscm``: where a combination code takes its stair loads."""
    return "asce7" if code.startswith("asce7") else code


def stair_live_load(code: str, *, dwelling: bool = False) -> float:
    """The code's live load on a stair, kPa."""
    public, home = STAIR_LIVE_KPA[code_family(code)]
    return home if dwelling else public


@dataclass(frozen=True)
class StairLoads:
    """What a stair carries besides its own weight, in kPa whatever the project's units."""

    code: str = "asce7_lrfd"
    finish: float = DEFAULT_FINISH_KPA
    live: float | None = None
    """None takes the code's (:func:`stair_live_load`)."""
    dwelling: bool = False
    damping: float = BARE_STAIR_DAMPING
    """β of AISC Design Guide 11 4.3: 0.01 bare, 0.03 to 0.04 with soffit and frictional interfaces."""

    def live_kpa(self) -> float:
        return (
            stair_live_load(self.code, dwelling=self.dwelling) if self.live is None else self.live
        )


@dataclass
class StairPlan:
    """A stair and what inserting it adds to the project."""

    stair: Stair
    model: GeneratedModel = field(default_factory=GeneratedModel)
    vibration: StairVibration | None = None
    """DG11 4.3 of a straight stair (a linear flight); None for the others or without loads."""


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
    for kind in STAIR_MEMBERS:
        section_id = chosen.get(kind)
        if section_id is not None:
            if section_id not in existing:
                raise StairError(f"Section {section_id} ({kind}) is not in the project.")
            ids[kind] = int(section_id)
            continue
        name = DEFAULT_STAIR_SHAPES[kind]
        if name not in created:
            section = shape_to_elastic_section(
                get_shape(name),
                elastic_modulus=e,
                shear_modulus=e / 2.6,
                section_id=scratch.next_section_id(),
                units=units,
                ndm=project.ndm,
                with_shear_areas=True,
            )
            if material is not None:
                section = linked(section, material, units)
            scratch.sections.append(section)
            new.append(section)
            created[name] = section.id
        ids[kind] = created[name]
    return ids, new


def area_loads(stair: Stair, pressure: float) -> list[Any]:
    """Vertical loads on the stringers and the landing beams from ``pressure`` on the plan.

    ``pressure`` is in the project's force per area; each load is uniform along
    its member, given in the member's local axes.
    """
    from opensees_studio.core.loads import UniformElementLoad

    nodes = {n.id: n for n in stair.nodes}
    elements = {e.id: e for e in stair.elements}
    half = stair.spec.width / 2.0
    widths: dict[int, float] = dict.fromkeys(
        (e for flight in stair.flights for line in flight.stringers for e in line), half
    )
    widths.update(stair.landing_lines)
    loads: list[Any] = []
    for element_id in sorted(widths):
        pi, pj = (nodes[n].coords for n in elements[element_id].nodes)
        axis = np.asarray(pj, dtype=float) - np.asarray(pi, dtype=float)
        length = float(np.linalg.norm(axis))
        plan = float(np.hypot(axis[0], axis[1]))
        w = pressure * widths[element_id] * plan / length
        axes = frame_local_axes(3, pi, pj)
        assert axes is not None
        vector = np.array([0.0, 0.0, -w])
        wx, wy, wz = (portable(float(np.dot(vector, a))) for a in axes)
        loads.append(UniformElementLoad(element_id=element_id, wx=wx, wy=wy, wz=wz))
    return loads


def flight_vibration(
    scratch: Project, stair: Stair, finish: float, damping: float
) -> StairVibration:
    """DG11 4.3 of a straight stair in ``scratch`` (which holds its members and sections).

    ``finish`` is the dead load on the plan in the project's pressure. The two
    stringers give the stiffness (their strong axis vertically, the weak one
    laterally); the weight is every member's self weight plus the finish, no
    live load (DG11 takes the actual weight).
    """
    from opensees_studio.core.self_weight import weight_per_length
    from opensees_studio.core.units import gravity, metres_per_unit, newtons_per_unit

    spec = stair.spec
    elements = {e.id: e for e in scratch.elements}
    nodes = {n.id: n for n in scratch.nodes}
    sections = {s.id: s for s in scratch.sections}
    units = scratch.meta.units
    # A section with no material behind it weighs nothing in the analysis; the
    # frequency still needs the steel's weight (7850 kg/m³).
    steel = 7850.0 * 9.80665 * metres_per_unit(units) ** 3 / newtons_per_unit(units)
    weight = finish * spec.plan_area()
    for element in stair.elements:
        pi, pj = (np.asarray(nodes[n].coords, dtype=float) for n in element.nodes)
        member: Any = elements[element.id]
        w = weight_per_length(scratch, member) or steel * float(
            getattr(sections[member.section_id], "A", 0.0)
        )
        weight += w * float(np.linalg.norm(pj - pi))
    first: Any = elements[stair.members["stringer"][0]]
    stringer: Any = sections[first.section_id]  # an elastic section, from its shape
    strong, weak = stringer.Iy or stringer.Iz, stringer.Iz
    run = spec.risers * spec.going
    return stair_vibration(
        vertical_stiffness=2.0 * stringer.E * max(strong, weak),
        lateral_stiffness=2.0 * stringer.E * min(strong, weak),
        weight=weight,
        length=float(np.hypot(run, spec.height)),
        inclination=float(np.arctan2(spec.height, run)),
        damping=damping,
        g=gravity(units),
        walker=force_from_kn(WALKER_KN, units),
    )


def plan_stair(
    project: Project,
    spec: StairSpec,
    *,
    sections: Mapping[str, int | None] | None = None,
    loads: StairLoads | None = None,
    group_names: Mapping[str, str] | None = None,
) -> StairPlan:
    """Plan ``spec`` for ``project`` without changing it.

    Raises:
        StairError: when the project is not a 3D frame model or the numbers do
            not describe a stair.
    """
    from opensees_studio.core.code_combinations import CODES, envelope_groups, generate_for_code
    from opensees_studio.core.combinations import CombinationTerm, LoadCombination
    from opensees_studio.core.defaults import make_dead_load_case, make_load_cases
    from opensees_studio.core.loads import PlainLoadPattern
    from opensees_studio.core.member_groups import section_groups

    if (project.ndm, project.ndf) != (3, 6):
        raise StairError(
            "A stair needs a 3D frame model (ndm = 3, ndf = 6); this project is "
            f"ndm = {project.ndm}, ndf = {project.ndf}."
        )
    if loads is not None and (loads.code not in CODES or loads.code not in STAIR_CODES):
        raise StairError(f"Unknown combination code {loads.code!r}.")
    if loads is not None and not (loads.finish >= 0.0 and loads.live_kpa() >= 0.0):
        raise StairError("The loads on the stair cannot be negative.")
    scratch = project.model_copy(deep=True)
    section_ids, new_sections = _sections(project, scratch, dict(sections or {}))
    stair = build_stair(
        spec,
        section_ids,
        first_node_id=project.next_node_id(),
        first_element_id=project.next_element_id(),
    )
    model = GeneratedModel(
        sections=new_sections, nodes=stair.nodes, elements=stair.elements, workspace="stair"
    )
    plan = StairPlan(stair=stair, model=model)
    scratch.nodes.extend(stair.nodes)
    scratch.elements.extend(stair.elements)
    groups = section_groups(
        {k: v for k, v in stair.members.items() if v},
        elements=stair.elements,
        sections=scratch.sections,
        names={**STAIR_GROUPS, **(group_names or {})},
        colours=STAIR_GROUP_COLOURS,
        taken={g.name for g in project.groups},
        first_id=scratch.next_group_id(),
    )
    scratch.groups.extend(groups)
    model.groups.extend(groups)
    if loads is None:
        return plan

    units = project.meta.units

    def add_case(series: Any, pattern: Any, case: Any) -> None:
        for target, planned, item in (
            (scratch.time_series, model.time_series, series),
            (scratch.load_patterns, model.patterns, pattern),
            (scratch.analyses, model.cases, case),
        ):
            target.append(item)
            planned.append(item)

    dead = next(
        (p for p in project.load_patterns if isinstance(p, PlainLoadPattern) and p.self_weight),
        None,
    )
    if dead is None:
        add_case(*make_dead_load_case(scratch))
        dead = model.patterns[-1]
    if loads.finish > 0.0:
        model.pattern_loads.append(
            (dead.id, "element_loads", area_loads(stair, pressure_from_kpa(loads.finish, units)))
        )
    live_ids: list[int] = []
    live = loads.live_kpa()
    if live > 0.0:
        taken = {p.name for p in scratch.load_patterns} | {c.name for c in scratch.analyses}
        name, n = "STAIR LIVE", 2
        while name in taken:
            name, n = f"STAIR LIVE ({n})", n + 1
        (series,), (pattern,), (case,) = make_load_cases(scratch, [name])
        add_case(series, pattern, case)
        live_ids.append(case.id)
        model.pattern_loads.append(
            (pattern.id, "element_loads", area_loads(stair, pressure_from_kpa(live, units)))
        )
    model.notes.append(
        f"Live load {format_number(live)} kPa on the plan of the stair. "
        + STAIR_LOCAL_LOADS[code_family(loads.code)]
    )
    if spec.kind == "straight" and loads.damping > 0.0:
        vib = flight_vibration(
            scratch, stair, pressure_from_kpa(loads.finish, units), loads.damping
        )
        plan.vibration = vib
        failures = vib.failures()
        model.notes.append(
            f"Walking vibration (AISC Design Guide 11, 4.3, β = {format_number(loads.damping)}): "
            f"vertical {format_number(vib.vertical_hz)} Hz (≥ 5), lateral "
            f"{format_number(vib.lateral_hz)} Hz (≥ 2.5), normal descent "
            f"{format_number(100 * vib.normal)} %g (≤ 1.7), rapid descent "
            f"{format_number(100 * vib.rapid)} %g (≤ 3), rapid group "
            f"{format_number(100 * vib.group)} %g (≤ 4.5 where people stand on the stair). "
            + ("Does not pass: " + ", ".join(failures) + "." if failures else "Passes.")
        )
    elif spec.kind != "straight":
        model.notes.append(
            "Walking vibration: AISC Design Guide 11 4.3 covers stairs that are linear "
            "in plan; check a U or L stair with a modal analysis (DG11 chapter 7)."
        )

    dead_cases = [
        c.id
        for c in scratch.analyses
        if c.type == "Static" and dead.id in getattr(c, "pattern_ids", ())
    ]
    roles: dict[str, list[int]] = {"D": dead_cases}
    if live_ids:
        roles["L"] = live_ids
    case_names = {c.id: c.name or str(c.id) for c in scratch.analyses}
    generated = generate_for_code(loads.code, roles, case_names=case_names)
    used = {c.name for c in project.combinations}
    fresh = [g for g in generated if g.name not in used]
    next_id = scratch.next_combination_id()
    by_group: dict[str, list[int]] = {g: [] for g in envelope_groups(fresh)}
    for combo in fresh:
        combination = LoadCombination(
            id=next_id + len(model.combinations), name=combo.name, terms=combo.terms
        )
        model.combinations.append(combination)
        by_group[combo.group].append(combination.id)
    for group, ids in by_group.items():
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
    return plan


__all__ = [
    "DEFAULT_FINISH_KPA",
    "DEFAULT_STAIR_SHAPES",
    "STAIR_CODES",
    "STAIR_GROUPS",
    "STAIR_LIVE_KPA",
    "StairLoads",
    "StairPlan",
    "area_loads",
    "code_family",
    "plan_stair",
    "stair_live_load",
]
