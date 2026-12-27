"""Design → Bridge Members: AASHTO LRFD Section 6 over the combinations' results.

The members are those of the truss bridge and footbridge wizards' groups
(:func:`opensees_studio.core.bridges.check.group_class`); the demands are the
largest compression and tension of each over every combination the stored case
results can evaluate, read as the tower check reads them
(:func:`opensees_studio.services.tower_check.load_sets`). No Qt.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from opensees_studio.core import Project
from opensees_studio.core.bridges.check import (
    AxialDemand,
    BridgeCheckError,
    BridgeCheckReport,
    BridgeMemberCheck,
    TensionOptions,
    axial_shape,
    check_member,
    group_class,
)
from opensees_studio.core.design import aashto6
from opensees_studio.core.sections import ElasticSection
from opensees_studio.services.member_steel import default_fu, default_fy
from opensees_studio.services.tower_check import load_sets, member_demands


def bridge_classes(project: Project) -> dict[int, str]:
    """Element id -> ``primary`` or ``secondary``, from the groups' names."""
    out: dict[int, str] = {}
    for group in project.groups:
        kind = group_class(group.name)
        if kind is None:
            continue
        for element_id in group.element_ids:
            out.setdefault(element_id, kind)
    return out


def bridge_check(
    project: Project,
    case_results: Mapping[int, Any],
    *,
    k: float = aashto6.K_BOLTED_OR_WELDED,
    tension: TensionOptions | None = None,
) -> BridgeCheckReport:
    """Check the axial members of a truss bridge against AASHTO LRFD 6.8 and 6.9."""
    classes = bridge_classes(project)
    if not classes:
        return BridgeCheckReport(
            [], ["No chord, post, vertical, diagonal or bracing group: create the bridge first."]
        )
    sets, notes = load_sets(project, case_results)
    if not sets:
        notes.append("No results to check: run the analysis cases first.")
        return BridgeCheckReport([], notes)
    demands = member_demands(classes, sets)
    nodes = {n.id: n for n in project.nodes}
    sections = {s.id: s for s in project.sections if isinstance(s, ElasticSection)}
    materials = {m.id: m for m in project.materials}
    elements = {e.id: e for e in project.elements}
    units = project.meta.units
    design_fy = getattr(project.design, "fy", None)
    project_fy = design_fy if design_fy is not None else default_fy(units)
    checks: list[BridgeMemberCheck] = []
    skipped: list[str] = []
    for eid, kind in sorted(classes.items()):
        el = elements.get(eid)
        section = sections.get(getattr(el, "section_id", -1))
        if el is None or section is None:
            continue
        material = materials.get(getattr(section, "material_id", -1))
        fy = float(getattr(material, "Fy", None) or project_fy)
        fu = float(getattr(material, "Fu", None) or default_fu(units))
        a, b = (nodes[n].coords for n in el.nodes)
        d = demands[eid]
        try:
            checks.append(
                check_member(
                    eid,
                    kind,
                    section.name or f"#{section.id}",
                    axial_shape(section),
                    math.dist(a, b),
                    fy,
                    fu,
                    float(section.E),
                    AxialDemand(d.compression, d.compression_by, d.tension, d.tension_by),
                    k=k,
                    tension=tension,
                )
            )
        except (BridgeCheckError, aashto6.AashtoError) as exc:
            skipped.append(str(exc))
    notes.extend(dict.fromkeys(skipped))
    if _half_through(project):
        notes.append(PONY_NOTE)
    return BridgeCheckReport(checks, notes)


PONY_NOTE = (
    "Top chords without top lateral bracing (a half-through truss): their buckling out of "
    "the truss plane depends on the U-frames (Pedestrian Guide Spec 7.1.2) and is not "
    "checked with this K."
)


def _half_through(project: Project) -> bool:
    names = [g.name for g in project.groups]

    def has(*prefixes: str) -> bool:
        return any(n == p or n.startswith(p + " ") for n in names for p in prefixes)

    return has("Top chords", "Cuerdas superiores") and not has("Top bracing", "Arriostre superior")


__all__ = ["PONY_NOTE", "bridge_check", "bridge_classes"]
