"""The concrete of a fibre section as its real shape, for the ACI 318 stress block.

A fibre is a point: its area sits at its centroid. Measuring a section's depths from
its outermost fibres and counting whole fibres inside the stress block made a
300 × 500 section of the Concrete Section Wizard read h 30 mm and d 15 mm short, and
φMn up to 1.2 % too high (slice 25). :class:`ConcreteOutline` keeps the patches the
fibres come from instead: a rectangular or quadrilateral patch is its polygon, a
circular patch an annular sector whose arcs are polygons of :data:`ARC_SEGMENTS`
chords per full turn, with the radius of each vertex scaled so every chord's sector
has the area of the true one. The faces are then where the section ends, and
:class:`DepthProfile` integrates the concrete above any depth exactly for polygons:
between two vertex depths the width of a polygon is linear in the depth, so the
area and its first moment above a depth are closed-form polynomials there. A fibre
given on its own (``FiberSection.fibres``) has no shape and stays a point.

No Qt, no OpenSees.
"""

from __future__ import annotations

import bisect
import functools
import itertools
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import numpy as np

#: Chords per full turn of a circular patch's arcs. The width error of a chord is
#: about ``(π / n)² / 8`` of the radius: 2e-5 at 256, far below the 0.1 % the check
#: is held to.
ARC_SEGMENTS = 1024


@dataclass(frozen=True)
class ConcreteOutline:
    """Polygons ``(k, 2)`` of ``(y, z)`` vertices with a weight (+1, or -1 for a hole),
    and point fibres ``(y, z, area)``."""

    polygons: tuple[np.ndarray, ...] = ()
    weights: tuple[float, ...] = ()
    points: np.ndarray = field(default_factory=lambda: np.zeros((0, 3)))
    _profiles: dict[tuple[int, float], DepthProfile] = field(
        default_factory=dict, compare=False, repr=False
    )
    _values: dict[tuple[object, ...], float] = field(
        default_factory=dict, compare=False, repr=False
    )

    @functools.cached_property
    def area(self) -> float:
        """The concrete's area."""
        polygons = sum(w * _signed_area(p) * _orientation(p) for p, w in self._pairs())
        return float(polygons + self.points[:, 2].sum())

    def first_moment(self, column: int) -> float:
        """``∫ coordinate dA`` of coordinate ``column`` (0: y, 1: z)."""
        total = float((self.points[:, column] * self.points[:, 2]).sum())
        for polygon, weight in self._pairs():
            total += weight * _orientation(polygon) * _first_moment(polygon, column)
        return total

    def centroid(self, column: int) -> float:
        """The concrete's centroid along ``column``."""
        return self._cached(("centroid", column), lambda: self.first_moment(column) / self.area)

    def top(self, column: int, sign: float) -> float:
        """The compressed face: the largest ``sign × coordinate`` of the concrete."""
        return self._cached(("top", column, sign), lambda: self._top(column, sign))

    def _cached(self, key: tuple[object, ...], compute: Callable[[], float]) -> float:
        if key not in self._values:
            self._values[key] = compute()
        return self._values[key]

    def _top(self, column: int, sign: float) -> float:
        values = [float((sign * p[:, column]).max()) for p, _w in self._pairs()]
        if len(self.points):
            values.append(float((sign * self.points[:, column]).max()))
        return max(values)

    def height(self, column: int) -> float:
        """The overall depth along ``column``."""
        return self.top(column, 1.0) + self.top(column, -1.0)

    def profile(self, column: int, sign: float) -> DepthProfile:
        """The :class:`DepthProfile` from the face :meth:`top` gives."""
        key = (column, float(sign))
        if key not in self._profiles:
            self._profiles[key] = DepthProfile(self, column, sign)
        return self._profiles[key]

    def _pairs(self) -> list[tuple[np.ndarray, float]]:
        return list(zip(self.polygons, self.weights, strict=True))


class DepthProfile:
    """The concrete above a depth ``t`` from the compressed face: its area and
    ``∫ t dA``, exact for polygons, a step for each point fibre."""

    def __init__(self, outline: ConcreteOutline, column: int, sign: float) -> None:
        self.top = outline.top(column, sign)
        other = 1 - column
        # Each polygon in (v, t): v the other coordinate, t the depth from the face.
        shapes = []
        for polygon, weight in outline._pairs():
            t = self.top - sign * polygon[:, column]
            v = polygon[:, other]
            shapes.append((t, v, weight * _vt_orientation(v, t)))
        breaks = sorted({float(x) for t, _v, _w in shapes for x in t})
        self._breaks = breaks
        widths: list[tuple[float, float]] = []  # (width at the interval's start, slope)
        for t0, t1 in itertools.pairwise(breaks):
            span = t1 - t0
            w1 = _width(shapes, t0 + span / 3.0)
            w2 = _width(shapes, t0 + 2.0 * span / 3.0)
            slope = (w2 - w1) / (span / 3.0)
            widths.append((w1 - slope * span / 3.0, slope))
        self._widths = widths
        area = [0.0]
        moment = [0.0]
        for (t0, t1), (w0, m) in zip(itertools.pairwise(breaks), widths, strict=True):
            a, s = _integrals(t0, t1 - t0, w0, m)
            area.append(area[-1] + a)
            moment.append(moment[-1] + s)
        self._area = area
        self._moment = moment
        points = outline.points
        depths = self.top - sign * points[:, column] if len(points) else np.zeros(0)
        order = np.argsort(depths, kind="stable")
        self._point_depths = [float(d) for d in depths[order]]
        self._point_area = (
            np.concatenate(([0.0], np.cumsum(points[order, 2]))) if len(points) else np.zeros(1)
        )
        self._point_moment = (
            np.concatenate(([0.0], np.cumsum(points[order, 2] * depths[order])))
            if len(points)
            else np.zeros(1)
        )

    def above(self, depth: float) -> tuple[float, float]:
        """``(A, ∫ t dA)`` of the concrete whose depth is at most ``depth``."""
        area = moment = 0.0
        breaks = self._breaks
        if breaks and depth > breaks[0]:
            k = min(bisect.bisect_right(breaks, depth) - 1, len(breaks) - 1)
            area, moment = self._area[k], self._moment[k]
            if k < len(self._widths):
                w0, m = self._widths[k]
                a, s = _integrals(breaks[k], depth - breaks[k], w0, m)
                area += a
                moment += s
        n = bisect.bisect_right(self._point_depths, depth)
        return area + float(self._point_area[n]), moment + float(self._point_moment[n])


def _integrals(t0: float, length: float, w0: float, slope: float) -> tuple[float, float]:
    """``∫ w dt`` and ``∫ t w dt`` over ``[t0, t0 + length]`` with ``w = w0 + slope (t - t0)``."""
    x = length
    area = w0 * x + slope * x * x / 2.0
    moment = t0 * w0 * x + (t0 * slope + w0) * x * x / 2.0 + slope * x**3 / 3.0
    return area, moment


def _width(shapes: Sequence[tuple[np.ndarray, np.ndarray, float]], depth: float) -> float:
    """The width of the concrete at ``depth`` (never at a vertex's depth)."""
    total = 0.0
    for t, v, sign in shapes:
        t_next, v_next = np.roll(t, -1), np.roll(v, -1)
        crossing = (t - depth) * (t_next - depth) < 0.0
        if not crossing.any():
            continue
        t0, t1, v0, v1 = t[crossing], t_next[crossing], v[crossing], v_next[crossing]
        at = v0 + (depth - t0) * (v1 - v0) / (t1 - t0)
        total += sign * float((at * np.sign(t0 - t1)).sum())
    return total


def _signed_area(polygon: np.ndarray) -> float:
    y, z = polygon[:, 0], polygon[:, 1]
    return 0.5 * float((y * np.roll(z, -1) - np.roll(y, -1) * z).sum())


def _orientation(polygon: np.ndarray) -> float:
    """+1 for a counter-clockwise polygon in (y, z), -1 otherwise."""
    return 1.0 if _signed_area(polygon) >= 0.0 else -1.0


def _vt_orientation(v: np.ndarray, t: np.ndarray) -> float:
    """The sign that makes :func:`_width` read the polygon ``(v, t)`` as positive area."""
    shoelace = float((v * np.roll(t, -1) - np.roll(v, -1) * t).sum())
    return -1.0 if shoelace >= 0.0 else 1.0


def _first_moment(polygon: np.ndarray, column: int) -> float:
    y, z = polygon[:, 0], polygon[:, 1]
    y1, z1 = np.roll(y, -1), np.roll(z, -1)
    cross = y * z1 - y1 * z
    values = (y + y1) if column == 0 else (z + z1)
    return float((values * cross).sum()) / 6.0


def rectangle(y0: float, z0: float, y1: float, z1: float) -> np.ndarray:
    """The polygon of an axis-aligned rectangle."""
    return np.array([(y0, z0), (y1, z0), (y1, z1), (y0, z1)], dtype=float)


def annular_sector(
    y: float, z: float, r_inner: float, r_outer: float, start: float, end: float
) -> np.ndarray:
    """An annular sector between ``start`` and ``end`` degrees, its arcs as chords whose
    sectors have the area of the true ones (radius times ``√(φ / sin φ)``)."""
    sweep = math.radians(end - start)
    n = max(1, math.ceil(abs(sweep) / (2.0 * math.pi) * ARC_SEGMENTS))
    phi = sweep / n
    scale = 1.0
    angles = math.radians(start) + phi * np.arange(n + 1)
    outer = np.column_stack(
        (y + r_outer * scale * np.cos(angles), z + r_outer * scale * np.sin(angles))
    )
    if r_inner > 0.0:
        inner = np.column_stack(
            (y + r_inner * scale * np.cos(angles), z + r_inner * scale * np.sin(angles))
        )[::-1]
    else:
        inner = np.array([(y, z)], dtype=float)
    return np.vstack((outer, inner))
