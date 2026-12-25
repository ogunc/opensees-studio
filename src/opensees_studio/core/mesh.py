"""Meshing: subdividing members, subdividing shells, and joining them up.

Three operations that a structural modeller expects to be automatic, all of them
pure geometry on the project's own models:

* **Bars** (any two-node element) are split into equal pieces no longer than a
  target size. The pieces inherit the section, the material and the element's own
  fields, and the distributed loads of the original follow it — a bar cut in
  three must carry the same `q`, not a third of it.
* **Shells** (any four-node face) are subdivided ``m x n`` by bilinear
  interpolation in their own natural coordinates, which keeps the winding and
  works for a general quadrilateral, not only for a rectangle. The interior grid
  is built through a **shared node table seeded with the model's existing
  nodes**, so a shell's corners are the nodes that were already there, two meshed
  shells of the same size share their common edge, and a mesh never lands a new
  node on top of an old one.
* **The joins** are what make a mesh usable: a bar is split at every node that
  lies on it (so a frame that meets a slab edge is connected there), and bars are
  split where they cross each other. Both are done with a tolerance the caller
  owns, and both reuse the node that already exists instead of creating one.

Everything here is a *plan* — the nodes and elements to add, the elements to
remove, and the notes of what was skipped — so it can be tested without touching
a project and applied by one command in one undo step. This module is part of
``core``: no Qt, no openseespy.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.area_mesh import plan_area_grids
from opensees_studio.core.duplicates import default_tolerance
from opensees_studio.core.geometry.elements import (
    FRAME_ELEMENT_CLASSES,
    CorotTrussElement,
    FrameMember,
    TrussElement,
)
from opensees_studio.core.geometry.frame_options import EndRelease
from opensees_studio.core.geometry.node import Node, Restraint6
from opensees_studio.core.project import Project

#: A node with nothing restrained.
FREE_RESTRAINT: Restraint6 = (False, False, False, False, False, False)


def inherit_restraint(first: Restraint6, second: Restraint6) -> Restraint6:
    """The DOF both of ``first`` and ``second`` have restrained."""
    return (
        bool(first[0]) and bool(second[0]),
        bool(first[1]) and bool(second[1]),
        bool(first[2]) and bool(second[2]),
        bool(first[3]) and bool(second[3]),
        bool(first[4]) and bool(second[4]),
        bool(first[5]) and bool(second[5]),
    )


#: Two points closer than this are the same point, in project units. Small
#: enough for millimetre models and large enough for floating-point noise.
COINCIDENT_TOLERANCE = 1e-6

Point3 = tuple[float, float, float]


class MeshError(ValueError):
    """The requested mesh cannot be built."""


@dataclass
class MeshPlan:
    """Nodes and elements to add, elements to remove, and what was left out."""

    new_nodes: list[Node] = field(default_factory=list)
    new_elements: list[Any] = field(default_factory=list)
    removed_element_ids: list[int] = field(default_factory=list)
    #: removed element id -> the elements that replace it (their loads follow).
    replacements: dict[int, list[int]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not (self.new_nodes or self.new_elements or self.removed_element_ids)

    def summary(self) -> str:
        if self.is_empty:
            return self.notes[0] if self.notes else "Nothing to mesh."
        parts = []
        if self.new_elements:
            parts.append(f"+{len(self.new_elements)} element(s)")
            parts.append(f"+{len(self.new_nodes)} node(s)")
        if self.removed_element_ids:
            parts.append(f"-{len(self.removed_element_ids)} element(s) replaced")
        text = ", ".join(parts) + "."
        if self.notes:
            text += " " + " ".join(self.notes)
        return text


class _Working:
    """A model being meshed: the project's nodes and elements plus what we add.

    The stages chain through this, so "mesh the shells and then join the bars to
    the new edges" sees the nodes the first stage created.
    """

    def __init__(self, project: Project) -> None:
        self.nodes: list[Node] = list(project.nodes)
        self.elements: list[Any] = list(project.elements)
        self.removed: set[int] = set()
        self.replacements: dict[int, list[int]] = defaultdict(list)
        self.added_nodes: dict[int, Node] = {}
        self.added_elements: dict[int, Any] = {}
        self.notes: list[str] = []
        self.refused: list[str] = []
        #: Nodes a mesh never lands on (a diaphragm's floating centre of mass).
        self.aside: set[int] = set()
        #: The project element each piece comes from, so a later stage keeps
        #: treating a piece of a selected element as selected.
        self.origin: dict[int, int] = {}
        self.next_node = project.next_node_id()
        self.next_element = project.next_element_id()
        self._node_by_id: dict[int, Node] = {node.id: node for node in self.nodes}
        self._by_cell: dict[tuple[int, int, int], list[int]] = defaultdict(list)
        self._points: dict[int, Point3] = {}
        #: Side of the cells of the node table: never below the largest tolerance
        #: asked so far, so a node is always in a cell next to the one searched.
        self._step = COINCIDENT_TOLERANCE
        for node in self.nodes:
            self._index(node.id, node.coords)

    # ── node table ──────────────────────────────────────────────────
    def _cell(self, point: Point3) -> tuple[int, int, int]:
        step = self._step
        return (
            math.floor(point[0] / step),
            math.floor(point[1] / step),
            math.floor(point[2] / step),
        )

    def _index(self, node_id: int, point: Point3) -> None:
        self._by_cell[self._cell(point)].append(node_id)
        self._points[node_id] = point

    def _widen(self, tolerance: float) -> None:
        """Rebuild the node table with cells at least ``tolerance`` wide."""
        if tolerance <= self._step:
            return
        self._step = tolerance
        self._by_cell = defaultdict(list)
        for node_id, point in self._points.items():
            self._by_cell[self._cell(point)].append(node_id)

    def node_at(
        self,
        point: Point3,
        tolerance: float = COINCIDENT_TOLERANCE,
        *,
        on_edge_of: tuple[int, int] | None = None,
    ) -> int:
        """The id of a node at ``point``, creating one when there is none.

        ``on_edge_of`` names the two nodes a new node is inserted *between along a
        supported edge* (a shell's edge). The new node then inherits the DOFs both
        of them have restrained, so meshing a slab whose edge is supported does not
        quietly unsupport the middle of that edge. Two things it deliberately does
        not do: interior mesh nodes are free (nothing is inherited), and a node
        created at a crossing of two members is free (a crossing is not a support).
        """
        self._widen(tolerance)
        cell = self._cell(point)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for node_id in self._by_cell.get(
                        (cell[0] + dx, cell[1] + dy, cell[2] + dz), ()
                    ):
                        if node_id in self.aside:
                            continue
                        other = self._points[node_id]
                        if (
                            abs(other[0] - point[0]) <= tolerance
                            and abs(other[1] - point[1]) <= tolerance
                            and abs(other[2] - point[2]) <= tolerance
                        ):
                            return node_id
        restraint = FREE_RESTRAINT
        if on_edge_of is not None:
            first, second = (self._node_by_id[node_id] for node_id in on_edge_of)
            restraint = inherit_restraint(first.restraint, second.restraint)
        node = Node(id=self.next_node, coords=point, restraint=restraint)
        self.next_node += 1
        self.nodes.append(node)
        self._node_by_id[node.id] = node
        self.added_nodes[node.id] = node
        self._index(node.id, point)
        return node.id

    def selected(self, element: Any, element_ids: set[int] | None) -> bool:
        """Whether ``element`` is, or is a piece of, one of ``element_ids`` (None: all)."""
        return element_ids is None or self.origin.get(element.id, element.id) in element_ids

    def replace(self, element: Any, chunks: list[list[int]]) -> None:
        """Replace ``element`` with one element per chunk of nodes."""
        self.removed.add(element.id)
        source = self.origin.get(element.id, element.id)
        for k, nodes in enumerate(chunks):
            update: dict[str, Any] = {"id": self.next_element, "nodes": tuple(nodes)}
            if isinstance(element, FrameMember):
                # End releases and end offsets stay at the member's two ends:
                # the new interior joints are continuous.
                first, last = k == 0, k == len(chunks) - 1
                releases, offsets = element.releases, element.end_offsets
                update["releases"] = releases.model_copy(
                    update={
                        "i": releases.i if first else EndRelease(),
                        "j": releases.j if last else EndRelease(),
                    }
                )
                update["end_offsets"] = offsets.model_copy(
                    update={
                        "length_i": offsets.length_i if first else 0.0,
                        "length_j": offsets.length_j if last else 0.0,
                    }
                )
            new = element.model_copy(update=update)
            self.origin[new.id] = source
            self.next_element += 1
            self.elements.append(new)
            self.added_elements[new.id] = new
            self.replacements[element.id].append(new.id)

    def plan(self) -> MeshPlan:
        # A piece a later stage divided again is neither new nor removed: its
        # own pieces take its place in the list of the element it came from.
        def final(element_id: int) -> list[int]:
            if element_id not in self.removed:
                return [element_id]
            return [k for piece in self.replacements[element_id] for k in final(piece)]

        return MeshPlan(
            new_nodes=[self.added_nodes[key] for key in sorted(self.added_nodes)],
            new_elements=[
                self.added_elements[key]
                for key in sorted(self.added_elements)
                if key not in self.removed
            ],
            removed_element_ids=sorted(self.removed - self.added_elements.keys()),
            replacements={
                key: [k for piece in value for k in final(piece)]
                for key, value in self.replacements.items()
                if key not in self.added_elements
            },
            notes=self.notes,
            refused=self.refused,
        )


# ──────────────────────────── helpers ────────────────────────────
def _coords(node_id: int, lookup: dict[int, Node]) -> np.ndarray:
    return np.asarray(lookup[node_id].coords, dtype=float)


def _closest_between_segments(
    p0: np.ndarray, p1: np.ndarray, q0: np.ndarray, q1: np.ndarray
) -> tuple[float, float, float]:
    """``(s, t, distance)`` between two segments (the standard clamped solution)."""
    u, v, w = p1 - p0, q1 - q0, p0 - q0
    a, b, c = float(u @ u), float(u @ v), float(v @ v)
    d, e = float(u @ w), float(v @ w)
    denominator = a * c - b * b
    s = t = 0.0
    if denominator > 1e-18:  # not parallel
        s = (b * e - c * d) / denominator
        t = (a * e - b * d) / denominator
    s = min(max(s, 0.0), 1.0)
    t = min(max(t, 0.0), 1.0)
    # Refine: with one parameter clamped the other is the projection.
    s = min(max((b * t - d) / a, 0.0), 1.0) if a > 1e-18 else 0.0
    t = min(max((b * s + e) / c, 0.0), 1.0) if c > 1e-18 else 0.0
    distance = float(np.linalg.norm((p0 + s * u) - (q0 + t * v)))
    return s, t, distance


#: The stretch at each end of a bar where a node or a crossing does not split it,
#: as a fraction of the tolerance. A beam that ends 35 mm from a truss joint, on
#: the chord, still rests on the chord: only a node practically at the end is
#: taken as the end itself.
END_CLEARANCE = 0.1


def _cell_size(ends: np.ndarray, tolerance: float) -> float:
    """Side of the cells of a :class:`_Cells` grid: about one bar long."""
    lengths = np.linalg.norm(ends[:, 1] - ends[:, 0], axis=1)
    typical = float(np.median(lengths)) if len(lengths) else 1.0
    return max(typical, 10.0 * tolerance, 1e-12)


class _Cells:
    """A uniform grid of boxes, so a bar is compared only with what is near it.

    Without it a model of tens of thousands of bars compares every bar with every
    node and every other bar, which takes minutes.
    """

    def __init__(self, size: float) -> None:
        self.size = size
        self.items: dict[tuple[int, int, int], list[int]] = defaultdict(list)

    def keys(self, low: np.ndarray, high: np.ndarray) -> list[tuple[int, int, int]]:
        first = np.floor(low / self.size).astype(int)
        last = np.floor(high / self.size).astype(int)
        return [
            (i, j, k)
            for i in range(first[0], last[0] + 1)
            for j in range(first[1], last[1] + 1)
            for k in range(first[2], last[2] + 1)
        ]

    def add(self, item: int, low: np.ndarray, high: np.ndarray) -> None:
        for key in self.keys(low, high):
            self.items[key].append(item)

    def near(self, low: np.ndarray, high: np.ndarray) -> set[int]:
        found: set[int] = set()
        for key in self.keys(low, high):
            found.update(self.items.get(key, ()))
        return found


def _chain(first: int, last: int, hits: list[tuple[float, int]]) -> list[int]:
    """The nodes of a bar split at ``hits`` (position along it, node), in order.

    Several crossings can land on one node; a node appears once, and never as a
    piece from a node to itself.
    """
    chain = [first]
    for _, node_id in sorted(hits):
        if node_id not in chain and node_id != last:
            chain.append(node_id)
    chain.append(last)
    return chain


def _bar_like(element: Any) -> bool:
    """A frame or a truss: zero-length elements, bearings and links are never split."""
    return isinstance(element, (*FRAME_ELEMENT_CLASSES, TrussElement, CorotTrussElement))


def _face_like(element: Any) -> bool:
    return len(element.nodes) == 4


def _edge_pair(
    i: int, j: int, m: int, n: int, *, corners: tuple[int, int, int, int]
) -> tuple[int, int] | None:
    """The two corner nodes of the shell edge a grid point lies on, if any."""
    c0, c1, c2, c3 = corners
    if j == 0 and 0 < i < m:
        return c0, c1
    if i == m and 0 < j < n:
        return c1, c2
    if j == n and 0 < i < m:
        return c3, c2
    if i == 0 and 0 < j < n:
        return c0, c3
    return None  # a corner (an existing node) or an interior point


def _target_divisions(length: float, target: float) -> int:
    if target <= 0.0:
        raise MeshError("The target size must be positive.")
    if length <= target:
        return 1
    return max(1, math.ceil(length / target - 1e-9))


# ──────────────────────────── bars ────────────────────────────
def mesh_bars(
    project: Project,
    element_ids: set[int] | None = None,
    *,
    target_size: float,
    working: _Working | None = None,
) -> MeshPlan:
    """Split the selected bars into pieces no longer than ``target_size``."""
    state = working or _Working(project)
    lookup = {node.id: node for node in state.nodes}
    selected = [
        element
        for element in state.elements
        if element.id not in state.removed
        and _bar_like(element)
        and state.selected(element, element_ids)
    ]
    split = 0
    for element in selected:
        start, end = _coords(element.nodes[0], lookup), _coords(element.nodes[1], lookup)
        length = float(np.linalg.norm(end - start))
        divisions = _target_divisions(length, target_size)
        if divisions == 1:
            continue
        interior = [
            state.node_at(tuple(start + (end - start) * (index / divisions)))
            for index in range(1, divisions)
        ]
        chain = [element.nodes[0], *interior, element.nodes[1]]
        state.replace(element, [[chain[i], chain[i + 1]] for i in range(len(chain) - 1)])
        lookup = {node.id: node for node in state.nodes}
        split += 1
    state.notes.append(
        f"{split} bar(s) split at {target_size:g}." if split else "No bar longer than the target."
    )
    return state.plan()


# ──────────────────────────── shells ────────────────────────────
def mesh_shells(
    project: Project,
    element_ids: set[int] | None = None,
    *,
    target_size: float,
    working: _Working | None = None,
) -> MeshPlan:
    """Subdivide the selected shells into quads no larger than ``target_size``.

    The subdivision is ``m x n`` in the element's natural coordinates, computed
    from the mean length of the two pairs of opposite edges, and the interior
    grid comes from the bilinear map of the four corners — so a general
    quadrilateral meshes without leaving its own edges, and the winding (which a
    shell's normal depends on) is preserved.
    """
    state = working or _Working(project)
    lookup = {node.id: node for node in state.nodes}
    selected = [
        element
        for element in state.elements
        if element.id not in state.removed
        and _face_like(element)
        and state.selected(element, element_ids)
    ]
    meshed = 0
    for element in selected:
        corners = [_coords(node_id, lookup) for node_id in element.nodes]
        p0, p1, p2, p3 = corners
        across = 0.5 * (float(np.linalg.norm(p1 - p0)) + float(np.linalg.norm(p2 - p3)))
        down = 0.5 * (float(np.linalg.norm(p3 - p0)) + float(np.linalg.norm(p2 - p1)))
        m = _target_divisions(across, target_size)
        n = _target_divisions(down, target_size)
        if m == 1 and n == 1:
            continue
        c0, c1, c2, c3 = element.nodes  # the shell's own corners, in winding order
        grid: list[list[int]] = []
        for j in range(n + 1):
            eta = j / n
            row: list[int] = []
            for i in range(m + 1):
                xi = i / m
                point = (
                    (1 - xi) * (1 - eta) * p0
                    + xi * (1 - eta) * p1
                    + xi * eta * p2
                    + (1 - xi) * eta * p3
                )
                edge = _edge_pair(i, j, m, n, corners=(c0, c1, c2, c3))
                row.append(state.node_at(tuple(point), on_edge_of=edge))
            grid.append(row)
        cells = [
            [
                grid[j][i],
                grid[j][i + 1],
                grid[j + 1][i + 1],
                grid[j + 1][i],
            ]
            for j in range(n)
            for i in range(m)
        ]
        state.replace(element, cells)
        lookup = {node.id: node for node in state.nodes}
        meshed += 1
    state.notes.append(
        f"{meshed} shell(s) subdivided at {target_size:g}."
        if meshed
        else "No shell larger than the target."
    )
    return state.plan()


# ──────────────────────────── the joins ────────────────────────────
def split_bars_at_nodes(
    project: Project,
    element_ids: set[int] | None = None,
    *,
    tolerance: float = COINCIDENT_TOLERANCE,
    working: _Working | None = None,
) -> MeshPlan:
    """Split bars at every node that lies inside them.

    This is the join that makes a mesh conforming: a column whose top lands in the
    middle of a beam's span, or a frame drawn across a slab edge, gets a node
    there instead of passing by.
    """
    state = working or _Working(project)
    lookup = {node.id: node for node in state.nodes}
    all_ids = np.array([node.id for node in state.nodes], dtype=int)
    all_points = np.array([node.coords for node in state.nodes], dtype=float).reshape(-1, 3)
    bars = [
        element
        for element in state.elements
        if element.id not in state.removed
        and _bar_like(element)
        and state.selected(element, element_ids)
    ]
    ends = np.array(
        [[_coords(e.nodes[0], lookup), _coords(e.nodes[1], lookup)] for e in bars], dtype=float
    ).reshape(-1, 2, 3)
    cells = _Cells(_cell_size(ends, tolerance))
    for index, point in enumerate(all_points):
        cells.add(index, point, point)
    split = 0
    for element, (start, end) in zip(bars, ends, strict=True):
        direction = end - start
        length = float(np.linalg.norm(direction))
        if length <= 2.0 * tolerance:
            continue
        near = sorted(
            cells.near(np.minimum(start, end) - tolerance, np.maximum(start, end) + tolerance)
        )
        ids, points = all_ids[near], all_points[near].reshape(-1, 3)
        # Its position t along the bar and its distance to it, for every node near.
        # The ends are kept clear by a *length* (END_CLEARANCE of the tolerance,
        # over the bar's length in t), so the test means the same in millimetres
        # and in metres.
        t = (points - start) @ direction / (length * length)
        closest = start + np.clip(t, 0.0, 1.0)[:, None] * direction
        distance = np.linalg.norm(points - closest, axis=1)
        margin = END_CLEARANCE * tolerance / length
        inside = (distance <= tolerance) & (t > margin) & (t < 1.0 - margin)
        inside &= ~np.isin(ids, element.nodes)
        hits = [(float(t[k]), int(ids[k])) for k in np.flatnonzero(inside)]
        if not hits:
            continue
        chain = _chain(element.nodes[0], element.nodes[1], hits)
        if len(chain) <= 2:
            continue
        state.replace(element, [[chain[i], chain[i + 1]] for i in range(len(chain) - 1)])
        split += 1
    state.notes.append(
        f"{split} bar(s) split at nodes lying on them." if split else "No node lies on a bar."
    )
    return state.plan()


def split_bars_at_crossings(
    project: Project,
    element_ids: set[int] | None = None,
    *,
    tolerance: float = COINCIDENT_TOLERANCE,
    working: _Working | None = None,
) -> MeshPlan:
    """Split crossing bars at the point where they meet.

    Two bars that cross without a node at the crossing are two members passing
    each other: nothing is connected there, which is almost never what was meant.
    Both are split, so the crossing becomes a shared node.
    """
    state = working or _Working(project)
    lookup = {node.id: node for node in state.nodes}
    bars = [
        element
        for element in state.elements
        if element.id not in state.removed
        and _bar_like(element)
        and state.selected(element, element_ids)
    ]
    cuts: dict[int, list[tuple[float, int]]] = defaultdict(list)
    ends = np.array(
        [[_coords(e.nodes[0], lookup), _coords(e.nodes[1], lookup)] for e in bars], dtype=float
    ).reshape(-1, 2, 3)
    low = ends.min(axis=1) - tolerance
    high = ends.max(axis=1) + tolerance
    lengths = np.linalg.norm(ends[:, 1] - ends[:, 0], axis=1)
    cells = _Cells(_cell_size(ends, tolerance))
    for index in range(len(bars)):
        cells.add(index, low[index], high[index])
    for index, first in enumerate(bars):
        # Only the bars whose boxes overlap this one's can cross it.
        found = np.array(sorted(cells.near(low[index], high[index])), dtype=int)
        found = found[found > index]
        overlap = np.all(low[found] <= high[index], axis=1) & np.all(
            high[found] >= low[index], axis=1
        )
        for other in found[overlap]:
            second = bars[int(other)]
            if set(first.nodes) & set(second.nodes):
                continue  # already share a node: they meet at it
            a0, a1 = ends[index]
            b0, b1 = ends[int(other)]
            s, t, distance = _closest_between_segments(a0, a1, b0, b1)
            # The ends are kept clear by a length, as in split_bars_at_nodes.
            clear = END_CLEARANCE * tolerance
            margin_s = clear / lengths[index] if lengths[index] > 0 else 1.0
            margin_t = clear / lengths[int(other)] if lengths[int(other)] > 0 else 1.0
            if distance > tolerance or not (margin_s < s < 1 - margin_s):
                continue
            if not (margin_t < t < 1 - margin_t):
                continue
            point = (a0 + s * (a1 - a0) + b0 + t * (b1 - b0)) / 2.0
            node_id = state.node_at(tuple(point), tolerance)
            cuts[first.id].append((s, node_id))
            cuts[second.id].append((t, node_id))
            lookup = {node.id: node for node in state.nodes}

    for element in bars:
        hits = cuts.get(element.id)
        if not hits:
            continue
        chain = _chain(element.nodes[0], element.nodes[1], hits)
        if len(chain) <= 2:
            continue
        state.replace(element, [[chain[i], chain[i + 1]] for i in range(len(chain) - 1)])
    state.notes.append(
        f"{sum(1 for e in bars if cuts.get(e.id))} bar(s) split at crossings."
        if cuts
        else "No crossing bars."
    )
    return state.plan()


# ──────────────────────────── the whole thing ────────────────────────────
def auto_mesh(
    project: Project,
    element_ids: set[int] | None = None,
    *,
    target_size: float,
    bars: bool = True,
    shells: bool = True,
    at_nodes: bool = True,
    at_crossings: bool = True,
    tolerance: float = COINCIDENT_TOLERANCE,
) -> MeshPlan:
    """Mesh the selection and join it up, in the order the operations depend on.

    Shells first (a bar should be joined to the *meshed* edge, not to the coarse
    one), then the crossings (which may put a node on a bar that is then meshed
    further), then the bars, and finally the nodes lying on them. Every stage
    feeds the next through one working model, so the plan is consistent.
    """
    state = _Working(project)
    if shells:
        mesh_shells(project, element_ids, target_size=target_size, working=state)
    if at_crossings:
        split_bars_at_crossings(project, element_ids, tolerance=tolerance, working=state)
    if bars:
        mesh_bars(project, element_ids, target_size=target_size, working=state)
    if at_nodes:
        split_bars_at_nodes(project, element_ids, tolerance=tolerance, working=state)
    plan = state.plan()
    plan.notes = state.notes
    return plan


#: The pre-run auto-mesh joins what lies within a thousandth of the model's size,
#: the tolerance Edit → Divide Frames at Joints proposes.
AUTO_MESH_TOLERANCE_FACTOR = 1000.0


def auto_mesh_ids(project: Project) -> set[int]:
    """The frames and trusses the pre-run auto-mesh may divide.

    Empty when the project turned it off; otherwise every bar whose own
    ``auto_mesh`` is on.
    """
    if not project.auto_mesh_frames:
        return set()
    return {
        element.id
        for element in project.elements
        if _bar_like(element) and getattr(element, "auto_mesh", True)
    }


def area_objects(project: Project) -> list[Any]:
    """The four-node shells Run meshes: those with a ``mesh_size``."""
    return [
        element
        for element in project.elements
        if _face_like(element) and getattr(element, "mesh_size", None) is not None
    ]


def mesh_areas(project: Project, working: _Working | None = None) -> MeshPlan:
    """Replace every area object by its grid (``core.area_mesh``), shared edges matching."""
    state = working or _Working(project)
    areas = [a for a in area_objects(project) if a.id not in state.removed]
    if not areas:
        return state.plan()
    # A diaphragm's centre-of-mass node that no element touches is not a slab joint.
    state.aside = {d.retained_node for d in project.diaphragms} - {
        n for element in project.elements for n in element.nodes
    }
    coords = {
        node.id: np.asarray(node.coords, dtype=float)
        for node in state.nodes
        if node.id not in state.aside
    }
    grids = plan_area_grids(areas, coords, default_tolerance(project) * AUTO_MESH_TOLERANCE_FACTOR)
    for area in areas:
        xi_lines, eta_lines = grids[area.id]
        p0, p1, p2, p3 = (coords[n] for n in area.nodes)
        m, n = len(xi_lines) - 1, len(eta_lines) - 1
        if m == 1 and n == 1:
            continue
        corners = tuple(area.nodes)
        grid = [
            [
                state.node_at(
                    tuple(
                        (1 - xi) * (1 - eta) * p0
                        + xi * (1 - eta) * p1
                        + xi * eta * p2
                        + (1 - xi) * eta * p3
                    ),
                    on_edge_of=_edge_pair(i, j, m, n, corners=corners),
                )
                for i, xi in enumerate(xi_lines)
            ]
            for j, eta in enumerate(eta_lines)
        ]
        cells = [
            [grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]]
            for j in range(n)
            for i in range(m)
        ]
        state.replace(area.model_copy(update={"mesh_size": None}), cells)
    state.notes.append(f"{len(areas)} area(s) meshed.")
    return state.plan()


def pre_run_auto_mesh(project: Project) -> MeshPlan:
    """What Run divides before it starts: T-junctions and crossings of bars.

    A bar is split at every joint lying inside it (a frame that ends on another
    one) and where two bars cross, so no member that lies on another is left
    unconnected. A bar with ``auto_mesh`` off is never split and is not cut at
    a crossing, although the bars it ends on still get a joint there.
    Nothing is subdivided by length.
    """
    ids = auto_mesh_ids(project)
    if area_objects(project):
        state = _Working(project)
        mesh_areas(project, state)
        tolerance = default_tolerance(project) * AUTO_MESH_TOLERANCE_FACTOR
        if ids:
            split_bars_at_crossings(project, ids, tolerance=tolerance, working=state)
            split_bars_at_nodes(project, ids, tolerance=tolerance, working=state)
        plan = state.plan()
        plan.notes = state.notes
        return plan
    if not ids:
        return MeshPlan()
    return auto_mesh(
        project,
        ids,
        target_size=1.0,
        bars=False,
        shells=False,
        at_nodes=True,
        at_crossings=True,
        tolerance=default_tolerance(project) * AUTO_MESH_TOLERANCE_FACTOR,
    )
