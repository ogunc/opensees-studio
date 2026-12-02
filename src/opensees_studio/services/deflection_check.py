"""Member deflections against the serviceability limits of the design settings.

Each limit (``DesignSettings.deflection_limits``) names a load set and an
allowable deflection ``span / divisor + extra``. A member's deflection is its
departure from the chord between its two ends, along the elastic curve of the
deformation diagram (``services.element_diagrams.element_displacement_field``),
over the whole physical member (``core.design.members``), not one element of it.
A cantilever (one end free: no support and no other element there) is measured
from the tangent at its support instead, and its allowable is doubled, as
RNC-07 Arto. 7 says ("en el caso de voladizos, los límites se duplicarán").

The deflection is kept per sample along local y and z, so the auto select can
estimate it for another shape with the same loads: a bending deflection scales
with the inverse of the moment of inertia about the axis it bends about
(:meth:`MemberDeflection.ratio`). The next solve gives the exact value.

No Qt.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.design.members import design_members
from opensees_studio.core.design.settings import DesignLoadSet, DesignSettings
from opensees_studio.core.frame_members import member_layout
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.plane import dof_indices
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.services.element_diagrams import element_displacement_field
from opensees_studio.services.results import StaticResults
from opensees_studio.services.steel_design import (
    UnsupportedLoadSetError,
    expand,
    load_set_label,
)

#: Samples per element along the elastic curve.
SAMPLES = 9


@dataclass
class LimitDeflection:
    """One member under one limit: the worst alternative's local deflections."""

    label: str
    allowable: float
    dy: np.ndarray
    """Deflection along local y at every sample (bending about local z)."""
    dz: np.ndarray
    """Deflection along local z at every sample (bending about local y)."""

    def ratio(self, scale_y: float = 1.0, scale_z: float = 1.0) -> float:
        """Deflection over allowable, with each component scaled (Iz / Iz' and Iy / Iy')."""
        peak = float(np.max(np.hypot(self.dy * scale_y, self.dz * scale_z), initial=0.0))
        return peak / self.allowable if self.allowable > 0.0 else 0.0


@dataclass
class MemberDeflection:
    """Every limit of one physical member."""

    member_id: int
    element_ids: tuple[int, ...]
    span: float
    cantilever: bool = False
    limits: list[LimitDeflection] = field(default_factory=list)

    def ratio(self, scale_y: float = 1.0, scale_z: float = 1.0) -> float:
        """The worst limit's deflection over allowable."""
        return max((lim.ratio(scale_y, scale_z) for lim in self.limits), default=0.0)

    def governing(self) -> str:
        """Label of the limit with the largest ratio."""
        if not self.limits:
            return ""
        return max(self.limits, key=lambda lim: lim.ratio()).label


@dataclass
class DeflectionReport:
    """Deflections of every frame member, by member (its first element) id."""

    members: dict[int, MemberDeflection] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def by_element(self) -> dict[int, MemberDeflection]:
        """Element id → the member it belongs to."""
        return {eid: m for m in self.members.values() for eid in m.element_ids}


def _node_rotation(results: StaticResults, node_id: int, ndm: int, ndf: int) -> np.ndarray:
    row = np.asarray(results.node_disp[node_id], dtype=float)
    row = row[-1] if row.ndim > 1 else row
    out = np.zeros(6)
    for slot, value in zip(dof_indices(ndm, ndf), row, strict=False):
        out[slot] = float(value)
    return out


def _free_ends(project: Any) -> set[int]:
    """Joints with no support and exactly one element: where a cantilever ends."""
    count: dict[int, int] = {}
    for element in project.elements:
        for node_id in element.nodes:
            count[int(node_id)] = count.get(int(node_id), 0) + 1
    supported = {n.id for n in project.nodes if any(n.restraint)}
    for diaphragm in project.diaphragms:
        supported |= {int(diaphragm.retained_node), *map(int, diaphragm.constrained_nodes)}
    return {nid for nid, n in count.items() if n == 1 and nid not in supported}


def _member_field(
    project: Any, member: Any, results: StaticResults, elements: Mapping[int, Any]
) -> tuple[np.ndarray, np.ndarray] | None:
    """``(s, u)`` along the whole member: distance from its start and displacement (n × 3)."""
    distances: list[np.ndarray] = []
    vectors: list[np.ndarray] = []
    for k, element_id in enumerate(member.element_ids):
        found = element_displacement_field(project, results, element_id, samples=SAMPLES)
        if found is None:
            return None
        x, u = found
        if int(elements[element_id].nodes[0]) != int(member.node_ids[k]):
            x, u = x[-1] - x[::-1], u[::-1]
        distances.append(member.stations[k] + x)
        vectors.append(u)
    return np.concatenate(distances), np.concatenate(vectors)


def deflection_check(
    project: Any, results: Mapping[int, Any], settings: DesignSettings
) -> DeflectionReport:
    """The deflection of every frame member under each limit of ``settings``."""
    report = DeflectionReport()
    if not settings.deflection_limits:
        return report
    units = project.meta.units
    metre = length_scale(UnitSystem.SI_M_N, units)
    elements = {e.id: e for e in project.elements}
    nodes = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    members = [
        m
        for m in design_members(project)
        if all(isinstance(elements.get(eid), FRAME_ELEMENT_CLASSES) for eid in m.element_ids)
    ]
    free = _free_ends(project)
    fields: dict[tuple[int, int], tuple[np.ndarray, np.ndarray] | None] = {}

    for limit in settings.deflection_limits:
        load_set = DesignLoadSet(source=limit.source, ref_id=limit.ref_id)
        label = limit.label or load_set_label(project, load_set)
        try:
            alternatives = expand(project, limit.source, limit.ref_id)
        except UnsupportedLoadSetError as exc:
            report.notes.append(f"Deflection {label} not checked: {exc}.")
            continue
        cases = sorted({cid for alt in alternatives for cid in alt})
        if any(not isinstance(results.get(cid), StaticResults) for cid in cases):
            report.notes.append(f"Deflection {label} not checked: run its static cases first.")
            continue
        for member in members:
            first = elements[member.element_ids[0]]
            try:
                layout = member_layout(project, first)
            except ValueError:
                continue
            if layout is None or member.length <= 0.0:
                continue
            start, end = int(member.node_ids[0]), int(member.node_ids[-1])
            cantilever = (start in free) != (end in free)
            allowable = member.length / limit.divisor + limit.extra * metre
            if cantilever:
                allowable *= 2.0
            worst: tuple[float, np.ndarray, np.ndarray] | None = None
            for alt in alternatives:
                total: np.ndarray | None = None
                s: np.ndarray | None = None
                rotation = np.zeros(3)
                for cid, factor in alt.items():
                    key = (cid, member.id)
                    if key not in fields:
                        fields[key] = _member_field(project, member, results[cid], elements)
                    found = fields[key]
                    if found is None:
                        break
                    s, u = found
                    total = factor * u if total is None else total + factor * u
                    if cantilever:
                        fixed = end if start in free else start
                        dofs = _node_rotation(results[cid], fixed, project.ndm, project.ndf)
                        rotation = rotation + factor * dofs[3:]
                else:
                    if total is None or s is None:
                        continue
                    if cantilever:
                        fixed_at_start = end in free
                        base = total[0] if fixed_at_start else total[-1]
                        origin = nodes[start] if fixed_at_start else nodes[end]
                        points = nodes[start] + np.outer(s, layout.x)
                        relative = total - base - np.cross(rotation, points - origin)
                    else:
                        t = (s / member.length)[:, None]
                        relative = total - ((1.0 - t) * total[0] + t * total[-1])
                    dy, dz = relative @ layout.y, relative @ layout.z
                    peak = float(np.max(np.hypot(dy, dz), initial=0.0))
                    if worst is None or peak > worst[0]:
                        worst = (peak, dy, dz)
            if worst is None:
                continue
            entry = report.members.setdefault(
                member.id,
                MemberDeflection(member.id, tuple(member.element_ids), member.length, cantilever),
            )
            entry.limits.append(LimitDeflection(label, allowable, worst[1], worst[2]))
    return report
