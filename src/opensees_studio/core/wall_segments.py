"""Piers and spandrels: the parts of a shell wall and the forces through them.

A shell carries a pier label, a spandrel label or both
(``ShellMITC4Element.pier`` / ``.spandrel``), as in ETABS. The labels say which
shells act together as one structural member:

* a **pier** is every shell with that label *within one storey* (the storeys of
  the project; without any, the whole height). Its forces are read at its lowest
  and at its highest joints, the *bottom* and the *top* of the segment;
* a **spandrel** is every *connected* set of shells with that label: the beam
  over an opening may cross the floor level and repeat at each storey under one
  label. Its forces are read at its two vertical ends, *left* and *right*.

The force through a cut is the sum of the forces the cut's joints apply to the
labelled shells (OpenSees' ``eleForce``, which a result keeps for every shell),
with the moments about the centroid of the wall on the cut. It is in
equilibrium with the loads whatever the mesh, which integrating the stresses
of the elements is not.

Joints on the side of a pier also hold the beam that frames into it, and the
nodal forces of the pier's shells there include what the beam pushes with over
half a cell: its top fibre in the last row of joints. The shells of the beam (any
wall shell without a pier label) at the joints of a pier's cut, on the same side
of it, are therefore summed with the pier's, and the push cancels.

Besides its two ends, a segment is cut at every line of joints that crosses it
(:attr:`WallSegment.cuts`), so that a design finds the largest moment at the
face of an opening and not only at the floors.

**Axes.** Pier: 1 up, 2 horizontal along the wall (along its longest leg when
it is not flat), 3 = 1 x 2. Spandrel: 1 horizontal along the wall, 2 up,
3 = 1 x 2. The horizontal axis points to +X (to +Y for a wall along Y).

**Sign.** The six components ``P, V2, V3, T, M2, M3`` are internal forces with
the convention of the frame diagrams (``services.element_forces``): what the
joints of a cut apply to the part of the segment beyond it (above a pier's cut,
to the right of a spandrel's), so a component is continuous along the segment. ``P`` is positive
in compression; ``M3`` and ``V2`` act in the plane of the wall.

No Qt, no OpenSees.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

import numpy as np

from opensees_studio.core.geometry.elements import SHELL_ELEMENT_CLASSES
from opensees_studio.core.storeys import elevation_tolerance, storey_levels

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

WALL_COMPONENTS = ("P", "V2", "V3", "T", "M2", "M3")
"""The components of a cut, in the order of :func:`segment_forces`' vectors."""

Kind = Literal["pier", "spandrel"]

_DOFS = 6
"""Shells need ``ndm=3, ndf=6``: six forces per node."""

_VERTICAL = 0.05
"""A shell whose normal has a larger vertical part than this is not a wall."""


@dataclass(frozen=True)
class WallCut:
    """One end of a segment: the shells and joints of the cut, and the wall there."""

    members: tuple[tuple[int, tuple[int, ...]], ...]
    """Element id and the positions (in ``element.nodes``) of its joints on the cut."""
    at: float
    """Distance from the start of the segment along its axis 1."""
    centre: tuple[float, float, float]
    """Centroid of the wall's section on the cut: the point the moments are about."""
    length: float
    """Extent of the cut along the segment's in-plane axis (``lw``; ``h`` of a spandrel)."""
    thickness: float
    """Mean thickness: the area of the cut over the length of its trace."""
    traces: tuple[tuple[float, float, float, float, float], ...] = ()
    """The plan of the cut, one row per shell: both ends along axes 2 and 3 from
    ``centre``, and the thickness (:mod:`core.design.wall_shape`)."""


@dataclass(frozen=True)
class WallSegment:
    """One pier in one storey, or one spandrel."""

    key: int
    """1-based position in :func:`wall_segments`: the id results are stored under."""
    kind: Kind
    label: str
    storey: str
    """Name of the storey ("" in a model without storeys)."""
    element_ids: tuple[int, ...]
    axes: tuple[tuple[float, float, float], ...]
    """The unit vectors 1, 2, 3."""
    cuts: tuple[WallCut, ...]
    """From the bottom of a pier (left end of a spandrel) to its top (right end)."""
    flat: bool = True
    """Whether every shell lies along the in-plane axis (no flanges)."""

    @property
    def start(self) -> WallCut:
        """Bottom of a pier, left end of a spandrel."""
        return self.cuts[0]

    @property
    def end(self) -> WallCut:
        """Top of a pier, right end of a spandrel."""
        return self.cuts[-1]

    @property
    def span(self) -> float:
        """Height of a pier between its cuts, clear length of a spandrel."""
        return self.end.at


@dataclass(frozen=True)
class _Panel:
    """A labelled wall shell with its corners."""

    element: Any
    corners: np.ndarray
    direction: np.ndarray
    """Horizontal unit vector of its plane, pointing to +X (or +Y)."""
    area: float
    thickness: float


def has_wall_labels(project: Project) -> bool:
    """Whether some shell carries a pier or a spandrel label."""
    return any(
        isinstance(e, SHELL_ELEMENT_CLASSES) and (e.pier or e.spandrel) for e in project.elements
    )


def wall_labels(project: Project, kind: Kind) -> list[str]:
    """The labels of ``kind`` in use, sorted."""
    return sorted(
        {
            label
            for e in project.elements
            if isinstance(e, SHELL_ELEMENT_CLASSES) and (label := getattr(e, kind))
        }
    )


def _polygon_vector(corners: np.ndarray) -> np.ndarray:
    """Area times the normal of a (nearly) flat polygon."""
    total = np.zeros(3)
    for k in range(1, len(corners) - 1):
        total += 0.5 * np.cross(corners[k] - corners[0], corners[k + 1] - corners[0])
    return total


def _horizontal_direction(normal: np.ndarray) -> np.ndarray | None:
    """The horizontal line of a vertical plane, towards +X (+Y when along Y); None for a slab."""
    if abs(normal[2]) > _VERTICAL:
        return None
    along = np.array([-normal[1], normal[0], 0.0])
    along /= np.linalg.norm(along)
    if along[0] < -1e-6 or (abs(along[0]) <= 1e-6 and along[1] < 0.0):
        along = -along
    return along


def _panels(project: Project, kind: Kind) -> dict[str, list[_Panel]]:
    """The wall shells by their label of ``kind`` ("" for those without one)."""
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    thickness = {s.id: float(getattr(s, "h", 0.0) or 0.0) for s in project.sections}
    out: dict[str, list[_Panel]] = defaultdict(list)
    for element in project.elements:
        if not isinstance(element, SHELL_ELEMENT_CLASSES):
            continue
        label = getattr(element, kind) or ""
        if any(n not in coords for n in element.nodes):
            continue
        corners = np.array([coords[n] for n in element.nodes])
        vector = _polygon_vector(corners)
        area = float(np.linalg.norm(vector))
        if area <= 0.0:
            continue
        direction = _horizontal_direction(vector / area)
        if direction is None:
            continue
        out[label].append(
            _Panel(element, corners, direction, area, thickness.get(element.section_id, 0.0))
        )
    return out


def _main_direction(panels: Sequence[_Panel]) -> np.ndarray:
    """The plan direction with the most wall area (the longest leg)."""
    areas: dict[tuple[float, float], float] = defaultdict(float)
    for p in panels:
        areas[(round(float(p.direction[0]), 3), round(float(p.direction[1]), 3))] += p.area
    best = max(areas, key=lambda d: (round(areas[d], 9), d))
    same = [
        p
        for p in panels
        if abs(p.direction[0] - best[0]) < 2e-3 and abs(p.direction[1] - best[1]) < 2e-3
    ]
    mean = np.sum([p.direction * p.area for p in same], axis=0)
    return np.asarray(mean / np.linalg.norm(mean))


def _cut(
    panels: Sequence[_Panel],
    attached: Mapping[int, Sequence[_Panel]],
    along: np.ndarray,
    across: np.ndarray,
    at: float,
    first: float,
    last: bool,
    tol: float,
) -> WallCut:
    """The cut at ``at`` along ``along``: the shells beyond it, or before it at the last one.

    ``attached`` maps a joint to the shells of other members that hold it.
    """
    sign = -1.0 if last else 1.0

    def joints_on(p: _Panel) -> list[int]:
        """The positions of the panel's joints on the cut, when it is on the cut's side."""
        s = sign * (p.corners @ along - at)
        return [i for i in range(len(s)) if s[i] <= tol] if s.min() >= -tol else []

    members: list[tuple[int, tuple[int, ...]]] = []
    points: list[np.ndarray] = []
    joints: set[int] = set()
    moment, area, trace = np.zeros(3), 0.0, 0.0
    edges: list[tuple[np.ndarray, np.ndarray, float]] = []
    for p in panels:
        on = joints_on(p)
        if not on:
            continue
        members.append((p.element.id, tuple(on)))
        joints |= {p.element.nodes[i] for i in on}
        points += [p.corners[i] for i in on]
        n = len(p.corners)
        for i in range(n):
            j = (i + 1) % n
            if i in on and j in on:
                size = float(np.linalg.norm(p.corners[j] - p.corners[i]))
                weight = size * (p.thickness or 1.0)
                moment += weight * 0.5 * (p.corners[i] + p.corners[j])
                area += weight
                trace += size
                edges.append((p.corners[i], p.corners[j], p.thickness))
    beside = {p.element.id: p for joint in sorted(joints) for p in attached.get(joint, ())}
    for element_id, p in sorted(beside.items()):
        shared = tuple(i for i in joints_on(p) if p.element.nodes[i] in joints)
        if shared:
            members.append((element_id, shared))
    centre = moment / area if area > 0.0 else np.mean(points, axis=0)
    reach = np.array(points) @ across
    out = np.cross(along, across)
    return WallCut(
        members=tuple(members),
        at=float(at - first),
        centre=(float(centre[0]), float(centre[1]), float(centre[2])),
        length=float(np.ptp(reach)),
        thickness=area / trace if trace > 0.0 and all(p.thickness for p in panels) else 0.0,
        traces=tuple(
            (
                float((a - centre) @ across),
                float((a - centre) @ out),
                float((b - centre) @ across),
                float((b - centre) @ out),
                float(t),
            )
            for a, b, t in edges
        ),
    )


def _levels(spans: Sequence[np.ndarray], tol: float) -> list[float]:
    """The coordinates where joints cross the whole segment: no shell runs through them."""
    values = np.unique(np.concatenate(spans))
    kept: list[float] = []
    for value in values:
        if kept and value - kept[-1] <= tol:
            continue
        if not any(s.min() < value - tol and s.max() > value + tol for s in spans):
            kept.append(float(value))
    return kept


def _segment(
    key: int,
    kind: Kind,
    label: str,
    storey: str,
    panels: list[_Panel],
    attached: Mapping[int, Sequence[_Panel]],
    tol: float,
) -> WallSegment:
    up = np.array([0.0, 0.0, 1.0])
    horizontal = _main_direction(panels)
    first, second = (up, horizontal) if kind == "pier" else (horizontal, up)
    third = np.cross(first, second)
    levels = _levels([p.corners @ first for p in panels], tol)
    flat = all(abs(float(np.cross(p.direction, horizontal)[2])) < 0.02 for p in panels)
    return WallSegment(
        key=key,
        kind=kind,
        label=label,
        storey=storey,
        element_ids=tuple(sorted(p.element.id for p in panels)),
        axes=tuple((float(v[0]), float(v[1]), float(v[2])) for v in (first, second, third)),
        cuts=tuple(
            _cut(panels, attached, first, second, at, levels[0], k == len(levels) - 1, tol)
            for k, at in enumerate(levels)
        ),
        flat=flat,
    )


def _connected(panels: list[_Panel]) -> list[list[_Panel]]:
    """The panels split into sets joined through shared joints."""
    owner: dict[int, int] = {}
    parent = list(range(len(panels)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, p in enumerate(panels):
        for node in p.element.nodes:
            if node in owner:
                parent[root(i)] = root(owner[node])
            else:
                owner[node] = i
    groups: dict[int, list[_Panel]] = defaultdict(list)
    for i, p in enumerate(panels):
        groups[root(i)].append(p)
    return list(groups.values())


def wall_segments(project: Project) -> list[WallSegment]:
    """Every pier (by label, then storey upwards) and spandrel (by label, then upwards)."""
    if project.ndm != 3 or project.ndf != _DOFS or not has_wall_labels(project):
        return []
    tol = elevation_tolerance(project)
    levels = storey_levels(project)

    def level_of(z: float) -> int:
        """Index of the storey whose height holds ``z`` (the last one above them all)."""
        for k, level in enumerate(levels):
            if z <= level.storey.elevation + tol:
                return k
        return len(levels) - 1

    def name_of(k: int) -> str:
        storey = levels[k].storey
        return storey.name or f"#{storey.id}"

    out: list[WallSegment] = []
    piers = _panels(project, "pier")
    attached: dict[int, list[_Panel]] = defaultdict(list)
    for p in piers.pop("", []):
        for node in p.element.nodes:
            attached[node].append(p)
    for label, panels in sorted(piers.items()):
        by_level: dict[int, list[_Panel]] = defaultdict(list)
        for p in panels:
            by_level[level_of(float(p.corners[:, 2].mean())) if levels else 0].append(p)
        for k in sorted(by_level):
            storey = name_of(k) if levels else ""
            out.append(_segment(len(out) + 1, "pier", label, storey, by_level[k], attached, tol))
    spandrels = _panels(project, "spandrel")
    spandrels.pop("", None)
    for label, panels in sorted(spandrels.items()):
        groups = _connected(panels)
        spans = [
            (min(float(p.corners[:, 2].min()) for p in g), min(p.element.id for p in g), g)
            for g in groups
        ]
        for low, _first, group in sorted(spans, key=lambda item: item[:2]):
            storey = ""
            if levels:
                # The floor the beam is at: the lowest one at or above its bottom.
                high = max(float(p.corners[:, 2].max()) for p in group)
                at = [
                    k
                    for k, level in enumerate(levels)
                    if low + tol < level.storey.elevation <= high + tol
                ]
                storey = name_of(at[0] if at else level_of(0.5 * (low + high)))
            out.append(_segment(len(out) + 1, "spandrel", label, storey, group, {}, tol))
    return out


def _resultant(
    cut: WallCut,
    axes: np.ndarray,
    element_forces: Mapping[int, np.ndarray],
    coords: Mapping[int, Sequence[float]],
    nodes: Mapping[int, Sequence[int]],
) -> np.ndarray | None:
    """What the cut's joints apply to its shells, in the segment's axes; None without its shells' forces."""
    force, moment = np.zeros(3), np.zeros(3)
    centre = np.asarray(cut.centre)
    for element_id, positions in cut.members:
        values = element_forces.get(element_id)
        if values is None or np.size(values) != _DOFS * len(nodes[element_id]):
            return None
        row = np.asarray(values, dtype=float).reshape(-1, _DOFS)
        for i in positions:
            f = row[i, :3]
            force += f
            arm = np.asarray(coords[nodes[element_id][i]], dtype=float) - centre
            moment += row[i, 3:] + np.cross(arm, f)
    return np.concatenate([axes @ force, axes @ moment])


def segment_forces(
    project: Project,
    segments: Sequence[WallSegment],
    element_forces: Mapping[int, np.ndarray],
) -> dict[int, np.ndarray]:
    """``{segment key: P V2 V3 T M2 M3 at each of its cuts}``, one vector of ``6 n``.

    ``element_forces`` holds one vector per shell, the global forces its nodes
    apply to it (six per node). A segment with a shell it does not have is left
    out: it was labelled or meshed after the run.
    """
    coords = {n.id: n.coords for n in project.nodes}
    wanted = {eid for s in segments for cut in s.cuts for eid, _ in cut.members}
    nodes = {e.id: e.nodes for e in project.elements if e.id in wanted}
    out: dict[int, np.ndarray] = {}
    for segment in segments:
        axes = np.asarray(segment.axes)
        rows = [_resultant(cut, axes, element_forces, coords, nodes) for cut in segment.cuts]
        found = [row for row in rows if row is not None]
        if len(found) == len(rows):
            found[-1] = -found[-1]  # the last cut is seen from the segment's side
            out[segment.key] = np.concatenate(found)
    return out


def segment_name(segment: WallSegment) -> str:
    """``P1, Story2``: the label and its storey."""
    return f"{segment.label}, {segment.storey}" if segment.storey else segment.label


__all__ = [
    "WALL_COMPONENTS",
    "Kind",
    "WallCut",
    "WallSegment",
    "has_wall_labels",
    "segment_forces",
    "segment_name",
    "wall_labels",
    "wall_segments",
]
