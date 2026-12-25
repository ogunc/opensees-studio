"""How much loaded floor each beam and column supports: the area AT of a live load reduction.

The floor's load is followed down the structure the way it is done by hand, with
every beam simply supported, so the area does not depend on the stiffnesses:

* A **floor panel** (:class:`~opensees_studio.core.loads.FloorLoad`) gives each beam on its
  edges the area under its yield lines (or half the span, one-way), as
  :mod:`core.area_loads` hands it the load.
* A **loaded shell** gives its area to the nearest beam line of its level, which for a
  rectangular bay are the same yield lines; without beams, to the nearest column. What
  is nearest to a wall goes to the wall.
* A **beam line** is a chain of collinear horizontal frames. It rests on the columns,
  walls and supports under its joints, and on another beam line where it meets one that
  passes between two supports of its own (a girder) or joins the tips of cantilevers, and hands each span's area to its
  two ends by the lever rule. A **span** runs from support to support, whatever number of
  elements it is meshed into; past the last support it is a cantilever.
* A **column** takes what reaches its top joint and hands it to the column below, or to
  the beam it stands on.

Loads on members and joints that do not come from a panel or a shell carry no area.
Braces and sloped beams take none either. No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
import math
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import numpy as np

from opensees_studio.core.area_loads import (
    AreaLoadError,
    _frames,
    floor_member_loads,
    surface_corner_pressures,
)
from opensees_studio.core.design.live_load_reduction import MemberKind
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES, SHELL_ELEMENT_CLASSES
from opensees_studio.core.geometry.quadrature import face_tributary_areas

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

_COLLINEAR = math.cos(math.radians(1.0))
_HORIZONTAL = 0.01
"""Largest slope of a beam line."""
_DEPTH = 200
"""Transfers followed for one packet of area, against beams that rest on each other."""
_CELLS = 3
"""Each shell is split into this many cells per side to find what is nearest."""


@dataclass
class SupportedArea:
    """What one span, cantilever or column storey supports."""

    kind: MemberKind
    element_ids: tuple[int, ...]
    area: float = 0.0
    load: float = 0.0
    """The load on that area (force)."""
    floors: set[float] = field(default_factory=set)
    """Elevations of the loaded floors the area is in."""
    overhangs: int = 0
    """Column: plan directions in which a cantilever leaves one of its joints."""
    edge_slab: bool = False
    """Beam: cantilevers leave both its ends, across it."""

    @property
    def pressure(self) -> float:
        """The mean load per area."""
        return self.load / self.area if self.area > 0.0 else 0.0


@dataclass
class TributaryAreas:
    by_element: dict[int, SupportedArea] = field(default_factory=dict)
    """Element id → its span or column storey (shared by the elements of a span)."""
    notes: list[str] = field(default_factory=list)


@dataclass
class _Line:
    """A beam line: its joints in order, where they are, and what it rests on."""

    nodes: list[int]
    elements: list[Any]
    at: list[float]
    origin: np.ndarray
    axis: np.ndarray
    level: float
    supports: dict[int, int | None] = field(default_factory=dict)
    """Joint index → the line that supports it there, None for a column, wall or support."""
    spans: list[tuple[int, int, SupportedArea]] = field(default_factory=list)
    """Joint indices of each span or cantilever, in order."""

    def between(self, index: int) -> bool:
        """Whether the joint lies strictly between two supports."""
        return any(k < index for k in self.supports) and any(k > index for k in self.supports)

    def position(self, node: int) -> float:
        return self.at[self.nodes.index(node)]


class _Structure:
    def __init__(self, project: Project) -> None:
        self.project = project
        self.coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
        points = np.array(list(self.coords.values())) if self.coords else np.zeros((1, 3))
        self.tol = 1e-6 * (float(np.max(np.ptp(points, axis=0))) or 1.0)
        self.held = {n.id for n in project.nodes if n.restraint[2]}
        self.columns_below: dict[int, list[tuple[Any, int]]] = defaultdict(list)
        self.walls: list[tuple[np.ndarray, np.ndarray]] = []
        self.wall_nodes: set[int] = set()
        self.slabs: dict[int, Any] = {}
        horizontal: list[Any] = []
        for element in project.elements:
            nodes = [int(n) for n in element.nodes]
            if any(n not in self.coords for n in nodes):
                continue
            if isinstance(element, FRAME_ELEMENT_CLASSES) and len(nodes) == 2:
                delta = self.coords[nodes[1]] - self.coords[nodes[0]]
                length = float(np.linalg.norm(delta))
                if length <= self.tol:
                    continue
                if abs(float(delta[2])) <= _HORIZONTAL * length:
                    horizontal.append(element)
                elif abs(float(delta[2])) >= 0.8 * length:
                    top, bottom = (nodes[1], nodes[0]) if delta[2] > 0 else (nodes[0], nodes[1])
                    self.columns_below[top].append((element, bottom))
            elif isinstance(element, SHELL_ELEMENT_CLASSES):
                z = [float(self.coords[n][2]) for n in nodes]
                size = max(
                    float(np.linalg.norm(self.coords[a] - self.coords[b]))
                    for a in nodes
                    for b in nodes
                )
                if max(z) - min(z) <= _HORIZONTAL * size:
                    self.slabs[element.id] = element
                else:
                    self._add_wall(nodes)
        self.lines = self._beam_lines(horizontal)
        self.line_of = {e.id: k for k, line in enumerate(self.lines) for e in line.elements}
        self.lines_at: dict[int, list[int]] = defaultdict(list)
        for k, line in enumerate(self.lines):
            for node in line.nodes:
                self.lines_at[node].append(k)
        self._find_supports()
        self.columns: dict[int, SupportedArea] = {}
        self._make_spans()

    def _add_wall(self, nodes: list[int]) -> None:
        for a, b in zip(nodes, [*nodes[1:], nodes[0]], strict=True):
            if abs(float(self.coords[a][2] - self.coords[b][2])) <= self.tol:
                self.walls.append((self.coords[a], self.coords[b]))
        lowest = min(float(self.coords[n][2]) for n in nodes)
        self.wall_nodes.update(n for n in nodes if float(self.coords[n][2]) > lowest + self.tol)

    def _beam_lines(self, elements: list[Any]) -> list[_Line]:
        at: dict[int, list[Any]] = defaultdict(list)
        axis: dict[int, np.ndarray] = {}
        for e in elements:
            delta = self.coords[int(e.nodes[1])] - self.coords[int(e.nodes[0])]
            axis[e.id] = delta / float(np.linalg.norm(delta))
            for n in e.nodes:
                at[int(n)].append(e)

        def far(e: Any, node: int) -> int:
            return int(e.nodes[1]) if int(e.nodes[0]) == node else int(e.nodes[0])

        def beyond(e: Any, node: int) -> Any:
            here = self.coords[node]
            for other in at[node]:
                if other.id == e.id or abs(float(axis[other.id] @ axis[e.id])) < _COLLINEAR:
                    continue
                if (
                    float(
                        (self.coords[far(other, node)] - here) @ (here - self.coords[far(e, node)])
                    )
                    > 0
                ):
                    return other
            return None

        lines: list[_Line] = []
        seen: set[int] = set()
        for e in elements:
            if e.id in seen:
                continue
            seen.add(e.id)
            chain, nodes = [e], [int(e.nodes[0]), int(e.nodes[1])]
            for forward in (True, False):
                while True:
                    last, node = (chain[-1], nodes[-1]) if forward else (chain[0], nodes[0])
                    found = beyond(last, node)
                    if found is None or found.id in seen:
                        break
                    seen.add(found.id)
                    if forward:
                        chain.append(found)
                        nodes.append(far(found, node))
                    else:
                        chain.insert(0, found)
                        nodes.insert(0, far(found, node))
            origin = self.coords[nodes[0]]
            run = self.coords[nodes[-1]] - origin
            unit = run / float(np.linalg.norm(run))
            lines.append(
                _Line(
                    nodes,
                    chain,
                    [float((self.coords[n] - origin) @ unit) for n in nodes],
                    origin,
                    unit,
                    float(origin[2]),
                )
            )
        return lines

    def stands(self, node: int) -> bool:
        """Whether a column, a wall or a support is under the joint."""
        return node in self.held or node in self.columns_below or node in self.wall_nodes

    def _find_supports(self) -> None:
        for line in self.lines:
            line.supports = {i: None for i, n in enumerate(line.nodes) if self.stands(n)}
        while found := self._resting(on_tips=False) or self._resting(on_tips=True):
            for k, i, other in found:
                self.lines[k].supports[i] = other

    def _resting(self, *, on_tips: bool) -> list[tuple[int, int, int]]:
        """``(line, joint index, supporting line)`` of the joints that rest on another line.

        On one that passes between two supports there, or, with ``on_tips``, a line
        with no support of its own yet on one that is held somewhere (the beam that
        joins the tips of the cantilevers).
        """
        found: list[tuple[int, int, int]] = []
        for k, line in enumerate(self.lines):
            if on_tips and line.supports:
                continue
            for i, node in enumerate(line.nodes):
                if i in line.supports or line.between(i):
                    continue
                for other in self.lines_at[node]:
                    beam = self.lines[other]
                    holds = beam.supports if on_tips else beam.between(beam.nodes.index(node))
                    if other != k and holds:
                        found.append((k, i, other))
                        break
        return found

    def _make_spans(self) -> None:
        overhangs: dict[int, list[np.ndarray]] = defaultdict(list)
        for line in self.lines:
            marks = sorted(line.supports)
            last = len(line.nodes) - 1
            cuts = sorted({0, last, *marks})
            for a, b in itertools.pairwise(cuts):
                ids = tuple(e.id for e in line.elements[a:b])
                whole = a in line.supports and b in line.supports
                kind: MemberKind = "beam" if whole else "cantilever"
                line.spans.append((a, b, SupportedArea(kind, ids)))
                if not whole and marks:
                    root = b if b in line.supports else a
                    overhangs[line.nodes[root]].append(line.axis)
        for line in self.lines:
            for a, b, span in line.spans:
                span.edge_slab = span.kind == "beam" and all(
                    any(abs(float(d @ line.axis)) < 0.5 for d in overhangs.get(line.nodes[i], ()))
                    for i in (a, b)
                )
        # A column carries the overhangs of the floors above it: from the top down.
        carried: dict[int, int] = {}
        for top in sorted(self.columns_below, key=lambda n: -float(self.coords[n][2])):
            count = max(min(len(overhangs.get(top, ())), 2), carried.get(top, 0))
            for element, bottom in self.columns_below[top]:
                self.columns[element.id] = SupportedArea("column", (element.id,), overhangs=count)
                carried[bottom] = max(count, carried.get(bottom, 0))

    # ── following the load down ──
    def on_line(
        self, k: int, position: float, amount: np.ndarray, level: float, depth: int = 0
    ) -> None:
        """``amount`` (area, load) at ``position`` of line ``k``."""
        line = self.lines[k]
        if depth > _DEPTH or not line.spans:
            return
        a, b, span = next(
            (s for s in line.spans if position <= line.at[s[1]] + self.tol), line.spans[-1]
        )
        self._credit(span, amount, level)
        ends = [i for i in (a, b) if i in line.supports]
        if not ends:
            return
        if len(ends) == 1:
            shares = {ends[0]: 1.0}
        else:
            t = (position - line.at[a]) / (line.at[b] - line.at[a])
            t = min(max(t, 0.0), 1.0)
            shares = {a: 1.0 - t, b: t}
        for i, share in shares.items():
            if share <= 0.0:
                continue
            supporter = line.supports[i]
            if supporter is None:
                self.on_joint(line.nodes[i], share * amount, level, depth + 1)
            else:
                other = self.lines[supporter]
                self.on_line(
                    supporter, other.position(line.nodes[i]), share * amount, level, depth + 1
                )

    def on_joint(self, node: int, amount: np.ndarray, level: float, depth: int = 0) -> None:
        """``amount`` on a joint that a column, a wall or a support is under."""
        while depth <= _DEPTH and node not in self.held:
            below = self.columns_below.get(node)
            if not below:
                break
            for element, bottom in below[1:]:
                self._credit(self.columns[element.id], amount / len(below), level)
                self.on_joint(bottom, amount / len(below), level, depth + 1)
            element, bottom = below[0]
            amount = amount / len(below)
            self._credit(self.columns[element.id], amount, level)
            node = bottom
            depth += 1
        if self.stands(node):
            return
        for k in self.lines_at.get(node, ()):  # a column that stands on a beam
            if self.lines[k].between(self.lines[k].nodes.index(node)):
                self.on_line(k, self.lines[k].position(node), amount, level, depth + 1)
                return

    @staticmethod
    def _credit(target: SupportedArea, amount: np.ndarray, level: float) -> None:
        target.area += float(amount[0])
        target.load += float(amount[1])
        target.floors.add(level)

    # ── the loads ──
    def panels(self, floors: Iterable[tuple[Any, float]], notes: list[str]) -> dict[int, _Direct]:
        direct: dict[int, _Direct] = defaultdict(_Direct)
        frames = _frames(self.project)
        element_of = {e.id: e for line in self.lines for e in line.elements}
        for load, factor in floors:
            q = abs(load.value * factor)
            if q == 0.0:
                continue
            try:
                pieces = floor_member_loads(
                    self.project, load.model_copy(update={"value": 1.0}), frames=frames
                )
            except AreaLoadError as exc:
                notes.append(str(exc))
                continue
            for piece in pieces:
                k = self.line_of.get(piece.element_id)
                if k is None:
                    continue
                nodes = element_of[piece.element_id].nodes
                pi, pj = (self.lines[k].position(int(n)) for n in nodes)
                wa, wb = (float(np.linalg.norm(w)) for w in (piece.start(), piece.end()))
                if wa + wb <= 0.0:
                    continue
                run = piece.x_end - piece.x_start
                area = abs(pj - pi) * run * (wa + wb) / 2.0
                x = piece.x_start + run * (wa + 2.0 * wb) / (3.0 * (wa + wb))
                direct[k].add(self.lines[k], pi + x * (pj - pi), area, area * q)
        return direct

    def shells(
        self, loads: Iterable[tuple[Any, float]], direct: dict[int, _Direct]
    ) -> list[tuple[int, np.ndarray, float]]:
        """Give each loaded shell's area to what is nearest; returns what goes to columns."""
        joints: list[tuple[int, np.ndarray, float]] = []
        by_level: dict[float, list[tuple[np.ndarray, float, float]]] = defaultdict(list)
        pressures: dict[int, float] = defaultdict(float)
        for load, factor in loads:
            element = self.slabs.get(load.element_id)
            if element is None or load.direction in ("X", "Y"):
                continue
            if len(element.nodes) == 4 and load.joint_pattern_id is not None:
                value = float(np.mean(surface_corner_pressures(self.project, load)))
            else:
                value = float(load.value)
            pressures[element.id] += abs(value * factor)
        for eid, q in pressures.items():
            if q == 0.0:
                continue
            corners = np.array([self.coords[int(n)] for n in self.slabs[eid].nodes])
            area = float(np.sum(face_tributary_areas(corners)))
            level = next(
                (z for z in by_level if abs(z - corners[0][2]) <= self.tol), float(corners[0][2])
            )
            cells = _cells(corners)
            by_level[level] += [(c, area * w, q) for c, w in cells]
        for level, cells_here in by_level.items():
            self._nearest(level, cells_here, direct, joints)
        return joints

    def _nearest(
        self,
        level: float,
        cells: list[tuple[np.ndarray, float, float]],
        direct: dict[int, _Direct],
        joints: list[tuple[int, np.ndarray, float]],
    ) -> None:
        points = np.array([c[0] for c in cells])
        targets: list[tuple[str, Any]] = []
        distances: list[np.ndarray] = []
        for k, line in enumerate(self.lines):
            if abs(line.level - level) <= self.tol and line.supports:
                targets.append(("line", k))
                distances.append(_to_segment(points, line.origin, self.coords[line.nodes[-1]]))
        for a, b in self.walls:
            if abs(float(a[2]) - level) <= self.tol:
                targets.append(("wall", None))
                distances.append(_to_segment(points, a, b))
        for node in {*self.columns_below, *self.held}:
            if abs(float(self.coords[node][2]) - level) <= self.tol and node not in self.lines_at:
                targets.append(("joint", node))
                distances.append(np.linalg.norm(points - self.coords[node], axis=1))
        if not targets:
            return
        table = np.array(distances)
        # A cell as near to two beams (on the yield line) is half of each.
        nearest = table <= table.min(axis=0) + self.tol
        to_joint: dict[int, np.ndarray] = {}
        for (point, whole, q), near in zip(cells, nearest.T, strict=True):
            area = whole / int(near.sum())
            for index in np.flatnonzero(near):
                kind, key = targets[int(index)]
                if kind == "line":
                    line = self.lines[key]
                    position = float((point - line.origin) @ line.axis)
                    direct.setdefault(key, _Direct()).add(line, position, area, area * q)
                elif kind == "joint":
                    to_joint[key] = to_joint.get(key, np.zeros(2)) + np.array([area, area * q])
        joints += [(node, amount, level) for node, amount in to_joint.items()]


class _Direct:
    """The area handed straight to the spans of a line: per span, its sum and its centroid."""

    def __init__(self) -> None:
        self.spans: dict[int, np.ndarray] = {}

    def add(self, line: _Line, position: float, area: float, load: float) -> None:
        position = min(max(position, 0.0), line.at[-1])
        index = next(
            (i for i, (_a, b, _s) in enumerate(line.spans) if position <= line.at[b]),
            len(line.spans) - 1,
        )
        row = self.spans.setdefault(index, np.zeros(3))
        row += (area, load, area * position)


def _cells(corners: np.ndarray) -> list[tuple[np.ndarray, float]]:
    """Points of a shell and the share of its area each stands for."""
    if len(corners) == 3:
        mids = [(corners[k] + corners[(k + 1) % 3]) / 2.0 for k in range(3)]
        return [(m, 1.0 / 3.0) for m in mids]
    out = []
    for i in range(_CELLS):
        for j in range(_CELLS):
            s, t = (i + 0.5) / _CELLS, (j + 0.5) / _CELLS
            point = (
                (1 - s) * (1 - t) * corners[0]
                + s * (1 - t) * corners[1]
                + s * t * corners[2]
                + (1 - s) * t * corners[3]
            )
            out.append((point, 1.0 / _CELLS**2))
    return out


def _to_segment(points: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    run = b - a
    t = np.clip((points - a) @ run / float(run @ run), 0.0, 1.0)
    return np.asarray(np.linalg.norm(points - (a + t[:, None] * run), axis=1))


def tributary_areas(project: Project, loads: Iterable[tuple[Any, float]]) -> TributaryAreas:
    """The area each beam span and column supports of ``loads``, ``(plain pattern, factor)``."""
    patterns = [(p, f) for p, f in loads if getattr(p, "type", "") == "Plain" and f != 0.0]
    out = TributaryAreas()
    if project.ndm != 3:
        out.notes.append("A 2D model has no floor area: type the tributary area of its members.")
        return out
    structure = _Structure(project)
    direct = structure.panels(((x, f) for p, f in patterns for x in p.floor_loads), out.notes)
    joints = structure.shells(((x, f) for p, f in patterns for x in p.surface_loads), direct)
    for k, given in direct.items():
        for row in given.spans.values():
            level = structure.lines[k].level
            structure.on_line(k, float(row[2] / row[0]), row[:2].copy(), level)
    for node, amount, level in joints:
        structure.on_joint(node, amount, level)
    if any(
        p.element_loads or p.point_loads or p.distributed_loads or p.nodal_loads
        for p, _ in patterns
    ):
        out.notes.append(
            "Loads typed on members and joints carry no area: only floor panels and shells do."
        )
    supported = [s for line in structure.lines for _a, _b, s in line.spans]
    for item in [*supported, *structure.columns.values()]:
        if item.area > 0.0:
            out.by_element.update(dict.fromkeys(item.element_ids, item))
    return out


__all__ = ["SupportedArea", "TributaryAreas", "tributary_areas"]
