"""Design → Tank Members (AWWA D100-21): the check over the combinations' results.

The members are those of the groups the Elevated Tank wizard writes; the load
sets those of :func:`opensees_studio.services.tower_check.load_sets`. A load
set is wind or earthquake (the one-third increase) when a case it sums loads a
pattern whose name starts with ``WIND`` or ``EQ``. The check itself is
:mod:`opensees_studio.core.tanks.check`. No Qt.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import numpy as np

from opensees_studio.core import Project
from opensees_studio.core.sections import ElasticSection
from opensees_studio.core.tanks.check import (
    LATERAL_PREFIXES,
    LoadSet,
    PipeProperties,
    TankCheckError,
    TankCheckReport,
    TankMemberCheck,
    check_pipe,
    check_rod,
    group_role,
)
from opensees_studio.core.units import UnitSystem, force_scale, length_scale, stress_scale
from opensees_studio.services.member_steel import default_fy
from opensees_studio.services.tower_check import load_sets


def tank_roles(project: Project) -> dict[int, str]:
    """Element id -> ``column``, ``strut`` or ``rod``, from the groups' names."""
    roles: dict[int, str] = {}
    for group in project.groups:
        role = group_role(group.name)
        if role is None:
            continue
        for element_id in group.element_ids:
            roles.setdefault(element_id, role)
    return roles


def lateral_load_sets(project: Project) -> set[str]:
    """Names of the combinations and cases that carry wind or earthquake."""
    patterns = {p.id: p.name or "" for p in project.load_patterns}
    lateral_cases = {
        c.id
        for c in project.analyses
        if any(
            patterns.get(pid, "").startswith(LATERAL_PREFIXES)
            for pid in getattr(c, "pattern_ids", ())
        )
    }
    combos = {c.id: c for c in project.combinations}

    def lateral(combo_id: int, seen: frozenset[int] = frozenset()) -> bool:
        combo = combos.get(combo_id)
        if combo is None or combo_id in seen:
            return False
        for term in combo.terms:
            if term.source == "combination":
                if lateral(term.ref_id, seen | {combo_id}):
                    return True
            elif term.ref_id in lateral_cases and term.factor != 0.0:
                return True
        return False

    names = {c.name for c in project.combinations if lateral(c.id)}
    names |= {c.name for c in project.analyses if c.id in lateral_cases and c.name}
    return names


def _ends(forces: np.ndarray) -> list[tuple[float, float]]:
    """(axial tension positive, resultant moment) at each end of internal forces."""
    arr = np.asarray(forces, dtype=float)
    row = arr[-1] if arr.ndim > 1 else arr
    half = row.size // 2
    out: list[tuple[float, float]] = []
    for end in (row[:half], row[half:]):
        moment = math.hypot(float(end[4]), float(end[5])) if half >= 6 else 0.0
        out.append((-float(end[0]), moment))
    return out


def _pinned_both_ends(element: Any) -> bool:
    releases = getattr(element, "releases", None)
    if releases is None:
        return False
    return all({"M2", "M3"} <= set(end.released) for end in (releases.i, releases.j))


def tank_check(project: Project, case_results: Mapping[int, Any]) -> TankCheckReport:
    """Check the columns, struts and rods of the tank's groups against AWWA D100-21."""
    from opensees_studio.core.self_weight import weight_per_length

    roles = tank_roles(project)
    if not roles:
        return TankCheckReport(
            [], ["No Columns, Struts or Rods group: create the tank with its wizard."]
        )
    sets, notes = load_sets(project, case_results)
    if not sets:
        notes.append("No results to check: run the analysis cases first.")
        return TankCheckReport([], notes)
    units = project.meta.units
    to_m = length_scale(units, UnitSystem.SI_M_N)
    to_n = force_scale(units, UnitSystem.SI_M_N)
    to_pa = stress_scale(units, UnitSystem.SI_M_N)
    lateral = lateral_load_sets(project)
    nodes = {n.id: n for n in project.nodes}
    sections = {s.id: s for s in project.sections if isinstance(s, ElasticSection)}
    materials = {m.id: m for m in project.materials}
    elements = {e.id: e for e in project.elements}
    design_fy = getattr(project.design, "fy", None)
    project_fy = design_fy if design_fy is not None else default_fy(units)
    checks: list[TankMemberCheck] = []
    skipped: list[str] = []
    for eid, role in sorted(roles.items()):
        el = elements.get(eid)
        section = sections.get(getattr(el, "section_id", -1))
        if el is None or section is None:
            continue
        name = section.name or f"#{section.id}"
        material = materials.get(getattr(section, "material_id", -1))
        fy = float(getattr(material, "Fy", None) or project_fy) * to_pa
        a, b = (nodes[n].coords for n in el.nodes)
        length = math.dist(a, b) * to_m
        mid_moment = 0.0
        if role == "strut" and _pinned_both_ends(el):
            w = weight_per_length(project, el) * to_n / to_m
            mid_moment = w * length**2 / 8.0
        member_sets: list[LoadSet] = []
        for set_name, forces in sets:
            if eid not in forces:
                continue
            ends = _ends(forces[eid])
            points = [(n * to_n, m * to_n * to_m) for n, m in ends]
            if mid_moment:
                points.append((sum(n for n, _m in points) / 2.0, mid_moment))
            for axial, moment in points:
                member_sets.append(LoadSet(set_name, axial, moment, set_name in lateral))
        try:
            if role == "rod":
                check = check_rod(eid, name, float(section.A) * to_m**2, fy, length, member_sets)
            else:
                shape = getattr(section, "shape", None)
                if getattr(shape, "kind", None) != "pipe":
                    raise TankCheckError(
                        f"Section {name} is not a pipe: AWWA D100 columns and struts are "
                        "checked as tubes here."
                    )
                pipe = PipeProperties(
                    od=float(shape.od) * to_m,  # type: ignore[union-attr]
                    t=float(shape.t) * to_m,  # type: ignore[union-attr]
                    area=float(section.A) * to_m**2,
                    inertia=min(float(section.Iz), float(section.Iy or section.Iz)) * to_m**4,
                )
                check = check_pipe(eid, role, name, pipe, fy, length, member_sets)
        except ValueError as exc:
            skipped.append(str(exc))
            continue
        if check is not None:
            checks.append(check)
    notes.extend(dict.fromkeys(skipped))
    return TankCheckReport(checks, notes)


__all__ = ["lateral_load_sets", "tank_check", "tank_roles"]
