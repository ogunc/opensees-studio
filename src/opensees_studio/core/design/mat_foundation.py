"""Shear of a mat foundation without shear reinforcement: ACI 318-19 13.3.4, 22.5 and 22.6.

Everything here works in **N, mm, MPa**; a load down on the mat and a soil
pressure up are positive.

**Two-way shear at a column** (:func:`mat_punching`). The critical section is at
``d/2`` from the column. Near an edge of the mat the section that runs to the
edge may be shorter than the closed one: every combination of the closed
perimeter with the nearer side in X and in Y left out is measured and the
shortest governs (R22.6.4.1). The forces come from statics on the piece of mat
inside the section: the column's load and moments, and the soil pressure under
it less 1.2 times the weight of the concrete. The unbalanced moment is taken
about the centroid of the section, and

``vu = Vu / (b0 d) + γvx |Mx| c / Jcx + γvy |My| c / Jcy``

with ``γv`` of 8.4.4.2.2 and ``Jc`` as in R8.4.4.2.3, both directions added.

**One-way shear** (:func:`one_way_strength`): Table 22.5.5.1 (c) for a member
without stirrups, ``vc = 0.66 λs λ ρw^(1/3) √f'c ≤ 0.42 λ √f'c``.

``λs`` may be left out for a mat after ACI 318-19 13.2.6.2; ACI 318-25 keeps that
for members rigid enough to spread the load, so it is the engineer's choice.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from opensees_studio.core.design.two_way_shear import (
    PHI_SHEAR,
    gamma_v,
    punching_vc,
    size_effect,
    sqrt_fc,
)

CONCRETE_WEIGHT = 24.0e-6
"""N/mm³, for the concrete inside a critical section."""
DEAD_FACTOR = 1.2


@dataclass(frozen=True)
class MatSection:
    """The critical section of a column on a mat, about the column's centre."""

    x0: float
    x1: float
    y0: float
    y1: float
    sides: tuple[bool, bool, bool, bool]
    """Which sides exist: ``(x0, x1, y0, y1)``; a missing one is the mat's edge."""
    d: float

    @property
    def b1(self) -> float:
        return self.x1 - self.x0

    @property
    def b2(self) -> float:
        return self.y1 - self.y0

    def _lines(self) -> list[tuple[float, float, float, float]]:
        """``(length along x, length along y, centre x, centre y)`` of each side."""
        xm, ym = (self.x0 + self.x1) / 2.0, (self.y0 + self.y1) / 2.0
        every = (
            (0.0, self.b2, self.x0, ym),
            (0.0, self.b2, self.x1, ym),
            (self.b1, 0.0, xm, self.y0),
            (self.b1, 0.0, xm, self.y1),
        )
        return [line for line, exists in zip(every, self.sides, strict=True) if exists]

    @property
    def b0(self) -> float:
        return sum(lx + ly for lx, ly, _x, _y in self._lines())

    @property
    def centroid(self) -> tuple[float, float]:
        lines = self._lines()
        total = self.b0
        return (
            sum((lx + ly) * x for lx, ly, x, _y in lines) / total,
            sum((lx + ly) * y for lx, ly, _x, y in lines) / total,
        )

    @property
    def alpha_s(self) -> float:
        return {4: 40.0, 3: 30.0, 2: 20.0}[sum(self.sides)]

    def polar(self) -> tuple[float, float]:
        """``Jc`` for the moment that bends along X and along Y, mm⁴."""
        gx, gy = self.centroid
        d = self.d
        jx = jy = 0.0
        for lx, ly, x, y in self._lines():
            if lx > 0.0:  # parallel to X
                jx += lx * d**3 / 12.0 + d * lx**3 / 12.0 + lx * d * (x - gx) ** 2
                jy += lx * d * (y - gy) ** 2
            else:
                jy += ly * d**3 / 12.0 + d * ly**3 / 12.0 + ly * d * (y - gy) ** 2
                jx += ly * d * (x - gx) ** 2
        return jx, jy

    def arms(self) -> tuple[float, float]:
        """Centroid to the farthest point of the section, along X and along Y."""
        gx, gy = self.centroid
        return max(self.x1 - gx, gx - self.x0), max(self.y1 - gy, gy - self.y0)


def mat_section(
    cx: float, cy: float, d: float, edges: tuple[float, float, float, float]
) -> MatSection:
    """The shortest critical section; ``edges`` are the distances from the column's centre to
    the edges of the mat towards -X, +X, -Y and +Y."""
    hx, hy = (cx + d) / 2.0, (cy + d) / 2.0
    best: MatSection | None = None
    # The nearer edge of each direction may cut the section open.
    low_x, low_y = edges[0] <= edges[1], edges[2] <= edges[3]
    for open_x in (False, True):
        for open_y in (False, True):
            near_x, near_y = min(edges[:2]), min(edges[2:])
            if (not open_x and near_x < hx) or (not open_y and near_y < hy):
                continue
            section = MatSection(
                x0=-near_x if open_x and low_x else -hx,
                x1=near_x if open_x and not low_x else hx,
                y0=-near_y if open_y and low_y else -hy,
                y1=near_y if open_y and not low_y else hy,
                sides=(
                    not (open_x and low_x),
                    not (open_x and not low_x),
                    not (open_y and low_y),
                    not (open_y and not low_y),
                ),
                d=d,
            )
            if best is None or section.b0 < best.b0:
                best = section
    assert best is not None  # both sides open is always possible
    return best


@dataclass(frozen=True)
class MatPunching:
    section: MatSection
    vu: float
    """N."""
    mx: float
    """Unbalanced moment about the centroid of the section, bending along X, N·mm."""
    my: float
    stress: float
    phi_vc: float

    @property
    def ratio(self) -> float:
        return self.stress / self.phi_vc if self.phi_vc > 0.0 else math.inf


def mat_punching(
    *,
    load: float,
    moment_x: float,
    moment_y: float,
    pressure: float,
    cx: float,
    cy: float,
    h: float,
    d: float,
    edges: tuple[float, float, float, float],
    fc: float,
    lam: float = 1.0,
    keep_size_effect: bool = True,
) -> MatPunching:
    """Two-way shear at one column.

    ``load`` is the column's force down on the mat, ``moment_x`` its moment that
    presses the +X side down and ``moment_y`` the +Y side, ``pressure`` the soil's
    under the column.
    """
    section = mat_section(cx, cy, d, edges)
    weight = DEAD_FACTOR * CONCRETE_WEIGHT * h if load > 0.0 else 0.0
    # The weight inside the section never adds to the soil's help.
    soil = (pressure - weight) * section.b1 * section.b2
    vu = load - soil
    gx, gy = section.centroid
    xa, ya = (section.x0 + section.x1) / 2.0, (section.y0 + section.y1) / 2.0
    mx = moment_x - gx * load - (xa - gx) * soil
    my = moment_y - gy * load - (ya - gy) * soil
    jx, jy = section.polar()
    ax, ay = section.arms()
    stress = (
        abs(vu) / (section.b0 * d)
        + gamma_v(section.b1, section.b2) * abs(mx) * ax / jx
        + gamma_v(section.b2, section.b1) * abs(my) * ay / jy
    )
    beta = max(cx, cy) / min(cx, cy)
    vc = punching_vc(fc, d, section.b0, beta, section.alpha_s, lam)
    if not keep_size_effect:
        vc /= size_effect(d)
    return MatPunching(section, vu, mx, my, stress, PHI_SHEAR * vc)


def one_way_strength(
    width: float,
    d: float,
    steel: float,
    fc: float,
    lam: float = 1.0,
    *,
    keep_size_effect: bool = True,
) -> float:
    """``φ Vc`` of a strip of the mat with ``steel`` mm² in tension, N."""
    rho = steel / (width * d)
    size = size_effect(d) if keep_size_effect else 1.0
    vc = min(0.66 * size * float(rho ** (1.0 / 3.0)), 0.42) * lam * sqrt_fc(fc)
    return PHI_SHEAR * vc * width * d


__all__ = [
    "MatPunching",
    "MatSection",
    "mat_punching",
    "mat_section",
    "one_way_strength",
]
