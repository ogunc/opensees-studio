"""Design → Tower Member Check: TIA-222-H chapter 4 over the combinations' results.

The members are those of the groups the tower and monopole wizards write
(``Legs …``, ``Diagonals …``, ``Horizontals …``, ``Pole``); the demands are the largest compression and
tension of each over every combination that the stored case results can
evaluate (each static case on its own when the project has no combinations).
The check itself is :mod:`opensees_studio.core.towers.check`. No Qt.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

import numpy as np

from opensees_studio.core import Project
from opensees_studio.core.sections import ElasticSection
from opensees_studio.core.towers.check import (
    GuyCheck,
    MemberCheck,
    MemberDemand,
    PoleCheck,
    PoleForces,
    TowerCheckError,
    TowerCheckReport,
    check_member,
    check_pole,
    group_role,
    member_shape,
    pole_shape,
)
from opensees_studio.core.units import UnitSystem, stress_scale
from opensees_studio.services.combination import MissingCaseResultsError, combine_results
from opensees_studio.services.member_steel import default_fy
from opensees_studio.services.results import StaticResults


def tower_roles(project: Project) -> dict[int, str]:
    """Element id -> ``pole``, ``leg``, ``diagonal`` or ``horizontal``, from the groups' names."""
    roles: dict[int, str] = {}
    for group in project.groups:
        role = group_role(group.name)
        if role is None:
            continue
        for element_id in group.element_ids:
            roles.setdefault(element_id, role)
    return roles


def crossing_joints(project: Project, roles: Mapping[int, str]) -> set[int]:
    """Joints where only diagonals meet, four of them: the crossing of an X."""
    count: Counter[int] = Counter()
    other: set[int] = set()
    for el in project.elements:
        for nid in el.nodes:
            if roles.get(el.id) == "diagonal":
                count[nid] += 1
            else:
                other.add(nid)
    return {nid for nid, n in count.items() if n == 4 and nid not in other}


def _axial_tension(forces: np.ndarray) -> tuple[float, float]:
    """Axial force, tension positive, at each end of a two-node frame.

    ``forces`` are internal ones (``localForce`` with end j reversed, as a
    diagram draws them), whose ``N`` is compression positive at both ends.
    """
    arr = np.asarray(forces, dtype=float)
    row = arr[-1] if arr.ndim > 1 else arr
    half = row.size // 2
    return -float(row[0]), -float(row[half])


def _internal(results: StaticResults) -> dict[int, np.ndarray]:
    """``localForce`` of a case or a combination's bound with end j reversed."""
    out: dict[int, np.ndarray] = {}
    for eid, forces in results.element_forces.items():
        arr = np.array(forces, dtype=float)
        half = arr.shape[-1] // 2
        arr[..., half:] *= -1.0
        out[eid] = arr
    return out


def load_sets(
    project: Project, case_results: Mapping[int, Any]
) -> tuple[list[tuple[str, dict[int, np.ndarray]]], list[str]]:
    """``(name, internal element forces)`` per bound of each combination; notes."""
    sets: list[tuple[str, dict[int, np.ndarray]]] = []
    notes: list[str] = []
    # An envelope only repeats its members, bounding each force on its own: it is
    # read only when it is all there is.
    plain = [c for c in project.combinations if c.combination_type != "Envelope"]
    for combo in plain or project.combinations:
        try:
            combined = combine_results(project, combo.id, case_results)
        except MissingCaseResultsError:
            notes.append(f"Combination '{combo.name}' skipped: run its cases first.")
            continue
        except ValueError as exc:
            notes.append(f"Combination '{combo.name}' skipped: {exc}")
            continue
        sets.append((combo.name, _internal(combined.max)))
        if not combined.single_valued:
            sets.append((combo.name, _internal(combined.min)))
    if not project.combinations:
        names = {c.id: c.name for c in project.analyses}
        for case_id, results in case_results.items():
            if isinstance(results, StaticResults):
                sets.append((names.get(case_id, str(case_id)), _internal(results)))
    return sets, notes


def member_demands(
    element_ids: Iterable[int], sets: list[tuple[str, dict[int, np.ndarray]]]
) -> dict[int, MemberDemand]:
    demands: dict[int, MemberDemand] = {}
    for eid in element_ids:
        comp, comp_by, tens, tens_by = 0.0, "", 0.0, ""
        for name, forces in sets:
            if eid not in forces:
                continue
            for value in _axial_tension(forces[eid]):
                if -value > comp:
                    comp, comp_by = -value, name
                if value > tens:
                    tens, tens_by = value, name
        demands[eid] = MemberDemand(comp, comp_by, tens, tens_by)
    return demands


def pole_forces(eid: int, sets: list[tuple[str, dict[int, np.ndarray]]]) -> list[PoleForces]:
    """Forces at both ends of pole member ``eid`` in every load set."""
    out: list[PoleForces] = []
    for name, forces in sets:
        if eid not in forces:
            continue
        arr = np.asarray(forces[eid], dtype=float)
        row = arr[-1] if arr.ndim > 1 else arr
        half = row.size // 2
        if half < 6:
            continue
        for end in (row[:half], row[half:]):
            n, vy, vz, t, my, mz = (float(v) for v in end[:6])
            out.append(PoleForces(n, math.hypot(my, mz), math.hypot(vy, vz), abs(t), name))
    return out


def _pole_checks(
    project: Project,
    pole_ids: list[int],
    sets: list[tuple[str, dict[int, np.ndarray]]],
    fy_of: Any,
    skipped: list[str],
) -> list[PoleCheck]:
    elements = {e.id: e for e in project.elements}
    sections = {s.id: s for s in project.sections if isinstance(s, ElasticSection)}
    nodes = {n.id: n for n in project.nodes}
    heights = [nodes[n].coords[2] for eid in pole_ids for n in elements[eid].nodes]
    height = max(heights) - min(heights) if heights else 0.0
    checks: list[PoleCheck] = []
    for eid in sorted(pole_ids):
        section = sections.get(getattr(elements[eid], "section_id", -1))
        if section is None:
            continue
        try:
            shape = pole_shape(section)
        except TowerCheckError as exc:
            skipped.append(str(exc))
            continue
        check = check_pole(
            eid,
            section.name or f"#{section.id}",
            shape,
            fy_of(section),
            float(section.E),
            height,
            pole_forces(eid, sets),
        )
        if check is not None:
            checks.append(check)
    return checks


def guy_strands(project: Project) -> dict[int, str]:
    """Guy element id -> strand name, from the ``Guys <strand>`` groups."""
    from opensees_studio.core.towers.guyed import GUY_GROUP_PREFIXES, STRANDS

    out: dict[int, str] = {}
    for group in project.groups:
        prefix, _, strand = group.name.partition(" ")
        if prefix in GUY_GROUP_PREFIXES and strand in STRANDS:
            for eid in group.element_ids:
                out.setdefault(eid, strand)
    return out


def _guy_checks(
    project: Project,
    strands: Mapping[int, str],
    sets: list[tuple[str, dict[int, np.ndarray]]],
) -> list[GuyCheck]:
    from opensees_studio.core.towers.guyed import PHI_GUY, STRANDS
    from opensees_studio.core.warehouse import force_from_kn

    newton = force_from_kn(1e-3, project.meta.units)
    elements = {e.id: e for e in project.elements}
    checks: list[GuyCheck] = []
    for eid, strand in sorted(strands.items()):
        el = elements.get(eid)
        if el is None:
            continue
        tension, by = 0.0, ""
        for name, forces in sets:
            if eid not in forces:
                continue
            arr = np.asarray(forces[eid], dtype=float)
            row = arr[-1] if arr.ndim > 1 else arr
            if row.size < 4:
                continue
            # A corotational truss stores ``[-N, 0, 0, N, 0, 0]`` (services.truss_forces).
            value = -float(row[0])
            if value > tension:
                tension, by = value, name
        strength = PHI_GUY * STRANDS[strand].breaking * newton
        checks.append(GuyCheck(eid, strand, tension, by, strength))
    return checks


def tower_check(
    project: Project,
    case_results: Mapping[int, Any],
    *,
    multi_bolt: bool = False,
    standard: str = "TIA-222-H",
) -> TowerCheckReport:
    """Check every member of the tower's groups against TIA-222-H chapter 4.

    ``standard="ASCE 10-15"`` checks the legs and braces against ASCE 10-15
    chapter 3 instead (a monopole's shaft and the guys stay TIA-222-H).
    """
    roles = tower_roles(project)
    strands = guy_strands(project)
    notes: list[str] = []
    if not roles and not strands:
        return TowerCheckReport(
            [], ["No Pole, Legs, Diagonals or Horizontals group: create the tower with its wizard."]
        )
    sets, combo_notes = load_sets(project, case_results)
    notes.extend(combo_notes)
    if not sets:
        notes.append("No results to check: run the analysis cases first.")
        return TowerCheckReport([], notes)
    poles = [eid for eid, role in roles.items() if role == "pole"]
    roles = {eid: role for eid, role in roles.items() if role != "pole"}
    crossings = crossing_joints(project, roles)
    demands = member_demands(roles, sets)
    nodes = {n.id: n for n in project.nodes}
    sections = {s.id: s for s in project.sections if isinstance(s, ElasticSection)}
    materials = {m.id: m for m in project.materials}
    elements = {e.id: e for e in project.elements}
    design_fy = getattr(project.design, "fy", None)
    project_fy = design_fy if design_fy is not None else default_fy(project.meta.units)
    checks: list[MemberCheck] = []
    skipped: list[str] = []
    ksi = stress_scale(UnitSystem.US_IN_KIP, project.meta.units)

    def fy_of(section: Any) -> float:
        material = materials.get(getattr(section, "material_id", -1))
        return float(getattr(material, "Fy", None) or project_fy)

    for eid, role in sorted(roles.items()):
        el = elements.get(eid)
        section = sections.get(getattr(el, "section_id", -1))
        if el is None or section is None:
            continue
        try:
            shape = member_shape(section)
        except TowerCheckError as exc:
            skipped.append(str(exc))
            continue
        fy = fy_of(section)
        a, b = (nodes[n].coords for n in el.nodes)
        length = math.dist(a, b)
        try:
            checks.append(
                check_member(
                    eid,
                    role,
                    section.name or f"#{section.id}",
                    shape,
                    length,
                    fy,
                    float(section.E),
                    demands[eid],
                    in_x=role == "diagonal" and any(n in crossings for n in el.nodes),
                    multi_bolt=multi_bolt,
                    standard=standard,
                    ksi=ksi,
                )
            )
        except TowerCheckError as exc:
            skipped.append(str(exc))
    pole_checks = _pole_checks(project, poles, sets, fy_of, skipped)
    notes.extend(dict.fromkeys(skipped))
    return TowerCheckReport(checks, notes, pole_checks, _guy_checks(project, strands, sets))
