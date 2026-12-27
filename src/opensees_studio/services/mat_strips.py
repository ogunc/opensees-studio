"""Moment and shear of a mat's design strips, cut after cut, from the shell resultants.

A cut across a strip collects ``∫ m_nn dl`` and ``∫ v_n dl`` over the shells it
crosses (each shell carries its mean resultants, what the runner stores). The
lengths of the cuts inside every shell do not depend on the loads, so
:class:`StripCuts` works them out once and a load case is then one product.

Signs: the moment is positive when the bottom is in tension (sagging), as in
:mod:`services.slab_strips`, whose shell axes are used here. The shear is the
upward force the part of the strip before the cut receives from the part after
it, so ``dM/ds`` and the shear have the same magnitude.

No Qt, no OpenSees.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

from opensees_studio.core.storeys import elevation_tolerance
from opensees_studio.services.slab_strips import Strip, shell_basis


def mat_shells(project: Any, elevation: float) -> list[Any]:
    """The four-node shells that lie flat at ``elevation``."""
    tol = elevation_tolerance(project)
    height = {n.id: float(n.coords[2]) for n in project.nodes}
    return [
        e
        for e in project.elements
        if len(e.nodes) == 4 and all(abs(height[n] - elevation) <= tol for n in e.nodes)
    ]


def inside_lengths(a: np.ndarray, b: np.ndarray, plans: np.ndarray) -> np.ndarray:
    """Length of the segment ``a``-``b`` inside each convex polygon of ``plans`` (n, k, 2)."""
    direction = b - a
    following = np.roll(plans, -1, axis=1)
    edges = following - plans
    area = (plans[..., 0] * following[..., 1] - following[..., 0] * plans[..., 1]).sum(axis=1)
    sign = np.where(area > 0.0, 1.0, -1.0)[:, None]
    # Inside the edge: sign * cross(edge, x - p) >= 0, with x = a + t direction.
    rel = a - plans
    f0 = sign * (edges[..., 0] * rel[..., 1] - edges[..., 1] * rel[..., 0])
    slope = sign * (edges[..., 0] * direction[1] - edges[..., 1] * direction[0])
    flat = np.abs(slope) <= 1e-12 * np.linalg.norm(edges, axis=2) * np.linalg.norm(direction)
    with np.errstate(divide="ignore", invalid="ignore"):
        t = -f0 / slope
    enter = np.where(~flat & (slope > 0.0), t, 0.0).max(axis=1).clip(min=0.0)
    leave = np.where(~flat & (slope < 0.0), t, 1.0).min(axis=1).clip(max=1.0)
    outside = (flat & (f0 < 0.0)).any(axis=1)
    lengths = np.where(outside, 0.0, (leave - enter).clip(min=0.0))
    out: np.ndarray = lengths * float(np.linalg.norm(direction))
    return out


class StripCuts:
    """A strip of the mat cut at ``stations`` (distances from its start)."""

    def __init__(
        self,
        project: Any,
        shells: Sequence[Any],
        strip: Strip,
        stations: Sequence[float] | np.ndarray,
    ) -> None:
        self.strip = strip
        self.stations = np.asarray(stations, dtype=float)
        self.element_ids = [e.id for e in shells]
        coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
        start = np.asarray(strip.start, dtype=float)
        axis = np.asarray(strip.end, dtype=float) - start
        length = float(np.linalg.norm(axis))
        axis /= length
        left = np.array([-axis[1], axis[0]])
        direction = np.array([axis[0], axis[1], 0.0])
        moment, shear, plans = [], [], []
        for element in shells:
            corners = [coords[n] for n in element.nodes]
            e1, e2, e3 = shell_basis(corners)
            a, b = float(direction @ e1), float(direction @ e2)
            up = 1.0 if e3[2] > 0.0 else -1.0
            # The +3 face on top: a positive M is hogging there.
            moment.append((-up * a * a, -up * b * b, -2.0 * up * a * b))
            shear.append((-up * a, -up * b))
            plans.append([c[:2] for c in corners])
        self._moment = np.array(moment).reshape(-1, 3)
        self._shear = np.array(shear).reshape(-1, 2)
        polygons: np.ndarray = np.array(plans).reshape(-1, 4, 2)
        # Along a mesh line the cut is the mean of one just before and one just after.
        gap = 1e-6 * length
        rows = []
        for s in self.stations:
            sides = [x for x in (s - gap, s + gap) if 0.0 <= x <= length]
            cut = np.zeros(len(polygons))
            for x in sides:
                p = start + x * axis
                cut += inside_lengths(
                    p - strip.width_right * left, p + strip.width_left * left, polygons
                )
            rows.append(cut / len(sides))
        self._lengths = np.array(rows).reshape(len(self.stations), -1)

    @property
    def net_width(self) -> np.ndarray:
        """Width of mat at each station (less than the strip's beyond its outline)."""
        out: np.ndarray = self._lengths.sum(axis=1)
        return out

    def forces(self, results: Any, step: int = -1) -> tuple[np.ndarray, np.ndarray]:
        """``(M, V)`` at every station under one case, in the project's units."""
        stresses = getattr(results, "element_stresses", {}) or {}
        values = np.zeros((len(self.element_ids), 8))
        for k, eid in enumerate(self.element_ids):
            if eid in stresses:
                values[k] = np.asarray(stresses[eid], dtype=float)[step][:8]
        moment = (values[:, 3:6] * self._moment).sum(axis=1)
        shear = (values[:, 6:8] * self._shear).sum(axis=1)
        return self._lengths @ moment, self._lengths @ shear


__all__ = ["StripCuts", "inside_lengths", "mat_shells"]
