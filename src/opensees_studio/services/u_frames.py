"""Design → U-Frames (Pedestrian Bridges): the lateral forces of a half-through truss.

AASHTO Guide Specifications for the Design of Pedestrian Bridges, Art. 7.1:

* 7.1.2: the top chord is a column on elastic lateral supports, the U-frames
  (verticals and floor beam). Their stiffness ``C`` is the Galambos formula
  the Guide's example uses (:func:`core.bridges.pedestrian.u_frame_stiffness`),
  and ``K`` of each top chord member comes from Table 7.1.2-1 with ``C L / Pc``,
  ``Pc`` 1.33 times the member's largest factored compression
  (:func:`core.bridges.pedestrian.top_chord_k`);
* 7.1.1: the top of each vertical takes a lateral force ``Hf`` of ``0.01 / K``
  (at least 0.003) times the average factored compression of the two top chord
  members beside it, concurrent with the loads that give that compression; the
  vertical carries it as a cantilever, ``M = Hf h``;
* 7.1.1: an end post is a cantilever with 1.0 % of its axial load at its upper
  end.

The members are those of the pedestrian bridge wizard's groups (top chords,
verticals, end posts, floor beams, by the names' prefixes in English or
Spanish). The bridge runs along X: the U-frame bends in the plane across it, so
the inertia of a vertical or floor beam is the one about its local axis closest
to X. ``h`` is the vertical's length joint to joint unless given (the Guide's
example takes an effective 54 in. of a 60 in. deep truss) and ``b`` the
distance between the trusses. Where the two chords beside a vertical have
different ``K``, the smaller one is used (the larger force). The demands are
read over every combination as the Bridge Members check reads them.

Forces in the project's units. No Qt.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core import Project
from opensees_studio.core.bridges import pedestrian as ped
from opensees_studio.core.bridges.aashto_lrfd import AashtoError
from opensees_studio.core.load_axes import element_axes
from opensees_studio.core.sections import ElasticSection
from opensees_studio.services.tower_check import load_sets

#: Group name prefixes of the pedestrian bridge wizard (English and Spanish).
ROLES: dict[str, tuple[str, ...]] = {
    "top_chords": ("Top chords", "Cuerdas superiores"),
    "verticals": ("Verticals", "Montantes"),
    "end_posts": ("End posts", "Postes extremos"),
    "floor_beams": ("Floor beams", "Vigas de piso"),
}


class UFrameError(ValueError):
    """The model is no half-through truss the U-frame rules apply to."""


@dataclass(frozen=True)
class VerticalForce:
    """Art. 7.1.1 at one vertical."""

    element_id: int
    stiffness: float
    """``C`` of its U-frame, force per length."""
    k: float
    """The smaller ``K`` of the two top chord members beside it."""
    average_compression: float
    """Largest average factored compression of those two members."""
    combination: str
    force: float
    """``Hf``."""
    height: float
    moment: float
    """``Hf h`` at the floor beam."""


@dataclass(frozen=True)
class EndPostForce:
    element_id: int
    compression: float
    combination: str
    force: float
    """1 % of the axial load, at the top."""
    moment: float


@dataclass
class UFrameReport:
    verticals: list[VerticalForce] = field(default_factory=list)
    end_posts: list[EndPostForce] = field(default_factory=list)
    chord_k: dict[int, float] = field(default_factory=dict)
    """``K`` of every top chord member (Table 7.1.2-1)."""
    panels: int = 0
    width: float = 0.0
    notes: list[str] = field(default_factory=list)


def role_members(project: Project) -> dict[str, list[int]]:
    """Element ids of each role, from the groups' names."""
    out: dict[str, list[int]] = {role: [] for role in ROLES}
    for group in project.groups:
        for role, prefixes in ROLES.items():
            if any(group.name == p or group.name.startswith(p + " ") for p in prefixes):
                out[role].extend(group.element_ids)
    return {role: sorted(set(ids)) for role, ids in out.items()}


def transverse_inertia(project: Project, element_id: int, section: ElasticSection) -> float:
    """The inertia about the member's local axis closest to the bridge's axis (X)."""
    axes = element_axes(project, element_id)
    if axes is None or section.Iy is None:
        return float(section.Iz)
    _x, y, z = axes
    # Iz is about local z, Iy about local y.
    return float(section.Iz) if abs(z[0]) >= abs(y[0]) else float(section.Iy)


def _compression(forces: np.ndarray) -> float:
    """Largest compression at either end (internal forces, N compression positive)."""
    arr = np.asarray(forces, dtype=float)
    row = arr[-1] if arr.ndim > 1 else arr
    half = row.size // 2
    return max(float(row[0]), float(row[half]), 0.0)


def u_frame_report(
    project: Project,
    case_results: Mapping[int, Any],
    *,
    height: float | None = None,
    panels: int | None = None,
) -> UFrameReport:
    """The lateral forces of Art. 7.1.1 on every vertical and end post.

    Raises:
        UFrameError: no top chords or verticals, or a member without an elastic section.
    """
    roles = role_members(project)
    if not roles["top_chords"] or not roles["verticals"]:
        raise UFrameError(
            "No top chord or vertical group: create the bridge with Define → Create "
            "Pedestrian Bridge."
        )
    elements = {e.id: e for e in project.elements}
    nodes = {n.id: n.coords for n in project.nodes}
    sections = {s.id: s for s in project.sections if isinstance(s, ElasticSection)}

    def section_of(eid: int) -> ElasticSection:
        section = sections.get(getattr(elements.get(eid), "section_id", -1))
        if section is None:
            raise UFrameError(f"Member {eid} has no elastic section.")
        return section

    def length(eid: int) -> float:
        a, b = (nodes[n] for n in elements[eid].nodes)
        return math.dist(a, b)

    report = UFrameReport()
    chords = [eid for eid in roles["top_chords"] if eid in elements]
    ys = [nodes[n][1] for eid in chords for n in elements[eid].nodes]
    report.width = max(ys) - min(ys)
    if report.width <= 0.0:
        raise UFrameError("The top chords of both trusses are needed: the bridge runs along X.")
    report.panels = panels if panels is not None else max(1, round(len(chords) / 2))
    sets, notes = load_sets(project, case_results)
    report.notes.extend(notes)
    if not sets:
        report.notes.append("No results: run the analysis cases first.")
        return report

    def by_set(eid: int) -> list[float]:
        """The member's compression in every load set (0 where it has no force)."""
        return [_compression(forces[eid]) if eid in forces else 0.0 for _, forces in sets]

    chord_sets = {eid: by_set(eid) for eid in chords}
    at_node: dict[int, list[int]] = {}
    for eid in chords:
        for n in elements[eid].nodes:
            at_node.setdefault(n, []).append(eid)
    floor_at: dict[int, int] = {}
    for eid in roles["floor_beams"]:
        if eid in elements:
            for n in elements[eid].nodes:
                floor_at.setdefault(n, eid)

    verticals = [eid for eid in roles["verticals"] if eid in elements]
    for eid in verticals:
        bottom, top = sorted(elements[eid].nodes, key=lambda n: nodes[n][2])
        beside = at_node.get(top, [])
        floor = floor_at.get(bottom)
        if not beside or floor is None:
            report.notes.append(
                f"Vertical {eid}: no top chord at its top or floor beam at its foot; skipped."
            )
            continue
        vertical = section_of(eid)
        beam = section_of(floor)
        h = height if height is not None else length(eid)
        c = ped.u_frame_stiffness(
            float(vertical.E),
            h,
            report.width,
            transverse_inertia(project, eid, vertical),
            transverse_inertia(project, floor, beam),
        )
        ks = []
        for chord in beside:
            demand = max(chord_sets[chord], default=0.0)
            try:
                k = ped.top_chord_k(c, length(chord), demand, report.panels)
            except AashtoError as exc:
                raise UFrameError(str(exc)) from exc
            report.chord_k[chord] = max(report.chord_k.get(chord, 0.0), k)
            ks.append(k)
        k = min(ks)
        best, best_by = 0.0, ""
        for index, (name, _forces) in enumerate(sets):
            average = sum(chord_sets[chord][index] for chord in beside) / len(beside)
            if average > best:
                best, best_by = average, name
        hf = ped.lateral_frame_force(k, best)
        report.verticals.append(VerticalForce(eid, c, k, best, best_by, hf, h, hf * h))

    for eid in roles["end_posts"]:
        if eid not in elements:
            continue
        found = by_set(eid)
        index = int(np.argmax(found))
        comp = found[index]
        force = ped.end_post_force(comp)
        report.end_posts.append(EndPostForce(eid, comp, sets[index][0], force, force * length(eid)))
    return report


__all__ = [
    "EndPostForce",
    "UFrameError",
    "UFrameReport",
    "VerticalForce",
    "role_members",
    "transverse_inertia",
    "u_frame_report",
]
