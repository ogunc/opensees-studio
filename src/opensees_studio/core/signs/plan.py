"""Plan a sign for a project: its frame, its loads and the code's combinations.

:func:`plan_sign` changes nothing; it returns a
:class:`~opensees_studio.core.generated.GeneratedModel` that
``commands.generated.insert_generated`` inserts as one undo step, or that a
script applies with ``GeneratedModel.apply``.

* The panel's weight (a pressure on its face) and the wind go on the rails,
  each taking half the panel to the rail below and above (the edge rails the
  half next to them); the studs take none. A rail part outside the panel (the
  arm of a flag sign) takes none either.
* The self weight is the project's ``DEAD`` case (created when it has none).
* Each wind case of :func:`core.signs.wind.sign_wind_cases` is a load case of
  its own and enters the combinations with one sign (``peak_cases``).

No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import numpy as np

from opensees_studio.core.generated import GeneratedModel
from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.core.signs.geometry import SIGN_MEMBERS, Sign, SignError, SignSpec, build_sign
from opensees_studio.core.signs.wind import SIGN_WIND_METHODS, SignWind, sign_wind_cases
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.core.warehouse import portable, pressure_from_kpa

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

#: AISC shapes the members take when no section is chosen.
DEFAULT_SIGN_SHAPES: dict[str, str] = {
    "post": "Pipe8STD",
    "rail": "HSS3X3X3_16",
    "stud": "HSS2X2X1_8",
}

#: Group names of the member kinds (translated by the caller).
SIGN_GROUPS: dict[str, str] = {"post": "Posts", "rail": "Rails", "stud": "Studs"}
SIGN_GROUP_COLOURS: dict[str, str] = {"post": "#1f77b4", "rail": "#ff7f0e", "stud": "#2ca02c"}

#: Default weight of the panel (sheet, frame of the face, lighting), kN/m².
DEFAULT_PANEL_DEAD_KPA = 0.25

_EPS = 1e-9


@dataclass(frozen=True)
class SignLoads:
    """The loads of a sign and the code that combines them."""

    code: str = "asce7_lrfd"
    panel_dead: float = DEFAULT_PANEL_DEAD_KPA
    """Weight of the panel per area of face, kN/m²."""
    wind: SignWind | None = None


@dataclass
class SignPlan:
    """The sign and what the project gains with it."""

    sign: Sign
    model: GeneratedModel = field(default_factory=GeneratedModel)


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
    for kind in SIGN_MEMBERS:
        section_id = chosen.get(kind)
        if section_id is not None:
            if section_id not in existing:
                raise SignError(f"Section {section_id} ({kind}) is not in the project.")
            ids[kind] = int(section_id)
            continue
        name = DEFAULT_SIGN_SHAPES[kind]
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


def _strips(sign: Sign) -> dict[int, float]:
    """Rail element id → height of panel it carries (project units)."""
    levels = sign.spec.rail_zs()
    bounds = [
        (
            levels[0] if k == 0 else (levels[k - 1] + z) / 2.0,
            levels[-1] if k == len(levels) - 1 else (z + levels[k + 1]) / 2.0,
        )
        for k, z in enumerate(levels)
    ]
    return {e: bounds[k][1] - bounds[k][0] for e, k in sign.rail_level.items()}


def panel_loads(
    sign: Sign,
    value: Callable[[float], float],
    breaks: tuple[float, ...],
    direction: tuple[float, float, float],
    *,
    metres: float,
) -> list[Any]:
    """Loads on the rails from a pressure along the panel.

    ``value`` is the pressure (project units) against the distance from the
    panel's left edge in metres, ``breaks`` where it jumps or kinks;
    ``direction`` the global unit vector it acts along. Each rail gets one
    trapezoidal load per smooth piece of its part inside the panel, in its own
    local axes; a piece over the whole member with the same value at both
    ends is a uniform load instead.
    """
    from opensees_studio.core.loads import TrapezoidalElementLoad, UniformElementLoad

    spec = sign.spec
    nodes = {n.id: n for n in sign.nodes}
    elements = {e.id: e for e in sign.elements}
    ox = spec.origin[0]
    left, right = spec.panel_left, spec.panel_right
    strip = _strips(sign)
    vector = np.asarray(direction, dtype=float)
    loads: list[Any] = []
    for element_id in sorted(sign.rail_level):
        element = elements[element_id]
        ci, cj = (nodes[n].coords for n in element.nodes)
        xa, xb = ci[0] - ox, cj[0] - ox
        length = xb - xa
        lo, hi = max(min(xa, xb), left), min(max(xa, xb), right)
        if hi - lo <= _EPS:
            continue
        axes = frame_local_axes(3, ci, cj)
        assert axes is not None
        cuts = [lo, *sorted(left + b / metres for b in breaks if lo < left + b / metres < hi), hi]
        for a, b in itertools.pairwise(cuts):
            if b - a <= _EPS:
                continue
            ua, ub = (a - left) * metres, (b - left) * metres
            nudge = 1e-9 * max(ub - ua, 1.0)
            wa = value(ua + nudge) * strip[element_id]
            wb = value(ub - nudge) * strip[element_id]
            start, end = (a - xa) / length, (b - xa) / length
            if start > end:
                start, end, wa, wb = end, start, wb, wa
            ga, gb = vector * wa, vector * wb
            la = [float(np.dot(ga, axis)) for axis in axes]
            lb = [float(np.dot(gb, axis)) for axis in axes]
            if start <= _EPS and end >= 1.0 - _EPS and wa == wb:
                wx, wy, wz = (portable(c) for c in la)
                loads.append(UniformElementLoad(element_id=element_id, wx=wx, wy=wy, wz=wz))
                continue
            loads.append(
                TrapezoidalElementLoad(
                    element_id=element_id,
                    x_start=portable(max(start, 0.0)),
                    x_end=portable(min(end, 1.0)),
                    wx_start=portable(la[0]),
                    wx_end=portable(lb[0]),
                    wy_start=portable(la[1]),
                    wy_end=portable(lb[1]),
                    wz_start=portable(la[2]),
                    wz_end=portable(lb[2]),
                )
            )
    return loads


def post_loads(
    sign: Sign,
    pressure: Callable[[float], float],
    width: float,
    direction: tuple[float, float, float],
    *,
    metres: float,
    pascal: float,
) -> list[Any]:
    """Uniform loads on the posts below the panel: ``pressure(z m)`` times the post's ``width``."""
    from opensees_studio.core.loads import UniformElementLoad

    nodes = {n.id: n for n in sign.nodes}
    elements = {e.id: e for e in sign.elements}
    oz = sign.spec.origin[2]
    vector = np.asarray(direction, dtype=float)
    loads: list[Any] = []
    for element_id in sorted(sign.post_elements):
        ci, cj = (nodes[n].coords for n in elements[element_id].nodes)
        za, zb = ci[2] - oz, cj[2] - oz
        if max(za, zb) > sign.spec.clearance + _EPS:
            continue
        w = pressure((za + zb) / 2.0 * metres) * pascal * width
        axes = frame_local_axes(3, ci, cj)
        assert axes is not None
        wx, wy, wz = (portable(float(np.dot(vector * w, axis))) for axis in axes)
        loads.append(UniformElementLoad(element_id=element_id, wx=wx, wy=wy, wz=wz))
    return loads


def _add_loads(model: GeneratedModel, pattern_id: int, loads: list[Any]) -> None:
    """``loads`` into ``pattern_id``: uniform ones as element loads, the others as distributed."""
    from opensees_studio.core.loads import UniformElementLoad

    uniform = [load for load in loads if isinstance(load, UniformElementLoad)]
    others = [load for load in loads if not isinstance(load, UniformElementLoad)]
    if uniform:
        model.pattern_loads.append((pattern_id, "element_loads", uniform))
    if others:
        model.pattern_loads.append((pattern_id, "distributed_loads", others))


def plan_sign(
    project: Project,
    spec: SignSpec,
    *,
    sections: Mapping[str, int | None] | None = None,
    loads: SignLoads | None = None,
    group_names: Mapping[str, str] | None = None,
) -> SignPlan:
    """Plan ``spec`` for ``project`` without changing it.

    Raises:
        SignError: when the project is not a 3D frame model or the numbers do
            not describe a sign.
    """
    from opensees_studio.core.code_combinations import CODES, envelope_groups, generate_for_code
    from opensees_studio.core.combinations import CombinationTerm, LoadCombination
    from opensees_studio.core.defaults import make_dead_load_case, make_load_cases
    from opensees_studio.core.loads import PlainLoadPattern
    from opensees_studio.core.member_groups import section_groups

    if (project.ndm, project.ndf) != (3, 6):
        raise SignError(
            "A sign needs a 3D frame model (ndm = 3, ndf = 6); this project is "
            f"ndm = {project.ndm}, ndf = {project.ndf}."
        )
    if loads is not None and loads.code not in CODES:
        raise SignError(f"Unknown combination code {loads.code!r}.")
    scratch = project.model_copy(deep=True)
    section_ids, new_sections = _sections(project, scratch, dict(sections or {}))
    sign = build_sign(
        spec,
        section_ids,
        first_node_id=project.next_node_id(),
        first_element_id=project.next_element_id(),
    )
    model = GeneratedModel(
        sections=new_sections, nodes=sign.nodes, elements=sign.elements, workspace="sign"
    )
    plan = SignPlan(sign=sign, model=model)
    scratch.nodes.extend(sign.nodes)
    scratch.elements.extend(sign.elements)
    groups = section_groups(
        sign.members,
        elements=sign.elements,
        sections=scratch.sections,
        names={**SIGN_GROUPS, **(group_names or {})},
        colours=SIGN_GROUP_COLOURS,
        taken={g.name for g in project.groups},
        first_id=scratch.next_group_id(),
    )
    scratch.groups.extend(groups)
    model.groups.extend(groups)
    if loads is None:
        return plan

    units = project.meta.units
    metres = length_scale(units, UnitSystem.SI_M_N)
    pascal = pressure_from_kpa(1e-3, units)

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
    if loads.panel_dead > 0.0:
        weight = pressure_from_kpa(loads.panel_dead, units)
        gravity = panel_loads(sign, lambda _u: weight, (), (0.0, 0.0, -1.0), metres=metres)
        _add_loads(model, dead.id, gravity)

    wind_ids: list[int] = []
    if loads.wind is not None:
        wind_cases = sign_wind_cases(spec, loads.wind, units)
        taken = {p.name for p in scratch.load_patterns} | {c.name for c in scratch.analyses}
        names: list[str] = []
        for wind_case in wind_cases:
            name, n = wind_case.name, 2
            while name in taken:
                name, n = f"{wind_case.name} ({n})", n + 1
            taken.add(name)
            names.append(name)
        series, patterns, cases = make_load_cases(scratch, names)
        for wind_case, one_series, pattern, case in zip(
            wind_cases, series, patterns, cases, strict=True
        ):
            add_case(one_series, pattern, case)
            wind_ids.append(case.id)
            direction = (0.0, wind_case.direction, 0.0)
            profile = wind_case.pressure
            on_panel = panel_loads(
                sign,
                lambda u, profile=profile: profile.at(u) * pascal,  # type: ignore[misc]
                profile.breaks,
                direction,
                metres=metres,
            )
            _add_loads(model, pattern.id, on_panel)
            if wind_case.post_pressure is not None and loads.wind.post_width > 0.0:
                on_posts = post_loads(
                    sign,
                    wind_case.post_pressure,
                    loads.wind.post_width,
                    direction,
                    metres=metres,
                    pascal=pascal,
                )
                if on_posts:
                    model.pattern_loads.append((pattern.id, "element_loads", on_posts))
        model.notes.append(
            f"{len(wind_cases)} wind case(s) by {SIGN_WIND_METHODS[loads.wind.method]}, "
            "on the rails of the panel"
            + (" and on the posts below it." if loads.wind.post_width > 0.0 else ".")
        )

    dead_cases = [
        c.id
        for c in scratch.analyses
        if c.type == "Static" and dead.id in getattr(c, "pattern_ids", ())
    ]
    roles: dict[str, list[int]] = {"D": dead_cases}
    if wind_ids:
        roles["W"] = wind_ids
    case_names = {c.id: c.name or str(c.id) for c in scratch.analyses}
    generated = generate_for_code(loads.code, roles, case_names=case_names, peak_cases=wind_ids)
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
    "DEFAULT_PANEL_DEAD_KPA",
    "DEFAULT_SIGN_SHAPES",
    "SIGN_GROUPS",
    "SignLoads",
    "SignPlan",
    "panel_loads",
    "plan_sign",
    "post_loads",
]
