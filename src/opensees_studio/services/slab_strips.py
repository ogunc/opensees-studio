"""Design strips of a slab: the shell moments integrated across a strip's width.

A strip is a band of a horizontal slab along an axis from ``start`` to ``end``
(plan coordinates), ``width_left`` to its left and ``width_right`` to its right.
At each station along the axis a cut runs across the band; the bending moment
of the strip there is the moment per unit length along the axis, integrated
along the cut:

``M(s) = ∫ m_nn dl``, ``m_nn = n·M·n`` with ``n`` the axis and ``M`` the
element's moment tensor (``M11``, ``M22``, ``M12`` on its local 1-2 axes).

Where the cut crosses an opening there is no shell, so it adds nothing: the
moment is what the rest of the width carries, and :func:`strip_cuts` gives that
**net width** beside it.

The element's resultants are their mean over the element (what the runner
stores), so the integral is a sum over the shells the cut crosses of
``m_nn`` times the length of the cut inside each. The local axes are those
OpenSees gives a four-node shell (``ShellMITC4``, ``ShellDKGQ``):
``e1`` along ``(x2 + x3 - x1 - x4)``, ``e3`` normal to ``e1`` and
``(x3 + x4 - x1 - x2)``, ``e2 = e3 × e1``; those of a triangle (``ShellDKGT``)
have ``e1`` along its first side.

**Sign.** A positive ``M11`` puts the ``+3`` face in tension
(:mod:`core.design.wood_armer`); a strip moment is reported **positive when
the bottom is in tension** (sagging), whichever way an element's normal points.

No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from opensees_studio.core.geometry.elements import SHELL_ELEMENT_CLASSES, ShellMITC4Element
from opensees_studio.core.storeys import elevation_tolerance

Point2 = tuple[float, float]


@dataclass(frozen=True)
class Strip:
    """A band of a horizontal slab, in project units."""

    name: str
    start: Point2
    end: Point2
    width_left: float
    width_right: float
    elevation: float

    @property
    def length(self) -> float:
        return float(np.hypot(self.end[0] - self.start[0], self.end[1] - self.start[1]))

    @property
    def width(self) -> float:
        return self.width_left + self.width_right


def shell_basis(corners: Sequence[np.ndarray]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(e1, e2, e3)`` of a four- or three-node shell, as OpenSees builds them."""
    points = [np.asarray(c, dtype=float) for c in corners]
    if len(points) == 3:
        v1, v2 = points[1] - points[0], points[2] - points[0]
    else:
        x1, x2, x3, x4 = points
        v1 = 0.5 * (x2 + x3 - x1 - x4)
        v2 = 0.5 * (x3 + x4 - x1 - x2)
    e1 = v1 / np.linalg.norm(v1)
    e3 = np.cross(e1, v2)
    e3 /= np.linalg.norm(e3)
    e2 = np.cross(e3, e1)
    return e1, e2, e3


def _clip(a: np.ndarray, b: np.ndarray, polygon: np.ndarray) -> float:
    """Length of the segment ``a``-``b`` inside a convex plan polygon."""
    t0, t1 = 0.0, 1.0
    direction = b - a
    n = len(polygon)
    # Orientation of the polygon, so that "inside" is the same side of every edge.
    area = sum(
        polygon[i][0] * polygon[(i + 1) % n][1] - polygon[(i + 1) % n][0] * polygon[i][1]
        for i in range(n)
    )
    sign = 1.0 if area > 0.0 else -1.0
    scale = max(float(np.ptp(polygon[:, 0])), float(np.ptp(polygon[:, 1])), 1e-300)
    share = 1.0
    for i in range(n):
        p, q = polygon[i], polygon[(i + 1) % n]
        edge = q - p
        # inside: sign * cross(edge, x - p) >= 0
        f0 = sign * (edge[0] * (a[1] - p[1]) - edge[1] * (a[0] - p[0]))
        df = sign * (edge[0] * direction[1] - edge[1] * direction[0])
        if abs(df) < 1e-12 * scale * float(np.linalg.norm(direction)):
            if f0 < -1e-9 * scale * float(np.linalg.norm(edge)):
                return 0.0
            if f0 <= 1e-9 * scale * float(np.linalg.norm(edge)):
                share = 0.5  # along a shared edge: the two neighbours take half each
            continue
        t = -f0 / df
        if df > 0.0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 >= t1:
            return 0.0
    return share * float((t1 - t0) * np.linalg.norm(direction))


@dataclass(frozen=True)
class _Face:
    plan: np.ndarray
    """Corners in plan (x, y)."""
    weights: np.ndarray
    """``(w11, w22, w12)``: m_nn = w11 M11 + w22 M22 + w12 M12 (sagging sign included)."""
    shear: np.ndarray | None
    """``(w13, w23)``: v_n = w13 V13 + w23 V23; None where the shell gives none."""
    element_id: int
    section_id: int


def _faces(project: Any, strip: Strip) -> list[_Face]:
    tol = elevation_tolerance(project)
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    axis = np.array([strip.end[0] - strip.start[0], strip.end[1] - strip.start[1], 0.0])
    axis /= np.linalg.norm(axis)
    out = []
    for element in project.elements:
        if len(element.nodes) not in (3, 4) or not isinstance(element, SHELL_ELEMENT_CLASSES):
            continue
        corners = [coords[n] for n in element.nodes]
        if any(abs(c[2] - strip.elevation) > tol for c in corners):
            continue
        e1, e2, e3 = shell_basis(corners)
        a, b = float(axis @ e1), float(axis @ e2)
        flip = -1.0 if e3[2] > 0.0 else 1.0  # +3 face on top: positive M is hogging
        weights = flip * np.array([a * a, b * b, 2.0 * a * b])
        plan = np.array([[c[0], c[1]] for c in corners])
        shear = np.array([a, b]) if isinstance(element, ShellMITC4Element) else None
        out.append(_Face(plan, weights, shear, element.id, element.section_id))
    return out


@dataclass(frozen=True)
class Cut:
    """What a cut across a strip carries, for the shells of one section."""

    moment: float
    """Along the strip, sagging positive."""
    width: float
    """Length of the cut on those shells."""
    shear: float = 0.0
    """Out of plane, on the shells that report it; its sign follows the strip."""
    shear_width: float = 0.0
    """Length of the cut on those: ``ShellMITC4``. The thin shells and the triangles
    (discrete Kirchhoff) have no shear resultant."""


def strip_cuts(
    project: Any, results: Any, strip: Strip, *, stations: int = 21, step: int = -1
) -> list[tuple[float, dict[int, Cut]]]:
    """``(s, {section id: cut})`` at ``stations`` points along the strip.

    The parts of a cut that lie on shells of different sections (a drop panel, the
    solid head of a waffle slab) are kept apart, because each is designed with its
    own depth. A cut inside an opening has an empty dictionary.
    """
    stresses = getattr(results, "element_stresses", {}) or {}
    faces = [f for f in _faces(project, strip) if f.element_id in stresses]
    values = {f.element_id: np.asarray(stresses[f.element_id], dtype=float)[step] for f in faces}
    start = np.asarray(strip.start, dtype=float)
    axis = np.asarray(strip.end, dtype=float) - start
    length = float(np.linalg.norm(axis))
    axis /= length
    left = np.array([-axis[1], axis[0]])
    out: list[tuple[float, dict[int, Cut]]] = []
    for k in range(stations):
        # Stations just inside the ends, where a cut along a mesh line is unambiguous.
        s = length * (k / (stations - 1)) if stations > 1 else 0.0
        s = min(max(s, 1e-6 * length), length * (1.0 - 1e-6))
        p = start + s * axis
        a, b = p - strip.width_right * left, p + strip.width_left * left
        parts: dict[int, list[float]] = {}
        for face in faces:
            inside = _clip(a, b, face.plan)
            if inside > 0.0:
                row = values[face.element_id]
                part = parts.setdefault(face.section_id, [0.0, 0.0, 0.0, 0.0])
                part[0] += inside * float(face.weights @ row[3:6])
                part[1] += inside
                if face.shear is not None:
                    part[2] += inside * float(face.shear @ row[6:8])
                    part[3] += inside
        out.append((s, {section: Cut(*part) for section, part in sorted(parts.items())}))
    return out


def strip_moments(
    project: Any, results: Any, strip: Strip, *, stations: int = 21, step: int = -1
) -> list[tuple[float, float]]:
    """``(s, M)`` at ``stations`` points along the strip; ``M`` sagging positive."""
    return [
        (s, sum(cut.moment for cut in parts.values()))
        for s, parts in strip_cuts(project, results, strip, stations=stations, step=step)
    ]


def axis_deflection(project: Any, results: Any, strip: Strip, stations: int = 41) -> float:
    """Largest deflection along the strip's axis from the chord between its ends.

    Read from the joints on the axis; where the mesh has no line of joints there
    (a skew or curved slab), interpolated inside the shells the axis crosses.
    """
    tol = max(strip.length * 1e-3, 1e-9)
    start = np.asarray(strip.start, dtype=float)
    axis = (np.asarray(strip.end, dtype=float) - start) / strip.length
    level = elevation_tolerance(project)
    lift = {
        node.id: float(np.asarray(results.node_disp[node.id], dtype=float)[-1][2])
        for node in project.nodes
        if abs(node.coords[2] - strip.elevation) <= max(tol, level) and node.id in results.node_disp
    }
    points: list[tuple[float, float]] = []
    for node in project.nodes:
        if node.id not in lift or abs(node.coords[2] - strip.elevation) > tol:
            continue
        offset = np.asarray(node.coords[:2], dtype=float) - start
        along = float(offset @ axis)
        across = float(offset[0] * axis[1] - offset[1] * axis[0])
        if abs(across) <= tol and -tol <= along <= strip.length + tol:
            points.append((along, lift[node.id]))
    points.sort()
    if len(points) < 3 or _widest_gap(points, strip.length) > strip.length / 4.0:
        faces = [
            (np.array([lift[n] for n in element.nodes]), face.plan)
            for face, element in _faces_and_elements(project, strip)
            if all(n in lift for n in element.nodes)
        ]
        points = []
        for k in range(stations):
            s = strip.length * k / (stations - 1)
            value = _interpolated(start + s * axis, faces)
            if value is not None:
                points.append((s, value))
    if len(points) < 3:
        return 0.0
    (s0, u0), (s1, u1) = points[0], points[-1]
    return max(abs(u - (u0 + (u1 - u0) * (s - s0) / (s1 - s0))) for s, u in points)


def _widest_gap(points: list[tuple[float, float]], length: float) -> float:
    stations = [0.0, *(s for s, _u in points), length]
    return max(b - a for a, b in itertools.pairwise(stations))


def _faces_and_elements(project: Any, strip: Strip) -> list[tuple[_Face, Any]]:
    elements = {e.id: e for e in project.elements}
    return [(face, elements[face.element_id]) for face in _faces(project, strip)]


def _interpolated(p: np.ndarray, faces: list[tuple[np.ndarray, np.ndarray]]) -> float | None:
    """The value at ``p`` from the corner values of the shell it falls in."""
    for values, plan in faces:
        if np.any(p < plan.min(axis=0) - 1e-9) or np.any(p > plan.max(axis=0) + 1e-9):
            continue
        for triangle in ((0, 1, 2), (0, 2, 3))[: len(plan) - 2]:
            a, b, c = (plan[k] for k in triangle)
            m = np.column_stack([b - a, c - a])
            if abs(float(np.linalg.det(m))) < 1e-300:
                continue
            u, v = np.linalg.solve(m, p - a)
            if u >= -1e-9 and v >= -1e-9 and u + v <= 1.0 + 1e-9:
                corner = values[list(triangle)]
                return float((1.0 - u - v) * corner[0] + u * corner[1] + v * corner[2])
    return None


__all__ = ["Cut", "Strip", "axis_deflection", "shell_basis", "strip_cuts", "strip_moments"]
