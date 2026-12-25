"""Plan a lattice transmission tower: body, cross-arms, wire loads and wind on the steel.

:func:`plan_transmission_tower` changes nothing; it returns a
:class:`TransmissionPlan` whose ``model`` ``commands.generated.insert_generated``
inserts as one undo step. The body is a square lattice tower
(:func:`core.towers.plan.plan_tower` without loads); the line runs along X, so
the cross-arms reach out along ±Y.

**Cross-arms** (:class:`CrossArm`). An arm stands on a face of the body
between two levels: its two bottom chords run from the legs at ``level`` and
its two top chords from the legs at ``level + 1`` to one tip joint, ``length``
beyond the face, at the height of the bottom chords. It is cut into
``panels``: each inner station carries a strut across the bottom and across
the top and a vertical in each side face, and each panel but the last (a
pyramid of chords to the tip) a diagonal in each side face and one in the
bottom face. The chords are
continuous and pinned at the body; the struts, verticals and diagonals are
pinned at both ends. The tip is the attachment of the wire (the insulator is
not modelled): ``"<name> +Y"`` or ``"<name> -Y"``.

**Loads.** ASCE 10-15 designs with the design-factored loads of the job
specification ("load trees", chapter 2); it gives none itself. So the wire
loads are the user's: per :class:`LoadHypothesis`, a vertical (down),
transverse (+Y) and longitudinal (+X) force at each attachment, already
factored. The plan makes

* ``DEAD``: the self weight of the steel;
* one ``WIND <azimuth>°`` case per wind direction the hypotheses use, on the
  steel only (the wind on the wires is in their loads): azimuth 0° blows
  toward +Y (across the line), 90° toward +X (along it);
* one ``WIRES <hypothesis>`` case per hypothesis with its attachment forces;
* one combination per hypothesis, ``dead factor × DEAD + wind factor × WIND +
  1.0 × WIRES``, and their envelope.

**Wind on the steel** (:class:`StructureWind`), per panel of the body with
the solidity ``ε`` of one face, at the panel's mid-height, half to the legs
of each of its levels:

* ASCE 7-22 29.4 (trussed towers): ``F = qz Kd G Cf Af``,
  ``qz = 0.613 Kz Kzt Ke V²``, ``Kd = 0.85`` (Table 26.6-1), ``G = 0.85``
  (rigid, 26.11.1), ``Cf = 4.0ε² - 5.9ε + 4.0`` (Figure 29.4-3), times
  ``1 + 0.75ε ≤ 1.2`` along a diagonal (azimuths 45°, 135°…);
* ASCE MOP 74 (4th ed.) 2.1 (:mod:`core.towers.mop74`): ``F = Q Kz Kzt V² Gt
  δΨ Cf A``, ``Kz`` at the panel (Eq. 2-3), ``Gt`` at two thirds of the body's
  height (Eqs. 2-4, 2-7), ``Cf`` of Table 2-4 with Eq. 2-13 on the round
  members' share of the area, ``δΨ = 1 + 0.2 sin²(2Ψ)`` (Eq. 2-14a, a square
  body has the same ``Cf A`` on both faces);
* ``ASCE 7-22 / MOP 74``: the larger of the two on each panel and arm, with the
  same speed (MOP 74 is 8 to 20 % above ASCE 7-22 for the same V);
* RNC-07 Art. 54 Caso III (lattices): ``pz = 0.0479 Cp VD²`` kg/m² with
  ``Cp = 2.0`` on the windward face and, on the leeward one, the shielding
  factor ``1 - 1.7 (Φ - 0.01 x)`` with ``x = 1`` (frames as far apart as they
  are deep); the regulation has no rule for a wind along the diagonal, so it
  takes the force normal to a face.

An arm takes the same pressure at its height on half the projected area of
its members normal to the wind (one of its two side faces), with the ``Cf``
(or ``Cp``) of its side face's solidity, shared by the ends of each member.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import astuple, dataclass, field
from typing import TYPE_CHECKING, Any

from opensees_studio.core.generated import GeneratedModel
from opensees_studio.core.lattice_tower import LatticeTower, LatticeTowerSpec
from opensees_studio.core.number_format import format_number
from opensees_studio.core.towers.plan import (
    TowerError,
    add_planned_case,
    dead_pattern,
    face_areas,
    member_width,
    merged_nodal_loads,
    plan_tower,
    unique_names,
)
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.core.warehouse import force_from_kn, portable

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

#: Cross-arm member groups: key -> label.
ARM_GROUPS: dict[str, str] = {
    "arm_chords": "Crossarm chords",
    "arm_braces": "Crossarm braces",
}
ARM_COLOURS: dict[str, str] = {"arm_chords": "#2e75b6", "arm_braces": "#a5a5a5"}
#: AISC shapes the arm members take when no section is chosen.
DEFAULT_ARM_SHAPES: dict[str, str] = {"arm_chords": "L3X3X1_4", "arm_braces": "L2X2X3_16"}

#: ASCE 7-22 Table 26.6-1, trussed towers, and the gust factor of a rigid structure.
ASCE7_TOWER_KD = 0.85
ASCE7_RIGID_G = 0.85
#: RNC-07 Caso III: Cp of flat-sided members, and ``x`` of the leeward face of a square tower.
RNC07_LATTICE_CP = 2.0
RNC07_FRAME_SPACING = 1.0

#: The larger of ASCE 7-22 and MOP 74 on each panel and arm.
ENVELOPE = "ASCE 7-22 / MOP 74"
WIND_CODES = ("ASCE 7-22", "MOP 74", ENVELOPE, "RNC-07")


@dataclass(frozen=True)
class CrossArm:
    """A cross-arm between body levels ``level`` and ``level + 1``."""

    level: int
    length: float
    """From the face of the body to the tip, project length."""
    panels: int = 2
    sides: str = "both"
    """``"both"``, ``"+y"`` or ``"-y"``."""
    name: str = ""
    """Prefix of its attachments; ``C1``, ``C2``… from the bottom when empty."""


@dataclass(frozen=True)
class WireLoad:
    """The factored forces a wire hangs on one attachment, kN."""

    attachment: str
    vertical: float = 0.0
    """Downwards."""
    transverse: float = 0.0
    """Along +Y, across the line."""
    longitudinal: float = 0.0
    """Along +X, along the line."""


@dataclass(frozen=True)
class LoadHypothesis:
    name: str
    wires: tuple[WireLoad, ...] = ()
    wind_azimuth: float | None = 0.0
    """Degrees from +Y toward +X, a multiple of 45; ``None``: no wind on the steel."""
    wind_factor: float = 1.0
    dead_factor: float = 1.0


@dataclass(frozen=True)
class StructureWind:
    code: str = "ASCE 7-22"
    speed: float = 0.0
    """ASCE 7-22: basic wind speed V; MOP 74: the 3-second gust of the chosen MRI
    (100 years recommended); RNC-07: regional speed VR (Tabla 5). m/s."""
    exposure: str = "C"
    kzt: float = 1.0
    site_elevation: float = 0.0
    """m above sea level (Ke)."""
    roughness: str = "R2"
    topography: str = "T3"


@dataclass(frozen=True)
class TransmissionLoads:
    hypotheses: tuple[LoadHypothesis, ...] = ()
    wind: StructureWind | None = None


@dataclass(frozen=True)
class PanelWind:
    """The wind on one panel of the body (or one arm, ``panel = -1 - arm``) in one direction, SI."""

    panel: int
    z: float
    pressure: float
    """qz (ASCE 7-22), Q Kz Kzt V² (MOP 74) or pz without Cp (RNC-07), Pa."""
    solidity: float
    coefficient: float
    """Force per unit pressure and area: Kd G Cf, Gt δΨ Cf or Cp (both faces)."""
    area: float
    """m²: the solid area of one face, or half the projected area of an arm."""
    force: float
    """N."""
    code: str = ""
    """The code the force follows (with the envelope, the larger one)."""


@dataclass
class TransmissionPlan:
    tower: LatticeTower
    model: GeneratedModel
    attachments: dict[str, int] = field(default_factory=dict)
    """Attachment name -> its joint."""
    arm_members: dict[str, list[int]] = field(default_factory=dict)
    wind: dict[str, list[PanelWind]] = field(default_factory=dict)
    """Case name -> what each panel and arm got."""


def _arm_sections(
    project: Project, scratch: Project, chosen: Mapping[str, int | None]
) -> tuple[dict[str, int], list[Any]]:
    from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
    from opensees_studio.core.default_materials import find_default_material
    from opensees_studio.core.section_materials import linked
    from opensees_studio.core.units import stress_scale

    units = project.meta.units
    existing = {s.id for s in scratch.sections}
    by_name = {s.name: s.id for s in scratch.sections if s.name}
    ids: dict[str, int] = {}
    new: list[Any] = []
    e = 200e9 * stress_scale(UnitSystem.SI_M_N, units)
    material = find_default_material(project)
    for kind in ARM_GROUPS:
        section_id = chosen.get(kind)
        if section_id is not None:
            if section_id not in existing:
                raise TowerError(f"Section {section_id} ({kind}) is not in the project.")
            ids[kind] = int(section_id)
            continue
        name = DEFAULT_ARM_SHAPES[kind]
        if name not in by_name:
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
            by_name[name] = section.id
        ids[kind] = by_name[name]
    return ids, new


def _check(spec: LatticeTowerSpec, arms: Sequence[CrossArm], loads: TransmissionLoads) -> None:
    if spec.legs != 4:
        raise TowerError("A transmission tower here has a square body (4 legs).")
    levels = len(spec.panels)
    for arm in arms:
        if not 0 <= arm.level < levels:
            raise TowerError(
                f"A cross-arm sits between a level and the one above it: level {arm.level} "
                f"is not between 0 and {levels - 1}."
            )
        if arm.length <= 0.0 or arm.panels < 1:
            raise TowerError("A cross-arm needs a positive length and at least one panel.")
        if arm.sides not in ("both", "+y", "-y"):
            raise TowerError("A cross-arm stands on side 'both', '+y' or '-y'.")
    seen: set[str] = set()
    for hypothesis in loads.hypotheses:
        if not hypothesis.name or hypothesis.name in seen:
            raise TowerError("Every load hypothesis needs a name of its own.")
        seen.add(hypothesis.name)
        az = hypothesis.wind_azimuth
        if az is not None and not math.isclose(az % 45.0, 0.0, abs_tol=1e-9):
            raise TowerError("The wind on the steel blows at a multiple of 45°.")
    wind = loads.wind
    if wind is not None:
        if wind.code not in WIND_CODES:
            raise TowerError(f"Wind code {wind.code!r} is not one of {', '.join(WIND_CODES)}.")
        if wind.speed <= 0.0:
            raise TowerError("The wind speed must be positive.")


def plan_transmission_tower(
    project: Project,
    spec: LatticeTowerSpec,
    arms: Sequence[CrossArm],
    *,
    sections: Mapping[str, int | None] | None = None,
    loads: TransmissionLoads | None = None,
    group_names: Mapping[str, str] | None = None,
) -> TransmissionPlan:
    """Plan the body ``spec``, its ``arms`` and the ``loads`` for ``project``.

    ``sections`` maps a group key (``legs``, ``diagonals``, ``horizontals``,
    ``arm_chords``, ``arm_braces``) to a section of the project; the rest take
    the default shapes.

    Raises:
        TowerError: when the numbers do not describe a tower, an attachment of a
            hypothesis does not exist, or the project is not a 3D frame model.
    """
    from opensees_studio.core.combinations import CombinationTerm, LoadCombination
    from opensees_studio.core.defaults import make_load_cases
    from opensees_studio.core.geometry.elements import ElasticBeamColumn
    from opensees_studio.core.geometry.frame_options import EndRelease, FrameReleases
    from opensees_studio.core.geometry.node import Node
    from opensees_studio.core.loads import NodalLoad
    from opensees_studio.core.member_groups import section_groups

    loads = loads or TransmissionLoads()
    _check(spec, arms, loads)
    chosen = dict(sections or {})
    body = plan_tower(
        project,
        spec,
        sections={k: chosen.get(k) for k in ("legs", "diagonals", "horizontals")},
        group_names=group_names,
    )
    tower, model = body.tower, body.model
    scratch = project.model_copy(deep=True)
    scratch.sections.extend(model.sections)
    scratch.nodes.extend(model.nodes)
    scratch.elements.extend(model.elements)
    scratch.groups.extend(model.groups)
    arm_ids, arm_sections = _arm_sections(project, scratch, chosen)
    model.sections.extend(arm_sections)
    plan = TransmissionPlan(tower=tower, model=model)

    coords = {n.id: n.coords for n in model.nodes}
    next_node = max(coords) + 1
    next_element = max(e.id for e in model.elements) + 1
    members: dict[str, list[int]] = {k: [] for k in ARM_GROUPS}
    pinned = EndRelease(released=("M2", "M3"))
    arm_of: dict[int, int] = {}
    oy = spec.origin[1]

    def add_node(point: tuple[float, float, float]) -> int:
        nonlocal next_node
        node = Node(id=next_node, coords=tuple(portable(v) for v in point))  # type: ignore[arg-type]
        model.nodes.append(node)
        scratch.nodes.append(node)
        coords[node.id] = node.coords
        next_node += 1
        return node.id

    def add_element(kind: str, i: int, j: int, arm: int, *, pin_i: bool, pin_j: bool) -> None:
        nonlocal next_element
        extra: dict[str, Any] = {"auto_mesh": False}
        if pin_i or pin_j:
            extra["releases"] = FrameReleases(
                i=pinned if pin_i else EndRelease(), j=pinned if pin_j else EndRelease()
            )
        element = ElasticBeamColumn(
            id=next_element, nodes=(i, j), section_id=arm_ids[kind], **extra
        )
        model.elements.append(element)
        scratch.elements.append(element)
        members[kind].append(element.id)
        arm_of[element.id] = arm
        next_element += 1

    def lerp(a: tuple[float, ...], b: tuple[float, ...], t: float) -> tuple[float, float, float]:
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)

    arm_count = 0
    for k, arm in enumerate(arms):
        name = arm.name or f"C{k + 1}"
        sides = ("+y", "-y") if arm.sides == "both" else (arm.sides,)
        for side in sides:
            sign = 1.0 if side == "+y" else -1.0

            def face_legs(level: int, sign: float = sign) -> list[int]:
                ids = [n for n in tower.leg_nodes[level] if (coords[n][1] - oy) * sign > 0.0]
                return sorted(ids, key=lambda n: coords[n][0])

            bottom, top = face_legs(arm.level), face_legs(arm.level + 1)
            b0 = coords[bottom[0]]
            tip = add_node((spec.origin[0], b0[1] + sign * arm.length, b0[2]))
            label = f"{name} {'+Y' if sign > 0 else '-Y'}"
            if label in plan.attachments:
                raise TowerError(f"Two cross-arms are named {name}.")
            plan.attachments[label] = tip
            n = arm.panels
            lines_b = [[root] for root in bottom]
            lines_t = [[root] for root in top]
            for s in range(1, n):
                t = s / n
                for line in lines_b:
                    line.append(add_node(lerp(coords[line[0]], coords[tip], t)))
                for line in lines_t:
                    line.append(add_node(lerp(coords[line[0]], coords[tip], t)))
            for line in lines_b + lines_t:
                line.append(tip)
                for s in range(n):
                    add_element(
                        "arm_chords", line[s], line[s + 1], arm_count, pin_i=s == 0, pin_j=False
                    )
            for s in range(1, n):
                add_element(
                    "arm_braces", lines_b[0][s], lines_b[1][s], arm_count, pin_i=True, pin_j=True
                )
                add_element(
                    "arm_braces", lines_t[0][s], lines_t[1][s], arm_count, pin_i=True, pin_j=True
                )
                for b_line, t_line in zip(lines_b, lines_t, strict=True):
                    add_element(
                        "arm_braces", b_line[s], t_line[s], arm_count, pin_i=True, pin_j=True
                    )
            for s in range(n - 1):
                for b_line, t_line in zip(lines_b, lines_t, strict=True):
                    add_element(
                        "arm_braces", b_line[s], t_line[s + 1], arm_count, pin_i=True, pin_j=True
                    )
                add_element(
                    "arm_braces",
                    lines_b[0][s],
                    lines_b[1][s + 1],
                    arm_count,
                    pin_i=True,
                    pin_j=True,
                )
            arm_count += 1
    plan.arm_members = members
    groups = section_groups(
        members,
        elements=model.elements,
        sections=scratch.sections,
        names={**ARM_GROUPS, **{k: v for k, v in (group_names or {}).items() if k in ARM_GROUPS}},
        colours=ARM_COLOURS,
        taken={g.name for g in scratch.groups} | {g.name for g in project.groups},
        first_id=scratch.next_group_id(),
    )
    model.groups.extend(groups)
    scratch.groups.extend(groups)
    if arms:
        model.notes.append(
            f"{arm_count} cross-arm(s), {sum(len(v) for v in members.values())} members; "
            f"attachments {', '.join(plan.attachments)}."
        )
    if not loads.hypotheses:
        return plan

    units = project.meta.units
    metres = length_scale(units, UnitSystem.SI_M_N)
    for hypothesis in loads.hypotheses:
        for wire in hypothesis.wires:
            if wire.attachment not in plan.attachments:
                raise TowerError(
                    f"{hypothesis.name}: there is no attachment {wire.attachment!r} "
                    f"({', '.join(plan.attachments) or 'no cross-arms'})."
                )
    dead = dead_pattern(project, scratch, model)
    azimuths = sorted(
        {
            h.wind_azimuth % 360.0
            for h in loads.hypotheses
            if h.wind_azimuth is not None and loads.wind is not None
        }
    )
    wind_bases = [f"WIND {format_number(az)}°" for az in azimuths]
    wire_bases = [f"WIRES {h.name}" for h in loads.hypotheses]
    names = unique_names(scratch, wind_bases + wire_bases)
    series, patterns, cases = make_load_cases(scratch, names)
    wind_case: dict[float, int] = {}
    for az, name, one_series, pattern, case in zip(
        azimuths, names, series, patterns, cases, strict=False
    ):
        add_planned_case(scratch, model, one_series, pattern, case)
        wind_case[az] = case.id
        assert loads.wind is not None
        wind_items, records = _wind_loads(
            loads.wind, az, tower, spec, scratch, metres, units, arm_of, members
        )
        model.pattern_loads.append((pattern.id, "nodal_loads", merged_nodal_loads(wind_items)))
        plan.wind[name] = records
    offset = len(azimuths)
    wire_case: dict[str, int] = {}
    for hypothesis, one_series, pattern, case in zip(
        loads.hypotheses, series[offset:], patterns[offset:], cases[offset:], strict=True
    ):
        add_planned_case(scratch, model, one_series, pattern, case)
        wire_case[hypothesis.name] = case.id
        items: list[Any] = [
            NodalLoad(
                node_id=plan.attachments[w.attachment],
                forces=(
                    force_from_kn(w.longitudinal, units),
                    force_from_kn(w.transverse, units),
                    -force_from_kn(w.vertical, units),
                    0.0,
                    0.0,
                    0.0,
                ),
            )
            for w in hypothesis.wires
        ]
        if items:
            model.pattern_loads.append((pattern.id, "nodal_loads", merged_nodal_loads(items)))

    dead_cases = [
        c.id
        for c in scratch.analyses
        if c.type == "Static" and dead.id in getattr(c, "pattern_ids", ())
    ]
    used = {c.name for c in project.combinations}
    next_id = scratch.next_combination_id()
    combo_ids: list[int] = []
    for hypothesis in loads.hypotheses:
        if hypothesis.name in used:
            continue
        terms = [CombinationTerm(ref_id=i, factor=hypothesis.dead_factor) for i in dead_cases]
        blows = hypothesis.wind_azimuth
        if blows is not None and loads.wind is not None and hypothesis.wind_factor != 0.0:
            terms.append(
                CombinationTerm(ref_id=wind_case[blows % 360.0], factor=hypothesis.wind_factor)
            )
        terms.append(CombinationTerm(ref_id=wire_case[hypothesis.name], factor=1.0))
        combination = LoadCombination(
            id=next_id + len(model.combinations), name=hypothesis.name, terms=terms
        )
        model.combinations.append(combination)
        combo_ids.append(combination.id)
    if len(combo_ids) > 1 and "ASCE 10 envelope" not in used:
        model.combinations.append(
            LoadCombination(
                id=next_id + len(model.combinations),
                name="ASCE 10 envelope",
                combination_type="Envelope",
                terms=[CombinationTerm(source="combination", ref_id=i) for i in combo_ids],
            )
        )
    if loads.wind is not None and azimuths:
        wind = loads.wind
        model.notes.append(
            f"{wind.code} wind on the steel: {'VR' if wind.code == 'RNC-07' else 'V'} = "
            f"{format_number(wind.speed)} m/s, {len(azimuths)} direction(s)."
        )
    model.notes.append(
        f"{len(loads.hypotheses)} load hypothesis(es) as combinations of DEAD, the wind on the "
        "steel and the factored wire loads. Design → Tower Members (ASCE 10-15) checks the members."
    )
    return plan


def _wind_loads(
    wind: StructureWind,
    azimuth: float,
    tower: LatticeTower,
    spec: LatticeTowerSpec,
    scratch: Project,
    metres: float,
    units: UnitSystem,
    arm_of: Mapping[int, int],
    members: Mapping[str, list[int]],
) -> tuple[list[Any], list[PanelWind]]:
    """Joint loads and records of the wind on the body and the arms toward ``azimuth``."""
    from opensees_studio.core.loads import NodalLoad

    th = math.radians(azimuth)
    ux, uy = math.sin(th), math.cos(th)
    diagonal = not math.isclose(azimuth % 90.0, 0.0, abs_tol=1e-9)
    oz = spec.origin[2]
    levels = spec.levels()
    items: list[Any] = []
    records: list[PanelWind] = []

    from opensees_studio.core.towers import mop74

    height = (levels[-1] - levels[0]) * metres
    codes = ("ASCE 7-22", "MOP 74") if wind.code == ENVELOPE else (wind.code,)

    def pressure(code: str, z_m: float) -> float:
        if code == "ASCE 7-22":
            from opensees_studio.core.wind import (
                asce7_ground_elevation_factor,
                asce7_velocity_pressure,
            )

            return asce7_velocity_pressure(
                z_m,
                wind.speed,
                wind.exposure,
                kzt=wind.kzt,
                kd=1.0,
                ke=asce7_ground_elevation_factor(wind.site_elevation),
            )
        if code == "MOP 74":
            return mop74.pressure(wind.speed, z_m, 1.0, wind.exposure, kzt=wind.kzt)
        from opensees_studio.core.wind import rnc07_design_speed, rnc07_pressure

        return rnc07_pressure(
            1.0, rnc07_design_speed(wind.speed, z_m, wind.roughness, wind.topography)
        )

    def coefficient(code: str, e: float, round_share: float) -> float:
        """Force per unit pressure and solid area of one face (both faces of the lattice)."""
        if code == "ASCE 7-22":
            from opensees_studio.core.wind_open_asce import asce7_tower_cf

            return ASCE7_TOWER_KD * ASCE7_RIGID_G * asce7_tower_cf(e, faces=4, diagonal=diagonal)
        if code == "MOP 74":
            rounds = 1.0 - round_share * (1.0 - mop74.round_member_factor(e))
            return (
                mop74.gust_structure(height, wind.exposure)
                * mop74.yaw_magnification(azimuth)
                * mop74.lattice_cf(e)
                * rounds
            )
        from opensees_studio.core.wind_open import rnc07_shielding_factor

        return RNC07_LATTICE_CP * (1.0 + rnc07_shielding_factor(e, RNC07_FRAME_SPACING))

    def governing(z_m: float, e: float, round_share: float, area: float) -> PanelWind:
        best: PanelWind | None = None
        for code in codes:
            q = pressure(code, z_m)
            c = coefficient(code, e, round_share)
            record = PanelWind(0, z_m, q, e, c, area, q * c * area, code)
            if best is None or record.force > best.force:
                best = record
        assert best is not None
        return best

    def push(node_id: int, f: float) -> None:
        items.append(
            NodalLoad(
                node_id=node_id,
                forces=(portable(f * ux), portable(f * uy), 0.0, 0.0, 0.0, 0.0),
            )
        )

    faces = face_areas(tower, scratch, metres)
    for p, face in enumerate(faces):
        z0, z1 = levels[p] * metres, levels[p + 1] * metres
        zm = (z0 + z1) / 2.0
        gross = (z1 - z0) * (spec.width_at(levels[p]) + spec.width_at(levels[p + 1])) * metres / 2.0
        area = face.flat + face.round_area
        e = min(area / gross, 1.0)
        record = governing(zm, e, face.round_area / area if area > 0.0 else 0.0, area)
        record = PanelWind(p, *astuple(record)[1:])
        records.append(record)
        f = force_from_kn(record.force / 1000.0, units) / 2.0 / spec.legs
        for level in (p, p + 1):
            for node_id in tower.leg_nodes[level]:
                push(node_id, f)

    nodes = {n.id: n.coords for n in scratch.nodes}
    sections = {s.id: s for s in scratch.sections}
    elements: dict[int, Any] = {e.id: e for e in scratch.elements}
    by_arm: dict[int, list[int]] = {}
    for kind in members:
        for element_id in members[kind]:
            by_arm.setdefault(arm_of[element_id], []).append(element_id)
    for arm, ids in sorted(by_arm.items()):
        parts: list[tuple[int, int, float]] = []
        projected = 0.0
        round_projected = 0.0
        side = 0.0
        zs: list[float] = []
        ys: list[float] = []
        for element_id in ids:
            element = elements[element_id]
            i, j = element.nodes
            pi, pj = nodes[i], nodes[j]
            width, round_ = member_width(sections[element.section_id])
            d = [(pj[k] - pi[k]) * metres for k in range(3)]
            length = math.sqrt(sum(v * v for v in d))
            along = (d[0] * ux + d[1] * uy) / length
            area = width * metres * length * math.sqrt(max(1.0 - along**2, 0.0))
            parts.append((i, j, area / 2.0))
            projected += area / 2.0
            if round_:
                round_projected += area / 2.0
            ys += [pi[1], pj[1]]
            zs += [pi[2], pj[2]]
            side += width * metres * math.hypot(d[1], d[2])  # seen from X
        reach = (max(ys) - min(ys)) * metres
        depth = (max(zs) - min(zs)) * metres
        gross = reach * depth / 2.0
        # One side face carries half the members' area seen from X.
        e = min(side / 2.0 / gross, 1.0) if gross > 0.0 else 1.0
        z_mid = ((min(zs) + max(zs)) / 2.0 - oz) * metres
        share = round_projected / projected if projected > 0.0 else 0.0
        record = governing(z_mid, e, share, projected)
        record = PanelWind(-1 - arm, *astuple(record)[1:])
        records.append(record)
        qc = record.pressure * record.coefficient
        for i, j, area in parts:
            f = force_from_kn(qc * area / 1000.0, units) / 2.0
            push(i, f)
            push(j, f)
    return items, records


__all__ = [
    "ARM_GROUPS",
    "DEFAULT_ARM_SHAPES",
    "ENVELOPE",
    "WIND_CODES",
    "CrossArm",
    "LoadHypothesis",
    "PanelWind",
    "StructureWind",
    "TransmissionLoads",
    "TransmissionPlan",
    "WireLoad",
    "plan_transmission_tower",
]
