"""Two-way shear at a column with openings near it, ACI 318-19 22.6.4.3.

An opening closer than ``4h`` to the periphery of a column takes away from the
critical section the part of ``b0`` enclosed by the two straight lines from the
column's centroid tangent to the opening. :mod:`.two_way_shear` gives the
section of a column without openings in closed form; here the same section is a
list of straight sides, cut by those lines, and its properties are the sums over
what is left:

* ``b0`` is the length left;
* the centroid and ``Jc`` follow R8.4.4.2.3 side by side: a side parallel to the
  span of length ``b`` adds ``b d³/12 + d b³/12 + b d (x - xc)²``, a side across
  it ``b d (x - xc)²``. Without openings that is the closed form;
* ``Vu`` acts at the column, no longer at the section's centroid, so it brings
  the extra moment ``Vu e``, ``e`` the distance the openings moved the centroid.

``γv``, ``β`` and ``αs`` stay those of the column without openings. Everything
is in N and mm. No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

from opensees_studio.core.design.two_way_shear import CriticalSection, Position, critical_section

Point2 = tuple[float, float]
Side = tuple[Point2, Point2]

#: 22.6.4.3: an opening further than this many slab thicknesses has no effect.
REACH = 4.0


@dataclass(frozen=True)
class ReducedSection:
    """The critical section for bending along X and along Y, openings taken out."""

    along_x: CriticalSection
    along_y: CriticalSection
    shift_x: float
    """Distance the openings move the centroid along X, mm (signed)."""
    shift_y: float
    lost: float
    """Length of ``b0`` the openings take, mm."""
    sides: tuple[Side, ...]
    """What is left of the section, from the column's centre."""


def _distance_to_column(opening: Sequence[Point2], half_x: float, half_y: float) -> float:
    """Shortest distance between an opening and the column's rectangle."""
    corners = [(half_x, half_y), (-half_x, half_y), (-half_x, -half_y), (half_x, -half_y)]

    def to_segment(p: Point2, a: Point2, b: Point2) -> float:
        dx, dy = b[0] - a[0], b[1] - a[1]
        span = dx * dx + dy * dy
        t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / span if span else 0.0
        t = min(max(t, 0.0), 1.0)
        return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)

    best = math.inf
    for k in range(len(opening)):
        a, b = opening[k - 1], opening[k]
        for j in range(4):
            c, e = corners[j - 1], corners[j]
            best = min(
                best, to_segment(a, c, e), to_segment(b, c, e), to_segment(c, a, b),
                to_segment(e, a, b),
            )  # fmt: skip
    return best


def _shadow(opening: Sequence[Point2]) -> tuple[float, float]:
    """``(start, width)`` of the angle an opening is seen under from the origin."""
    base = math.atan2(
        sum(p[1] for p in opening) / len(opening), sum(p[0] for p in opening) / len(opening)
    )
    offsets = [(math.atan2(y, x) - base + math.pi) % (2.0 * math.pi) - math.pi for x, y in opening]
    return base + min(offsets), max(offsets) - min(offsets)


def _cut(side: Side, start: float, width: float) -> list[Side]:
    """What is left of ``side`` outside the angle ``start`` to ``start + width``."""
    (ax, ay), (bx, by) = side
    dx, dy = bx - ax, by - ay
    stations = {0.0, 1.0}
    for angle in (start, start + width):
        c, s = math.cos(angle), math.sin(angle)
        den = dx * s - dy * c
        if abs(den) < 1e-12 * math.hypot(dx, dy):
            continue
        t = (ay * c - ax * s) / den
        if 0.0 < t < 1.0 and (ax + t * dx) * c + (ay + t * dy) * s > 0.0:
            stations.add(t)
    ordered = sorted(stations)
    out: list[Side] = []
    for t0, t1 in itertools.pairwise(ordered):
        middle = (t0 + t1) / 2.0
        angle = math.atan2(ay + middle * dy, ax + middle * dx)
        if (angle - start) % (2.0 * math.pi) < width:
            continue
        out.append(((ax + t0 * dx, ay + t0 * dy), (ax + t1 * dx, ay + t1 * dy)))
    return out


def _properties(sides: Sequence[Side], d: float, axis: int) -> tuple[float, float, float]:
    """``(b0, centroid, Jc)`` for bending along ``axis`` (0 along X, 1 along Y)."""
    lengths = [math.dist(a, b) for a, b in sides]
    middles = [(a[axis] + b[axis]) / 2.0 for a, b in sides]
    b0 = sum(lengths)
    centroid = sum(b * m for b, m in zip(lengths, middles, strict=True)) / b0
    jc = 0.0
    for (a, b), length, middle in zip(sides, lengths, middles, strict=True):
        jc += length * d * (middle - centroid) ** 2
        if abs(a[axis] - b[axis]) > 0.5 * length:  # parallel to the span
            jc += length * d**3 / 12.0 + d * length**3 / 12.0
    return b0, centroid, jc


def section_with_openings(
    c_x: float,
    c_y: float,
    d: float,
    h: float,
    openings: Sequence[Sequence[Point2]],
    *,
    position_x: Position = "interior",
    position_y: Position = "interior",
    free_x: int = 1,
    free_y: int = 1,
) -> ReducedSection | None:
    """The critical section of a ``c_x`` by ``c_y`` column less what ``openings`` take.

    ``openings`` are polygons measured from the column's centre. ``position_x``
    and ``position_y`` are the column's position for bending along X and along Y
    (as :func:`.two_way_shear.critical_section` takes them); ``free_x`` and
    ``free_y`` (+1 or -1) the side of the free edge, where there is one.
    None when no opening is within ``4h`` or they take nothing.
    """
    near = [
        o
        for o in openings
        if len(o) >= 3 and _distance_to_column(o, c_x / 2.0, c_y / 2.0) < REACH * h
    ]
    if not near:
        return None
    full_x = critical_section(c_x, c_y, d, position_x)
    full_y = critical_section(c_y, c_x, d, position_y)
    edge_x = position_x in ("edge", "corner")
    edge_y = position_y in ("edge", "corner")
    # The section runs to the slab's edge, the outer face of the column.
    x0, x1 = -(c_x + d) / 2.0, (c_x + d) / 2.0
    y0, y1 = -(c_y + d) / 2.0, (c_y + d) / 2.0
    if edge_x:
        x0, x1 = (x0, c_x / 2.0) if free_x > 0 else (-c_x / 2.0, x1)
    if edge_y:
        y0, y1 = (y0, c_y / 2.0) if free_y > 0 else (-c_y / 2.0, y1)
    sides: list[Side] = []
    if not (edge_y and free_y < 0):
        sides.append(((x0, y0), (x1, y0)))
    if not (edge_x and free_x > 0):
        sides.append(((x1, y0), (x1, y1)))
    if not (edge_y and free_y > 0):
        sides.append(((x1, y1), (x0, y1)))
    if not (edge_x and free_x < 0):
        sides.append(((x0, y1), (x0, y0)))

    left = sides
    for opening in near:
        start, width = _shadow(opening)
        left = [piece for side in left for piece in _cut(side, start, width)]
    lost = sum(math.dist(*s) for s in sides) - sum(math.dist(*s) for s in left)
    if lost <= 1e-9 * full_x.b0:
        return None
    if not left:
        raise ValueError("The openings leave nothing of the critical section around the column.")

    out = []
    shifts = []
    for axis, full, edge, free in (
        (0, full_x, edge_x, free_x),
        (1, full_y, edge_y, free_y),
    ):
        b0, centroid, jc = _properties(left, d, axis)
        _b0, before, _jc = _properties(sides, d, axis)
        ends = [p[axis] for side in left for p in side]
        if edge:  # the moment bends towards the free edge: the inner face governs
            far = centroid - min(ends) if free > 0 else max(ends) - centroid
        else:
            far = max(max(ends) - centroid, centroid - min(ends))
        out.append(replace(full, b0=b0, c_ab=far, jc=jc))
        shifts.append(centroid - before)
    return ReducedSection(out[0], out[1], shifts[0], shifts[1], lost, tuple(left))


__all__ = ["REACH", "ReducedSection", "section_with_openings"]
