"""Design strips of a slab: the shell moments integrated across a strip's width.

A strip is a band of a horizontal slab along an axis from ``start`` to ``end``
(plan coordinates), ``width_left`` to its left and ``width_right`` to its right.
At each station along the axis a cut runs across the band; the bending moment
of the strip there is the moment per unit length along the axis, integrated
along the cut:

``M(s) = ∫ m_nn dl``, ``m_nn = n·M·n`` with ``n`` the axis and ``M`` the
element's moment tensor (``M11``, ``M22``, ``M12`` on its local 1-2 axes).

The element's resultants are their mean over the element (what the runner
stores), so the integral is a sum over the shells the cut crosses of
``m_nn`` times the length of the cut inside each. The local axes are those
OpenSees gives a four-node shell (``ShellMITC4``, ``ShellDKGQ``):
``e1`` along ``(x2 + x3 - x1 - x4)``, ``e3`` normal to ``e1`` and
``(x3 + x4 - x1 - x2)``, ``e2 = e3 × e1``.

**Sign.** A positive ``M11`` puts the ``+3`` face in tension
(:mod:`core.design.wood_armer`); a strip moment is reported **positive when
the bottom is in tension** (sagging), whichever way an element's normal points.

No Qt, no OpenSees.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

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
    """``(e1, e2, e3)`` of a four-node shell, as OpenSees builds them."""
    x1, x2, x3, x4 = (np.asarray(c, dtype=float) for c in corners)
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
    element_id: int


def _faces(project: Any, strip: Strip) -> list[_Face]:
    tol = elevation_tolerance(project)
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    axis = np.array([strip.end[0] - strip.start[0], strip.end[1] - strip.start[1], 0.0])
    axis /= np.linalg.norm(axis)
    out = []
    for element in project.elements:
        if len(element.nodes) != 4:
            continue
        corners = [coords[n] for n in element.nodes]
        if any(abs(c[2] - strip.elevation) > tol for c in corners):
            continue
        e1, e2, e3 = shell_basis(corners)
        a, b = float(axis @ e1), float(axis @ e2)
        flip = -1.0 if e3[2] > 0.0 else 1.0  # +3 face on top: positive M is hogging
        weights = flip * np.array([a * a, b * b, 2.0 * a * b])
        plan = np.array([[c[0], c[1]] for c in corners])
        out.append(_Face(plan, weights, element.id))
    return out


def strip_moments(
    project: Any, results: Any, strip: Strip, *, stations: int = 21, step: int = -1
) -> list[tuple[float, float]]:
    """``(s, M)`` at ``stations`` points along the strip; ``M`` sagging positive."""
    stresses = getattr(results, "element_stresses", {}) or {}
    faces = [f for f in _faces(project, strip) if f.element_id in stresses]
    moments = {
        f.element_id: np.asarray(stresses[f.element_id], dtype=float)[step][3:6] for f in faces
    }
    start = np.asarray(strip.start, dtype=float)
    axis = np.asarray(strip.end, dtype=float) - start
    length = float(np.linalg.norm(axis))
    axis /= length
    left = np.array([-axis[1], axis[0]])
    out: list[tuple[float, float]] = []
    for k in range(stations):
        # Stations just inside the ends, where a cut along a mesh line is unambiguous.
        s = length * (k / (stations - 1)) if stations > 1 else 0.0
        s = min(max(s, 1e-6 * length), length * (1.0 - 1e-6))
        p = start + s * axis
        a, b = p - strip.width_right * left, p + strip.width_left * left
        total = 0.0
        for face in faces:
            inside = _clip(a, b, face.plan)
            if inside > 0.0:
                m11, m22, m12 = moments[face.element_id]
                total += inside * float(face.weights @ (m11, m22, m12))
        out.append((s, total))
    return out


__all__ = ["Strip", "shell_basis", "strip_moments"]
