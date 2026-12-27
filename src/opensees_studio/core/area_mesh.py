"""Auto-mesh of area objects before Run: shells with a ``mesh_size``.

A four-node shell whose ``mesh_size`` is set is an *area object*: Run replaces
it by a grid of shells no larger than that size (``core.mesh.pre_run_auto_mesh``),
the way SAP2000 meshes its areas, and then splits the frames at the grid's
joints so that a beam lying on the slab shares its nodes.

The grid is structured in each area's natural coordinates ``(ξ, η)`` and it
respects what touches the area:

- every model joint that lies on the area (a beam's end on the slab edge, a
  column under the slab) becomes a grid line in ``ξ`` and ``η``, so the grid
  has a node there;
- two areas that share an edge get the same stations along it. The stations
  of opposite edges of an area are tied (they are the same ``ξ`` lines), so the
  ties propagate across a whole floor: every area of a strip ends up with the
  same lines and the meshes match without constraints. The largest number of
  divisions any area of a strip asks for is used for the whole strip.

An area next to a shell that is *not* meshed keeps that shell's edge nodes only
if they fall on a grid line; otherwise their edges do not match, which the
notes say. No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
import math
from typing import Any

import numpy as np

#: Two stations closer than this fraction of an edge are one station.
STATION_TOLERANCE = 1e-6


def natural_coordinates(
    point: np.ndarray, corners: list[np.ndarray], tolerance: float
) -> tuple[float, float] | None:
    """``(ξ, η)`` in [0, 1]² of ``point`` on the bilinear face, or None off the face."""
    p0, p1, p2, p3 = corners
    xi, eta = 0.5, 0.5
    for _ in range(30):
        position = (
            (1 - xi) * (1 - eta) * p0 + xi * (1 - eta) * p1 + xi * eta * p2 + (1 - xi) * eta * p3
        )
        d_xi = (1 - eta) * (p1 - p0) + eta * (p2 - p3)
        d_eta = (1 - xi) * (p3 - p0) + xi * (p2 - p1)
        jacobian = np.column_stack([d_xi, d_eta])
        step, *_ = np.linalg.lstsq(jacobian, point - position, rcond=None)
        xi += float(step[0])
        eta += float(step[1])
        if abs(step[0]) < 1e-12 and abs(step[1]) < 1e-12:
            break
    position = (1 - xi) * (1 - eta) * p0 + xi * (1 - eta) * p1 + xi * eta * p2 + (1 - xi) * eta * p3
    if float(np.linalg.norm(position - point)) > tolerance:
        return None
    eps = STATION_TOLERANCE
    if not (-eps <= xi <= 1 + eps and -eps <= eta <= 1 + eps):
        return None
    return min(max(xi, 0.0), 1.0), min(max(eta, 0.0), 1.0)


class _Ties:
    """Union-find over ``(area id, direction)`` with the orientation of each member."""

    def __init__(self) -> None:
        self.parent: dict[tuple[int, int], tuple[int, int]] = {}
        self.flip: dict[tuple[int, int], bool] = {}

    def find(self, item: tuple[int, int]) -> tuple[tuple[int, int], bool]:
        """The class root and whether ``item`` runs against it."""
        self.parent.setdefault(item, item)
        self.flip.setdefault(item, False)
        flipped = False
        node = item
        while self.parent[node] != node:
            flipped ^= self.flip[node]
            node = self.parent[node]
        return node, flipped

    def union(self, a: tuple[int, int], b: tuple[int, int], opposite: bool) -> None:
        root_a, flip_a = self.find(a)
        root_b, flip_b = self.find(b)
        if root_a == root_b:
            return
        self.parent[root_b] = root_a
        self.flip[root_b] = flip_a ^ flip_b ^ opposite


def _edges(nodes: tuple[int, ...]) -> list[tuple[int, int, int]]:
    """``(direction, start, end)`` of the four edges, each running along +ξ or +η."""
    c0, c1, c2, c3 = nodes
    return [(0, c0, c1), (0, c3, c2), (1, c0, c3), (1, c1, c2)]


def _refine(stations: set[float], divisions: int) -> list[float]:
    """Sorted stations with every gap cut into pieces no longer than ``1 / divisions``."""
    ordered = sorted({0.0, 1.0, *stations})
    merged: list[float] = []
    for value in ordered:
        if not merged or value - merged[-1] > STATION_TOLERANCE:
            merged.append(value)
    merged[-1] = 1.0
    out = [0.0]
    for start, end in itertools.pairwise(merged):
        pieces = max(1, math.ceil((end - start) * divisions - 1e-9))
        out += [start + (end - start) * k / pieces for k in range(1, pieces + 1)]
    return out


def plan_area_grids(
    areas: list[Any], coords: dict[int, np.ndarray], tolerance: float
) -> dict[int, tuple[list[float], list[float]]]:
    """The ``ξ`` and ``η`` stations of each area (by element id).

    ``areas`` are the shells to mesh (``mesh_size`` set); ``coords`` every
    joint of the model, whose points on an area become grid lines.
    """
    ties = _Ties()
    by_edge: dict[frozenset[int], list[tuple[int, int, int, int]]] = {}
    wanted: dict[tuple[int, int], set[float]] = {}
    divisions: dict[tuple[int, int], int] = {}
    points = list(coords.items())
    for area in areas:
        corners = [coords[n] for n in area.nodes]
        p0, p1, p2, p3 = corners
        across = 0.5 * (float(np.linalg.norm(p1 - p0)) + float(np.linalg.norm(p2 - p3)))
        down = 0.5 * (float(np.linalg.norm(p3 - p0)) + float(np.linalg.norm(p2 - p1)))
        size = float(area.mesh_size)
        divisions[(area.id, 0)] = max(1, math.ceil(across / size - 1e-9))
        divisions[(area.id, 1)] = max(1, math.ceil(down / size - 1e-9))
        ties.find((area.id, 0))
        ties.find((area.id, 1))
        lo = np.min(corners, axis=0) - tolerance
        hi = np.max(corners, axis=0) + tolerance
        xi_set: set[float] = set()
        eta_set: set[float] = set()
        for node_id, point in points:
            if node_id in area.nodes or np.any(point < lo) or np.any(point > hi):
                continue
            found = natural_coordinates(point, corners, tolerance)
            if found is not None:
                xi_set.add(found[0])
                eta_set.add(found[1])
        wanted[(area.id, 0)] = xi_set
        wanted[(area.id, 1)] = eta_set
        for direction, start, end in _edges(tuple(area.nodes)):
            by_edge.setdefault(frozenset((start, end)), []).append((area.id, direction, start, end))
    for users in by_edge.values():
        first = users[0]
        for other in users[1:]:
            ties.union((first[0], first[1]), (other[0], other[1]), first[2] != other[2])
    classes: dict[tuple[int, int], tuple[set[float], int]] = {}
    for item, stations in wanted.items():
        root, flipped = ties.find(item)
        held, count = classes.get(root, (set(), 1))
        held |= {1.0 - s if flipped else s for s in stations}
        classes[root] = (held, max(count, divisions[item]))
    refined = {root: _refine(held, count) for root, (held, count) in classes.items()}
    out: dict[int, tuple[list[float], list[float]]] = {}
    for area in areas:
        lines: list[list[float]] = []
        for direction in (0, 1):
            root, flipped = ties.find((area.id, direction))
            grid = refined[root]
            lines.append([1.0 - s for s in reversed(grid)] if flipped else list(grid))
        out[area.id] = (lines[0], lines[1])
    return out


__all__ = ["natural_coordinates", "plan_area_grids"]
