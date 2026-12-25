"""Quadrilateral mesh of a plan outline of any shape, with openings.

:mod:`core.area_mesh` divides a four-node area by its natural coordinates; it
cannot follow an L-shaped slab, a curved edge or a hole. This module can. It
works in plan (two coordinates) and knows nothing of nodes or shells:

1. **Points.** A grid parallel to the outline's longest edge, with a line at
   every edge of the outline, of an opening and of an inner line parallel to
   it, and the gaps between them cut to the cell size. The outline and
   the openings get a point where a grid line crosses them and wherever two
   would be further apart than the cell size. The fixed points (columns, beam
   ends) and the points of the inner lines (beams, walls) are always there. A
   grid point too near one that the grid does not own is left out.
2. **Triangles.** The points are inserted one by one in a triangulation of the
   bounding box, kept Delaunay by flipping edges (Lawson). The segments of the
   outline, the openings and the inner lines are then recovered by flipping
   the edges that cross them (Sloan) and never flipped again. The triangles
   outside the outline or inside an opening are dropped.
3. **Quadrilaterals.** Pairs of triangles are merged, the squarest first, as
   long as the pair is convex and no inner line runs between them. What is
   left are a few triangles next to skew and curved edges. A rectilinear slab
   with rectilinear openings comes out as rectangles only.

The result is deterministic: the same input gives the same mesh in the same
order. No Qt, no OpenSees, no SciPy.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

Point2 = tuple[float, float]
Segment = tuple[Point2, Point2]

#: Largest number of cells a mesh may have: a cell size typed in the wrong unit
#: is refused at once instead of running for minutes.
MAX_CELLS = 40_000
#: A grid point nearer than this share of the cell size to a point or a segment
#: that is not on the grid is left out.
_CLEARANCE = 0.45
#: A pair of triangles whose worst corner is further than this from a right
#: angle stays two triangles.
_WORST_CORNER = 65.0


class PlanMeshError(ValueError):
    """The outline, an opening or the cell size cannot be meshed."""


@dataclass(frozen=True)
class PlanMesh:
    """Points and cells; a cell is three or four point indices, counter-clockwise."""

    points: list[Point2]
    cells: list[tuple[int, ...]]

    @property
    def triangles(self) -> int:
        return sum(1 for cell in self.cells if len(cell) == 3)

    @property
    def quads(self) -> int:
        return len(self.cells) - self.triangles

    @property
    def area(self) -> float:
        return sum(polygon_area([self.points[k] for k in cell]) for cell in self.cells)


# ───────────────────────────── plane geometry ─────────────────────────────
def polygon_area(points: Sequence[Point2]) -> float:
    """Signed area, positive counter-clockwise."""
    x0, y0 = points[0]
    total = 0.0
    for (xa, ya), (xb, yb) in itertools.pairwise(points[1:]):
        total += (xa - x0) * (yb - y0) - (xb - x0) * (ya - y0)
    return 0.5 * total


def _cross(o: Point2, a: Point2, b: Point2) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def point_segment(p: Point2, a: Point2, b: Point2) -> tuple[float, float]:
    """``(distance, t)`` of ``p`` to the segment ``a``-``b``; ``t`` clamped to it."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length_sq = dx * dx + dy * dy
    if length_sq == 0.0:
        return math.dist(p, a), 0.0
    t = min(max(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length_sq, 0.0), 1.0)
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy), t


def contains(polygon: Sequence[Point2], p: Point2) -> bool:
    """Whether ``p`` is inside ``polygon`` (even-odd rule; the edge itself is undefined)."""
    inside = False
    for a, b in _edges(polygon):
        if (a[1] > p[1]) != (b[1] > p[1]):
            x = a[0] + (p[1] - a[1]) / (b[1] - a[1]) * (b[0] - a[0])
            if p[0] < x:
                inside = not inside
    return inside


def _edges(polygon: Sequence[Point2]) -> list[Segment]:
    return [(polygon[k], polygon[(k + 1) % len(polygon)]) for k in range(len(polygon))]


def simplified(points: Sequence[Point2], tolerance: float) -> list[Point2]:
    """The polygon without repeated points and without points in the middle of an edge."""
    out = [(float(x), float(y)) for x, y in points]
    changed = True
    while changed and len(out) >= 3:
        changed = False
        for k in range(len(out)):
            before, here, after = out[k - 1], out[k], out[(k + 1) % len(out)]
            if (
                math.dist(before, here) <= tolerance
                or point_segment(here, before, after)[0] <= tolerance
            ):
                del out[k]
                changed = True
                break
    return out


def _segments_cross(s: Segment, t: Segment, tolerance: float) -> bool:
    """Whether two segments share a point (touching within ``tolerance`` counts)."""
    (a, b), (c, d) = s, t
    if (
        min(
            point_segment(a, c, d)[0],
            point_segment(b, c, d)[0],
            point_segment(c, a, b)[0],
            point_segment(d, a, b)[0],
        )
        <= tolerance
    ):
        return True
    return (_cross(a, b, c) > 0.0) != (_cross(a, b, d) > 0.0) and (_cross(c, d, a) > 0.0) != (
        _cross(c, d, b) > 0.0
    )


def check_plan(
    outline: Sequence[Point2], openings: Sequence[Sequence[Point2]], tolerance: float
) -> tuple[list[Point2], list[list[Point2]]]:
    """The outline and the openings, simplified and counter-clockwise, or raise."""

    def polygon(points: Sequence[Point2], what: str) -> list[Point2]:
        if any(not math.isfinite(v) for p in points for v in p):
            raise PlanMeshError(f"{what} has a coordinate that is not a number.")
        out = simplified(points, tolerance)
        if len(out) < 3:
            raise PlanMeshError(f"{what} needs three points that are not in line.")
        edges = _edges(out)
        for i, first in enumerate(edges):
            for j in range(i + 2, len(edges)):
                if i == 0 and j == len(edges) - 1:
                    continue  # neighbours around the corner
                if _segments_cross(first, edges[j], tolerance):
                    raise PlanMeshError(f"{what} crosses or touches itself.")
        return out if polygon_area(out) > 0.0 else out[::-1]

    outer = polygon(outline, "The outline")
    holes = [polygon(hole, f"Opening {k}") for k, hole in enumerate(openings, start=1)]
    rings = [outer, *holes]
    names = ["the edge of the slab", *(f"opening {k}" for k in range(1, len(holes) + 1))]
    for i, hole in enumerate(holes, start=1):
        for j in range(i):
            if any(
                _segments_cross(s, t, tolerance) for s in _edges(hole) for t in _edges(rings[j])
            ):
                raise PlanMeshError(
                    f"Opening {i} touches {names[j]}. "
                    + (
                        "Draw it as a notch of the outline instead."
                        if j == 0
                        else "Join the two into one opening."
                    )
                )
        if not contains(outer, hole[0]):
            raise PlanMeshError(f"Opening {i} is outside the slab.")
        for j in range(1, i):
            if contains(rings[j], hole[0]) or contains(hole, rings[j][0]):
                raise PlanMeshError(f"Opening {i} and opening {j} are one inside the other.")
    return outer, holes


# ───────────────────────────── triangulation ─────────────────────────────
@dataclass
class _Triangulation:
    """Triangles over a list of points, with the triangle on each directed edge."""

    points: list[Point2]
    eps: float
    """Twice the area under which three points are in line, per unit length."""
    triangles: dict[int, tuple[int, int, int]] = field(default_factory=dict)
    edge: dict[tuple[int, int], int] = field(default_factory=dict)
    locked: set[tuple[int, int]] = field(default_factory=set)
    last: int = 0
    _next: int = 0

    def add(self, a: int, b: int, c: int) -> int:
        key = self._next
        self._next += 1
        self.triangles[key] = (a, b, c)
        self.edge[a, b] = self.edge[b, c] = self.edge[c, a] = key
        self.last = key
        return key

    def drop(self, key: int) -> None:
        a, b, c = self.triangles.pop(key)
        for pair in ((a, b), (b, c), (c, a)):
            if self.edge.get(pair) == key:
                del self.edge[pair]

    def opposite(self, a: int, b: int) -> int | None:
        """The third corner of the triangle on the directed edge ``a``-``b``."""
        key = self.edge.get((a, b))
        if key is None:
            return None
        return next(k for k in self.triangles[key] if k != a and k != b)

    def _side(self, a: int, b: int, p: Point2) -> float:
        """Distance of ``p`` from the line ``a``-``b``, positive on its left."""
        pa, pb = self.points[a], self.points[b]
        return _cross(pa, pb, p) / math.dist(pa, pb)

    def locate(self, p: Point2) -> int:
        """The triangle that holds ``p`` (the triangulated region is convex)."""
        key = self.last
        for _ in range(4 * len(self.triangles) + 10):
            a, b, c = self.triangles[key]
            worst, across = -self.eps, None
            for pair in ((a, b), (b, c), (c, a)):
                side = self._side(*pair, p)
                if side < worst:
                    worst, across = side, pair
            if across is None:
                return key
            following = self.edge.get((across[1], across[0]))
            if following is None:
                break
            key = following
        raise PlanMeshError("The mesh could not be built: try another cell size.")

    def insert(self, index: int) -> None:
        p = self.points[index]
        key = self.locate(p)
        a, b, c = self.triangles[key]
        on = next(
            (pair for pair in ((a, b), (b, c), (c, a)) if self._side(*pair, p) <= self.eps),
            None,
        )
        if on is None:
            self.drop(key)
            for pair in ((a, b), (b, c), (c, a)):
                self.add(*pair, index)
            self._legalise([(a, b), (b, c), (c, a)], index)
            return
        u, v = on
        w = next(k for k in (a, b, c) if k not in on)
        other = self.opposite(v, u)
        self.drop(key)
        self.add(v, w, index)
        self.add(w, u, index)
        outer = [(v, w), (w, u)]
        if other is not None:
            self.drop(self.edge[v, u])
            self.add(u, other, index)
            self.add(other, v, index)
            outer += [(u, other), (other, v)]
        self._legalise(outer, index)

    def _in_circle(self, a: int, b: int, c: int, d: int) -> bool:
        """Whether ``d`` is strictly inside the circle through ``a``, ``b``, ``c``."""
        px, py = self.points[d]
        m = [(self.points[k][0] - px, self.points[k][1] - py) for k in (a, b, c)]
        s = [x * x + y * y for x, y in m]
        value = (
            s[0] * (m[1][0] * m[2][1] - m[2][0] * m[1][1])
            - s[1] * (m[0][0] * m[2][1] - m[2][0] * m[0][1])
            + s[2] * (m[0][0] * m[1][1] - m[1][0] * m[0][1])
        )
        return value > 1e-10 * max(s) ** 2

    def convex(self, a: int, b: int, c: int, d: int) -> bool:
        """Whether ``a``-``b`` can be flipped to ``c``-``d`` (``c`` left, ``d`` right of it)."""
        corners = [a, d, b, c]
        return all(
            self._side(corners[k - 1], corners[k], self.points[corners[(k + 1) % 4]]) > self.eps
            for k in range(4)
        )

    def flip(self, a: int, b: int) -> tuple[int, int]:
        c, d = self.opposite(a, b), self.opposite(b, a)
        assert c is not None and d is not None
        self.drop(self.edge[a, b])
        self.drop(self.edge[b, a])
        self.add(c, d, b)
        self.add(d, c, a)
        return c, d

    def _wants_flip(self, a: int, b: int) -> bool:
        if (min(a, b), max(a, b)) in self.locked:
            return False
        c, d = self.opposite(a, b), self.opposite(b, a)
        if c is None or d is None:
            return False
        return self._in_circle(a, b, c, d) and self.convex(a, b, c, d)

    def _legalise(self, edges: list[tuple[int, int]], index: int) -> None:
        stack = list(edges)
        budget = 200 * (len(stack) + 10)
        while stack and budget:
            budget -= 1
            a, b = stack.pop()
            if self.opposite(a, b) != index or not self._wants_flip(a, b):
                continue
            d = self.opposite(b, a)
            assert d is not None
            self.flip(a, b)
            stack += [(a, d), (d, b)]

    def recover(self, a: int, b: int) -> None:
        """Make ``a``-``b`` an edge, by flipping what crosses it, and lock it."""
        pa, pb = self.points[a], self.points[b]
        crossing = [] if (a, b) in self.edge or (b, a) in self.edge else self._crossing(a, b)
        budget = 50 * (len(crossing) + 5)
        while crossing:
            budget -= 1
            if budget < 0:
                raise PlanMeshError("The mesh could not follow an edge: try another cell size.")
            u, v = crossing.pop(0)
            c, d = self.opposite(u, v), self.opposite(v, u)
            assert c is not None and d is not None
            if (min(u, v), max(u, v)) in self.locked:
                raise PlanMeshError("Two inner lines cross where they have no common joint.")
            if not self.convex(u, v, c, d):
                crossing.append((u, v))
                continue
            self.flip(u, v)
            if {c, d} & {a, b}:
                continue
            if (_cross(pa, pb, self.points[c]) > 0.0) != (_cross(pa, pb, self.points[d]) > 0.0):
                crossing.append((c, d))
        self.locked.add((min(a, b), max(a, b)))

    def _crossing(self, a: int, b: int) -> list[tuple[int, int]]:
        """The edges the segment ``a``-``b`` cuts, from ``a`` on."""
        pa, pb = self.points[a], self.points[b]

        def left(k: int) -> bool:
            return _cross(pa, pb, self.points[k]) > 0.0

        for u, v, w in self.triangles.values():
            if a not in (u, v, w):
                continue
            p, q = {u: (v, w), v: (w, u), w: (u, v)}[a]
            # a, p, q counter-clockwise: b is seen between p (right) and q (left).
            if (
                not left(p)
                and left(q)
                and _cross(pa, self.points[p], pb) >= 0.0
                and _cross(pa, self.points[q], pb) <= 0.0
            ):
                out = [(p, q)]
                while True:
                    beyond = self.opposite(out[-1][1], out[-1][0])
                    if beyond is None:
                        raise PlanMeshError("The mesh could not follow an edge of the slab.")
                    if beyond == b:
                        return out
                    r, s = out[-1]
                    out.append((r, beyond) if left(beyond) else (beyond, s))
        raise PlanMeshError("The mesh could not follow an edge of the slab.")

    def refine(self) -> None:
        """Lawson's flips over the whole mesh, the recovered segments kept."""
        for _ in range(20):
            changed = False
            for a, b in list(self.edge):
                if a < b and (a, b) in self.edge and self._wants_flip(a, b):
                    self.flip(a, b)
                    changed = True
            if not changed:
                return


# ───────────────────────────── points ─────────────────────────────
class _Points:
    """The mesh's points; asking for one that exists returns it."""

    def __init__(self, tolerance: float) -> None:
        self.items: list[Point2] = []
        self._step = 4.0 * tolerance
        self._tolerance = tolerance
        self._cells: dict[tuple[int, int], list[int]] = {}

    def at(self, p: Point2) -> int:
        i, j = math.floor(p[0] / self._step), math.floor(p[1] / self._step)
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                for k in self._cells.get((i + di, j + dj), ()):
                    if math.dist(self.items[k], p) <= self._tolerance:
                        return k
        self.items.append((float(p[0]), float(p[1])))
        self._cells.setdefault((i, j), []).append(len(self.items) - 1)
        return len(self.items) - 1


def _stations(values: list[float], size: float, tolerance: float) -> list[float]:
    """Sorted values with every gap cut into equal pieces no longer than ``size``."""
    lines: list[float] = []
    for value in sorted(values):
        if not lines or value - lines[-1] > tolerance:
            lines.append(value)
    out = lines[:1]
    for low, high in itertools.pairwise(lines):
        pieces = max(1, math.ceil((high - low) / size - 1e-9))
        out += [low + (high - low) * k / pieces for k in range(1, pieces)] + [high]
    return out


def _divide(
    segment: Segment,
    xs: list[float],
    ys: list[float],
    fixed: list[Point2],
    size: float,
    tolerance: float,
) -> list[Point2]:
    """Points along ``segment``: its ends, the fixed points on it and the mesh's own."""
    a, b = segment
    length = math.dist(a, b)
    must = [0.0, 1.0]
    for p in fixed:
        distance, t = point_segment(p, a, b)
        if distance <= tolerance and tolerance < t * length < length - tolerance:
            must.append(t)
    dx, dy = b[0] - a[0], b[1] - a[1]
    stations = sorted(set(must))
    if abs(dy) <= tolerance or abs(dx) <= tolerance:  # along the grid: where the lines cross it
        lines, start, run = (xs, a[0], dx) if abs(dy) <= tolerance else (ys, a[1], dy)
        off_grid = [all(abs(start + t * run - v) > tolerance for v in lines) for t in must]
        for line in lines:
            t = (line - start) / run
            # A crossing next to a fixed point off the grid would leave a sliver.
            clear = [_CLEARANCE * size if off else tolerance for off in off_grid]
            if 0.0 < t < 1.0 and all(
                abs(t - s) * length > c for s, c in zip(must, clear, strict=True)
            ):
                stations.append(t)
        stations.sort()
    out = [stations[0]]
    for low, high in itertools.pairwise(stations):
        pieces = max(1, math.ceil((high - low) * length / size - 1e-6))
        out += [low + (high - low) * k / pieces for k in range(1, pieces)] + [high]
    return [
        (a[0] + t * dx, a[1] + t * dy) if 0.0 < t < 1.0 else (a if t == 0.0 else b) for t in out
    ]


class _Near:
    """The segments and points the grid does not own, in cells, to clear them quickly."""

    def __init__(self, size: float) -> None:
        self._size = size
        self._cells: dict[tuple[int, int], list[Segment]] = {}

    def _cell(self, p: Point2) -> tuple[int, int]:
        return math.floor(p[0] / self._size), math.floor(p[1] / self._size)

    def add(self, a: Point2, b: Point2) -> None:
        (i0, j0), (i1, j1) = self._cell(a), self._cell(b)
        for i in range(min(i0, i1), max(i0, i1) + 1):
            for j in range(min(j0, j1), max(j0, j1) + 1):
                self._cells.setdefault((i, j), []).append((a, b))

    def distance(self, p: Point2) -> float:
        i, j = self._cell(p)
        found = [
            point_segment(p, a, b)[0]
            for di in (-1, 0, 1)
            for dj in (-1, 0, 1)
            for a, b in self._cells.get((i + di, j + dj), ())
        ]
        return min(found, default=math.inf)


# ───────────────────────────── cells ─────────────────────────────
def _angles(corners: Sequence[Point2]) -> list[float]:
    out = []
    n = len(corners)
    for k in range(n):
        here = corners[k]
        u = (corners[(k + 1) % n][0] - here[0], corners[(k + 1) % n][1] - here[1])
        v = (corners[k - 1][0] - here[0], corners[k - 1][1] - here[1])
        turn = math.degrees(math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1]))
        out.append(turn if turn >= 0.0 else turn + 360.0)
    return out


def _merge(mesh: _Triangulation, keys: list[int]) -> list[tuple[int, ...]]:
    """Quadrilaterals out of pairs of triangles, the squarest first; the rest as they are."""
    inside = set(keys)
    pairs: list[tuple[float, int, int, tuple[int, ...]]] = []
    for key in keys:
        a, b, c = mesh.triangles[key]
        for u, v, w in ((a, b, c), (b, c, a), (c, a, b)):
            if u > v or (u, v) in mesh.locked:
                continue
            other = mesh.edge.get((v, u))
            if other not in inside or other is None:
                continue
            x = mesh.opposite(v, u)
            assert x is not None
            quad: tuple[int, ...] = (u, x, v, w)
            worst = max(abs(angle - 90.0) for angle in _angles([mesh.points[k] for k in quad]))
            if worst <= _WORST_CORNER:
                pairs.append((round(worst, 6), key, other, quad))
    pairs.sort()
    merged: dict[int, tuple[int, ...]] = {}
    for _worst, first, second, quad in pairs:
        if first in merged or second in merged:
            continue
        merged[first], merged[second] = quad, ()
    cells: list[tuple[int, ...]] = [merged.get(key, mesh.triangles[key]) for key in keys]
    return [cell for cell in cells if cell]


def mesh_plan(
    outline: Sequence[Point2],
    openings: Sequence[Sequence[Point2]] = (),
    *,
    size: float,
    fixed: Sequence[Point2] = (),
    lines: Sequence[Segment] = (),
    whole_lines: Sequence[Segment] = (),
    tolerance: float | None = None,
) -> PlanMesh:
    """Mesh ``outline`` without its ``openings`` into cells no larger than about ``size``.

    ``fixed`` points get a mesh point; ``lines`` (beams, walls) are followed by
    cell edges and divided like the outline; ``whole_lines`` are followed too
    but get no new point between their ends (the edge of a shell that stays as
    it is). Points and lines outside the slab are ignored; a line that leaves
    the slab is followed as far as it is inside.
    """
    if not (math.isfinite(size) and size > 0.0):
        raise PlanMeshError("The cell size must be positive.")
    spread = (
        max((max(p[k] for p in outline) - min(p[k] for p in outline) for k in (0, 1)), default=0.0)
        if len(outline)
        else 0.0
    )
    tol = tolerance if tolerance is not None else max(1e-6 * spread, 1e-12)
    outer, holes = check_plan(outline, openings, tol)
    net = polygon_area(outer) - sum(polygon_area(hole) for hole in holes)
    if net / size**2 > MAX_CELLS:
        raise PlanMeshError(
            f"The mesh would have about {net / size**2:.0f} cells: use a larger cell size."
        )

    # The grid runs along the longest edge of the outline.
    a, b = max(_edges(outer), key=lambda s: round(math.dist(*s) / tol))
    angle = math.atan2(b[1] - a[1], b[0] - a[0]) % (math.pi / 2.0)
    if min(angle, math.pi / 2.0 - angle) < 1e-9:
        angle = 0.0
    cos, sin = math.cos(angle), math.sin(angle)

    def turned(p: Point2) -> Point2:
        return p[0] * cos + p[1] * sin, -p[0] * sin + p[1] * cos

    def back(p: Point2) -> Point2:
        return p[0] * cos - p[1] * sin, p[0] * sin + p[1] * cos

    outer = [turned(p) for p in outer]
    holes = [[turned(p) for p in hole] for hole in holes]
    rings = [outer, *holes]
    ring_edges = [edge for ring in rings for edge in _edges(ring)]

    def on_slab(p: Point2) -> bool:
        if any(point_segment(p, *edge)[0] <= tol for edge in ring_edges):
            return True
        return contains(outer, p) and not any(contains(hole, p) for hole in holes)

    inner = [_clip_line((turned(p), turned(q)), ring_edges, on_slab, tol) for p, q in lines]
    pieces = [piece for part in inner for piece in part]
    whole = [
        (p, q)
        for p, q in ((turned(p), turned(q)) for p, q in whole_lines)
        if on_slab(p) and on_slab(q) and on_slab(((p[0] + q[0]) / 2.0, (p[1] + q[1]) / 2.0))
    ]
    pins = [p for p in map(turned, fixed) if on_slab(p)]
    pins += [p for segment in (*pieces, *whole) for p in segment]
    pins += _intersections([*pieces, *whole], tol)
    corners = [p for ring in rings for p in ring]

    # Grid lines: every edge parallel to the grid, then the fixed points where
    # they do not land next to a line that is already there.
    def grid_lines(axis: int) -> list[float]:
        values = [min(p[axis] for p in outer), max(p[axis] for p in outer)]
        values += [
            s[0][axis]
            for s in (*ring_edges, *pieces, *whole)
            if abs(s[0][axis] - s[1][axis]) <= tol
        ]
        for value in sorted({p[axis] for p in pins}):
            if all(abs(value - v) > _CLEARANCE * size for v in values):
                values.append(value)
        return _stations(values, size, tol)

    xs, ys = grid_lines(0), grid_lines(1)

    points = _Points(tol)
    segments: dict[tuple[int, int], None] = {}
    near = _Near(size)

    def on_grid(p: Point2) -> bool:
        return any(abs(p[0] - x) <= tol for x in xs) and any(abs(p[1] - y) <= tol for y in ys)

    unsplit = [frozenset((points.at(p), points.at(q))) for p, q in whole]
    for segment in (*ring_edges, *pieces, *whole):
        cuts = _divide(segment, xs, ys, [*pins, *corners], size, tol)
        ids = [points.at(p) for p in cuts]
        # The edge of a shell that stays has no joint between its corners.
        ids = _without_inner(ids, unsplit)
        flat = any(abs(segment[0][k] - segment[1][k]) <= tol for k in (0, 1))
        for i, j in itertools.pairwise(ids):
            if i != j:
                segments[min(i, j), max(i, j)] = None
                if not flat:
                    near.add(points.items[i], points.items[j])
        for i in ids:
            if not on_grid(points.items[i]):
                near.add(points.items[i], points.items[i])
    used = {k for pair in segments for k in pair}
    for p in pins:
        k = points.at(p)
        used.add(k)
        if not on_grid(points.items[k]):
            near.add(points.items[k], points.items[k])
    along = _Near(size)
    for i, j in segments:
        along.add(points.items[i], points.items[j])
    for y in ys:
        for x in xs:
            p = (x, y)
            if along.distance(p) <= tol:
                continue  # on an edge or an inner line, which has its own points
            if near.distance(p) >= _CLEARANCE * size and on_slab(p):
                used.add(points.at(p))
    return _cells(points, sorted(used), list(segments), outer, holes, size, tol, back)


def _without_inner(ids: list[int], unsplit: list[frozenset[int]]) -> list[int]:
    """``ids`` along a line without the points between the ends of an unsplit edge."""
    out = list(ids)
    for pair in unsplit:
        where = sorted(out.index(k) for k in pair if k in out)
        if len(where) == 2 and where[1] - where[0] > 1:
            del out[where[0] + 1 : where[1]]
    return out


def _clip_line(
    line: Segment, ring_edges: list[Segment], on_slab: Callable[[Point2], bool], tolerance: float
) -> list[Segment]:
    """The parts of ``line`` that lie on the slab."""
    a, b = line
    length = math.dist(a, b)
    if length <= tolerance:
        return []
    cuts = {0.0, 1.0}
    for c, d in ring_edges:
        for p in (c, d):
            distance, t = point_segment(p, a, b)
            if distance <= tolerance:
                cuts.add(t)
        den = (b[0] - a[0]) * (d[1] - c[1]) - (b[1] - a[1]) * (d[0] - c[0])
        if abs(den) > 1e-12 * length * math.dist(c, d):
            t = ((c[0] - a[0]) * (d[1] - c[1]) - (c[1] - a[1]) * (d[0] - c[0])) / den
            s = ((c[0] - a[0]) * (b[1] - a[1]) - (c[1] - a[1]) * (b[0] - a[0])) / den
            if 0.0 < t < 1.0 and -1e-9 <= s <= 1.0 + 1e-9:
                cuts.add(t)

    def at(t: float) -> Point2:
        return a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])

    out: list[Segment] = []
    for t0, t1 in itertools.pairwise(sorted(cuts)):
        if (t1 - t0) * length <= tolerance or not on_slab(at((t0 + t1) / 2.0)):
            continue
        if out and math.dist(out[-1][1], at(t0)) <= tolerance:
            out[-1] = (out[-1][0], at(t1))
        else:
            out.append((at(t0), at(t1)))
    return out


def _intersections(lines: list[Segment], tolerance: float) -> list[Point2]:
    """Where two inner lines cross: both need a point there."""
    out = []
    for (a, b), (c, d) in itertools.combinations(lines, 2):
        den = (b[0] - a[0]) * (d[1] - c[1]) - (b[1] - a[1]) * (d[0] - c[0])
        if abs(den) <= 1e-12 * math.dist(a, b) * math.dist(c, d):
            continue
        t = ((c[0] - a[0]) * (d[1] - c[1]) - (c[1] - a[1]) * (d[0] - c[0])) / den
        s = ((c[0] - a[0]) * (b[1] - a[1]) - (c[1] - a[1]) * (b[0] - a[0])) / den
        if 0.0 < t < 1.0 and 0.0 < s < 1.0:
            p = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
            if min(math.dist(p, q) for q in (a, b, c, d)) > tolerance:
                out.append(p)
    return out


def _cells(
    points: _Points,
    used: list[int],
    segments: list[tuple[int, int]],
    outer: list[Point2],
    holes: list[list[Point2]],
    size: float,
    tolerance: float,
    back: Callable[[Point2], Point2],
) -> PlanMesh:
    """Triangulate, keep what is on the slab, merge into quadrilaterals."""
    low = [min(p[k] for p in outer) - 2.0 * size for k in (0, 1)]
    high = [max(p[k] for p in outer) + 2.0 * size for k in (0, 1)]
    count = len(points.items)
    box = [(low[0], low[1]), (high[0], low[1]), (high[0], high[1]), (low[0], high[1])]
    mesh = _Triangulation([*points.items, *box], eps=0.25 * tolerance)
    mesh.add(count, count + 1, count + 2)
    mesh.add(count, count + 2, count + 3)
    for k in used:
        mesh.insert(k)
    for i, j in segments:
        mesh.recover(i, j)
    mesh.refine()
    keep = []
    for key, corners in mesh.triangles.items():
        if max(corners) >= count:
            continue
        centre = (
            sum(points.items[k][0] for k in corners) / 3.0,
            sum(points.items[k][1] for k in corners) / 3.0,
        )
        if contains(outer, centre) and not any(contains(hole, centre) for hole in holes):
            keep.append(key)

    def order(key: int) -> tuple[float, float]:
        corners = mesh.triangles[key]
        return (
            round(sum(points.items[k][1] for k in corners) / size, 3),
            round(sum(points.items[k][0] for k in corners) / size, 3),
        )

    keep.sort(key=order)
    cells = _merge(mesh, keep)
    number: dict[int, int] = {}
    for cell in cells:
        for k in cell:
            number.setdefault(k, len(number))
    placed = [back(points.items[k]) for k in number]
    return PlanMesh(placed, [tuple(number[k] for k in cell) for cell in cells])


# ───────────────────────────── a mesh's outline ─────────────────────────────
def boundary_loops(cells: Sequence[Sequence[int]]) -> list[list[int]]:
    """The closed loops of edges that only one cell uses, as point ids.

    The cells may be wound either way. Where the boundary touches itself at a
    point (two cells sharing only a corner) the loops are split there.
    """
    uses: dict[frozenset[int], int] = {}
    for cell in cells:
        for k in range(len(cell)):
            pair = frozenset((cell[k], cell[(k + 1) % len(cell)]))
            uses[pair] = uses.get(pair, 0) + 1
    ends: dict[int, list[int]] = {}
    for pair, count in uses.items():
        if count == 1 and len(pair) == 2:
            a, b = sorted(pair)
            ends.setdefault(a, []).append(b)
            ends.setdefault(b, []).append(a)
    loops: list[list[int]] = []
    for start in sorted(ends):
        while ends[start]:
            path = [start]
            here = start
            while True:
                following = ends[here].pop(0)
                ends[following].remove(here)
                if following in path:
                    at = path.index(following)
                    loops.append(path[at:])
                    del path[at + 1 :]
                else:
                    path.append(following)
                here = following
                if len(path) == 1:
                    break
                if not ends[here]:
                    break  # an open chain: not a boundary of cells
            if len(path) > 1:
                break
    return [loop for loop in loops if len(loop) >= 3]


__all__ = [
    "MAX_CELLS",
    "PlanMesh",
    "PlanMeshError",
    "Point2",
    "Segment",
    "boundary_loops",
    "check_plan",
    "contains",
    "mesh_plan",
    "point_segment",
    "polygon_area",
    "simplified",
]
