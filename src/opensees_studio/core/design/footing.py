"""Isolated spread footings under a support: the soil and ACI 318-19.

AISC does not design footings: it stops at the base plate (AISC 360 J8, Design
Guide 1, :mod:`.base_plate`). The footing under it is reinforced concrete, so
this module checks it after **ACI 318-19** Chapter 13 (foundations) with the
one-way and two-way shear of Chapter 22, and the soil with the service loads.

Everything here works in **N, mm, MPa** (:class:`Footing`); the service converts
the project's units in and out. One footing is a rectangle ``L`` (along global
X) by ``B`` (along global Y) of thickness ``h``. The support sits at
``(offset_x, offset_y)`` from the footing centre on a footprint ``cx`` by
``cy`` (a pedestal of height ``hp``, or the column or the base plate itself).
The loads are the support **reactions** in global axes (the force and moment the
support puts on the structure); the footing takes them with the opposite sign.

**Soil, service loads** (the ASD combinations):

* ``N`` = the column's compression + the footing, the pedestal and the fill
  above the footing. The moment at the underside adds the column moment and the
  horizontal force times ``hp + h``.
* Pressure: a plane on the rectangle, compression only. Inside the kern
  ``q = N/A (1 ± 6 ex/L ± 6 ey/B)``; outside it one-way eccentricity has the
  closed form ``q,max = 2N / (3 B (L/2 - e))`` and two-way eccentricity is solved
  for the contact plane numerically (Newton on a 160 × 160 grid); the share in
  contact is the exact area of the rectangle the plane's zero line leaves.
* Checks: ``q,max ≤ qa`` (gross allowable bearing of the soil report), contact
  area ``≥ 50 %`` of the footing, overturning ``FS = N (L/2) / M`` per
  direction, sliding ``FS = μ N / H``, and no net uplift.

**Concrete, strength loads** (the LRFD combinations): the net pressure from the
column's factored reaction only (the weight of the footing and the fill balances
its own pressure).

* Depth ``d ≥ 150 mm`` (13.3.1.2).
* One-way shear at ``d`` from the face (22.5.5.1 (c), no stirrups):
  ``φ Vc = 0.75 · 0.66 λs λ ρw^(1/3) √f'c b d ≤ 0.75 · 0.42 λ √f'c b d``,
  ``λs = √(2 / (1 + 0.004 d)) ≤ 1``.
* Shear is measured from the section the moment is taken at (13.2.7.2): the
  face of the column or pedestal, or halfway to the base plate's edge.
* Two-way shear at ``d/2`` (22.6.5.2): ``vc`` the least of ``0.33``,
  ``0.17 (1 + 2/β)`` and ``0.083 (2 + αs d / b0)`` times ``λs λ √f'c``;
  ``αs`` 40, 30 or 20 with the sides that fit in the footing. The column's
  moment adds ``γv M c / Jc`` (8.4.4.2) on an interior perimeter.
* Flexure at the face of the column or pedestal, or halfway between the steel
  column's face and the edge of its base plate (13.2.7.1), each direction and
  each side: ``φ Mn`` with ``φ`` from the net tensile strain (21.2.2).
* Minimum steel ``0.0018 Ag`` (Grade 420, 24.4.3.2 via 13.3.3), spacing at most
  ``min(3h, 450 mm)``, and in a rectangular footing the band of the short
  direction ``2 / (β + 1)`` of the steel needed under the support (13.3.3.3).
* Bearing of the footprint on the footing ``φ 0.85 f'c A1 √(A2/A1)``,
  ``√(A2/A1) ≤ 2`` (22.8).
* Development of straight bars past the critical section (25.4.2.3, simplified
  with ``ψt = ψe = 1``).
* With the column's bar diameter: the column bars developed within the depth
  over the bottom mat, in compression (16.3.5, 25.4.9.2) or, in a special
  moment frame, in tension with a 90° hook (18.13.2.2, 25.4.3.1 with ψr 1.6).

:attr:`Footing.code` ``"ACI 318-25"`` changes three things: ``Vc = 0.17 λ √f'c b d`` and
``λs = 1`` in punching for a footing on soil taken as rigid, as here (13.2.6.2), and the
hook of 25.4.3.1 (:func:`hooked_development_length`).

With a depth Df the sizing keeps the underside at Df: the pedestal and the
fill above the footing are ``Df - h`` whatever thickness it tries.

Not covered: combined and strip footings, mats, piles, footings in net uplift
under strength loads (top steel), and the moment transfer of an edge or corner
punching perimeter (the shear part is checked, a note says the rest is not).
Anything outside the method is reported, never a pass.

No Qt, no OpenSees.
"""

from __future__ import annotations

import functools
import math
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt

from opensees_studio.core._base import omit_when_default
from opensees_studio.core.design import two_way_shear
from opensees_studio.core.number_format import format_number

PHI_SHEAR = 0.75
PHI_BEARING = 0.65
ES = 200_000.0
"""Modulus of the reinforcement, MPa."""
MIN_DEPTH = 150.0
"""ACI 318-19 13.3.1.2: d of a footing on soil, mm."""
MIN_CONTACT = 0.5
"""Smallest share of the footing in contact with the soil under service loads."""
GRID = 160
"""Points per side of the grid the pressure integrals run on."""

REQUIRES_VERIFICATION = "Requires verification"
DEAD_FACTOR_MIN = 0.9
"""The least factor on the dead load of the strength combinations (the footing's weight)."""


# ───────────────────────────── inputs ─────────────────────────────
@dataclass(frozen=True)
class FootingLoad:
    """A support reaction in global axes: force (N) and moment (N·mm) on the structure."""

    force: tuple[float, float, float]
    moment: tuple[float, float, float] = (0.0, 0.0, 0.0)
    label: str = ""


@dataclass(frozen=True)
class Footing:
    """One isolated footing, in N, mm and MPa."""

    length_x: float
    width_y: float
    thickness: float
    cx: float
    """Footprint of the support on the footing along X (pedestal, column or plate)."""
    cy: float
    offset_x: float = 0.0
    """Support centre minus footing centre, along X."""
    offset_y: float = 0.0
    flex_cx: float | None = None
    """Width of the section the moment is taken at (13.2.7.1); None = ``cx``."""
    flex_cy: float | None = None
    pedestal_height: float = 0.0
    """0 = no pedestal: the support sits on the footing."""
    soil_cover: float = 0.0
    """Fill above the top of the footing."""
    fc: float = 21.0
    fy: float = 420.0
    lam: float = 1.0
    cover: float = 75.0
    """Clear cover to the bottom bars."""
    bar_x_diameter: float = 16.0
    """Bars running along X (bottom layer)."""
    bar_x_spacing: float = 200.0
    bar_y_diameter: float = 16.0
    """Bars running along Y (on top of the X bars)."""
    bar_y_spacing: float = 200.0
    concrete_weight: float = 23.6e-6
    """N/mm³ (23.6 kN/m³)."""
    soil_weight: float = 18.0e-6
    bearing_allowable: float = 0.15
    """Gross allowable bearing pressure qa, MPa."""
    friction: float = 0.45
    fs_overturning: float = 1.5
    fs_sliding: float = 1.5
    depth: float | None = None
    """Df, the support to the underside of the footing, kept while sizing: the
    pedestal and the fill are then ``Df - h``. None = they stay as given."""
    column_bar: float = 0.0
    """Diameter of the column's longitudinal bars that end in the footing, mm (0 = not checked)."""
    column_bar_tension: bool = False
    """Those bars are developed in tension with a 90° hook (ACI 318-19 18.13.2.2,
    special moment frames), else in compression (16.3.5)."""
    code: str = "ACI 318-19"
    """The edition of ACI 318, ``ACI 318-19`` or ``ACI 318-25``."""
    support_at_base: bool = False
    """The support is at the underside of the footing (the analysis models the
    pedestal down to it): the reaction is not moved down to the underside."""
    top_bar_diameter: float = 0.0
    """Top bars, the same both ways (0 = none): needed where a column pulls up."""
    top_bar_spacing: float = 200.0
    tied: bool = False
    """Joined to the other footings by tie beams: they slide together, so the
    footing alone is not checked for sliding (:data:`TIED_SLIDING`, checked over
    all the tied footings by the caller)."""

    def with_thickness(self, thickness: float) -> Footing:
        """This footing ``thickness`` thick, keeping Df when :attr:`depth` is set."""
        if self.depth is None:
            return replace(self, thickness=thickness)
        rest = max(self.depth - thickness, 0.0)
        return replace(self, thickness=thickness, pedestal_height=rest, soil_cover=rest)

    @property
    def area(self) -> float:
        return self.length_x * self.width_y

    @property
    def d_x(self) -> float:
        """Effective depth of the X bars (bottom layer)."""
        return self.thickness - self.cover - self.bar_x_diameter / 2.0

    @property
    def d_y(self) -> float:
        """Effective depth of the Y bars (on the X bars)."""
        return self.thickness - self.cover - self.bar_x_diameter - self.bar_y_diameter / 2.0

    @property
    def d_top(self) -> float:
        """Effective depth of the top bars (the lower layer, conservatively, both ways)."""
        return self.thickness - self.cover - 1.5 * self.top_bar_diameter

    def top_steel_area(self, direction: str) -> float:
        """Top bars running along ``direction`` over the whole footing width, mm²."""
        if self.top_bar_diameter <= 0.0:
            return 0.0
        width = self.width_y if direction == "x" else self.length_x
        return math.pi * self.top_bar_diameter**2 / 4.0 * width / self.top_bar_spacing

    def steel_area(self, direction: str) -> float:
        """Bars running along ``direction`` over the whole footing width, mm²."""
        db, s, width = (
            (self.bar_x_diameter, self.bar_x_spacing, self.width_y)
            if direction == "x"
            else (self.bar_y_diameter, self.bar_y_spacing, self.length_x)
        )
        return math.pi * db**2 / 4.0 * width / s

    def weight(self) -> float:
        """Footing, pedestal and fill, N."""
        footing = self.area * self.thickness * self.concrete_weight
        pedestal = self.cx * self.cy * self.pedestal_height * self.concrete_weight
        fill = max(self.area - self.cx * self.cy, 0.0) * self.soil_cover * self.soil_weight
        return footing + pedestal + fill


# ───────────────────────────── results ─────────────────────────────
@dataclass
class FootingCheck:
    name: str
    ratio: float
    reference: str
    value: str = ""
    load: str = ""


@dataclass
class FootingResult:
    checks: list[FootingCheck] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    requires_verification: str = ""
    q_max: float = 0.0
    """Largest service pressure, MPa."""
    contact: float = 1.0
    """Smallest share of the footing in contact under service loads."""
    pressure: Pressure | None = None
    """The service pressure with the largest q,max (for the pressure plan)."""
    pressure_load: str = ""

    @property
    def governing(self) -> FootingCheck | None:
        return max(self.checks, key=lambda c: c.ratio, default=None)

    def ratio(self, name: str) -> float:
        return max((c.ratio for c in self.checks if c.name == name), default=0.0)

    def _keep(self, check: FootingCheck) -> None:
        # A demand at its limit within round-off is at the limit: d = 150 mm, a
        # spacing of 450 mm or q,max = qa typed in cm, in or tonf/m² arrives one ulp
        # off and would otherwise read 1.0000000000000002, NG in one unit system.
        if abs(check.ratio - 1.0) <= LIMIT_TOLERANCE:
            check = replace(check, ratio=1.0)
        for i, old in enumerate(self.checks):
            if old.name == check.name:
                if check.ratio > old.ratio:
                    self.checks[i] = check
                return
        self.checks.append(check)

    def _note(self, text: str) -> None:
        if text not in self.notes:
            self.notes.append(text)


# ───────────────────────────── statics ─────────────────────────────
@dataclass(frozen=True)
class BaseActions:
    """The resultant at the underside of the footing, at its centre."""

    n: float
    """Downward force (compression positive)."""
    mx: float
    my: float
    hx: float
    hy: float

    @property
    def ex(self) -> float:
        return self.my / self.n

    @property
    def ey(self) -> float:
        return -self.mx / self.n


def base_actions(footing: Footing, load: FootingLoad, *, with_weight: bool) -> BaseActions:
    """The footing's actions at its underside: the reaction reversed, moved down, plus weight."""
    force = -np.asarray(load.force, dtype=float)
    moment = -np.asarray(load.moment, dtype=float)
    arm = np.array(
        [
            footing.offset_x,
            footing.offset_y,
            0.0 if footing.support_at_base else footing.pedestal_height + footing.thickness,
        ]
    )
    moment = moment + np.cross(arm, force)
    n = -force[2] + (footing.weight() if with_weight else 0.0)
    return BaseActions(
        n=float(n), mx=float(moment[0]), my=float(moment[1]), hx=float(force[0]), hy=float(force[1])
    )


def top_moments(footing: Footing, load: FootingLoad) -> tuple[float, float]:
    """``(Mx, My)`` the support passes into the top of the footing (for punching)."""
    force = -np.asarray(load.force, dtype=float)
    moment = -np.asarray(load.moment, dtype=float) + np.cross(
        np.array(
            [0.0, 0.0, -footing.thickness if footing.support_at_base else footing.pedestal_height]
        ),
        force,
    )
    return float(moment[0]), float(moment[1])


# ───────────────────────────── soil pressure ─────────────────────────────
@dataclass(frozen=True)
class Pressure:
    """``q(x, y) = max(a + b x + c y, 0)`` on the footing, x and y from its centre."""

    a: float
    b: float
    c: float
    length_x: float
    width_y: float

    def at(self, x: np.ndarray | float, y: np.ndarray | float) -> np.ndarray:
        return np.maximum(self.a + self.b * np.asarray(x) + self.c * np.asarray(y), 0.0)

    @property
    def q_max(self) -> float:
        hx, hy = self.length_x / 2.0, self.width_y / 2.0
        return float(self.a + abs(self.b) * hx + abs(self.c) * hy)

    def region(
        self, x0: float, x1: float, y0: float, y1: float, n: int = GRID
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
        """Midpoints ``(x, y, q)`` of an ``n`` × ``n`` grid on a sub-rectangle, and the cell area."""
        if x1 <= x0 or y1 <= y0:
            empty = np.zeros(0)
            return empty, empty, empty, 0.0
        xs = x0 + (np.arange(n) + 0.5) * (x1 - x0) / n
        ys = y0 + (np.arange(n) + 0.5) * (y1 - y0) / n
        x, y = np.meshgrid(xs, ys, indexing="ij")
        return x, y, self.at(x, y), (x1 - x0) * (y1 - y0) / n**2

    def force(self, x0: float, x1: float, y0: float, y1: float) -> float:
        """Soil force on a sub-rectangle."""
        return _force(self, x0, x1, y0, y1)

    def contact(self) -> float:
        """Share of the footing with pressure on it."""
        return _contact(self)

    def strip(self, direction: str, lo: float, hi: float, section: float) -> tuple[float, float]:
        """Force and moment about ``section`` of the full-width strip ``lo`` to ``hi``.

        Along X for ``direction == "x"`` (the strip spans the whole width in Y),
        else along Y.
        """
        return _strip(self, direction, lo, hi, section)


# Sizing repeats the same integrals for every bar spacing it tries (same pressure,
# same critical sections): they are cached on the frozen plane.
@functools.lru_cache(maxsize=65536)
def _force(pressure: Pressure, x0: float, x1: float, y0: float, y1: float) -> float:
    _x, _y, q, da = pressure.region(x0, x1, y0, y1)
    return float(q.sum() * da)


@functools.lru_cache(maxsize=8192)
def _contact(pressure: Pressure) -> float:
    """The rectangle cut by ``q = 0``, exactly.

    The pressure grid would count whole cells, so a contact of 49.7 % read as
    50 %; the polygon the line ``a + b x + c y = 0`` leaves has an exact area.
    """
    hx, hy = pressure.length_x / 2.0, pressure.width_y / 2.0
    corners = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
    values = [pressure.a + pressure.b * x + pressure.c * y for x, y in corners]
    polygon: list[tuple[float, float]] = []
    for i, (p, vp) in enumerate(zip(corners, values, strict=True)):
        q, vq = corners[(i + 1) % 4], values[(i + 1) % 4]
        if vp >= 0.0:
            polygon.append(p)
        if (vp >= 0.0) != (vq >= 0.0):
            t = vp / (vp - vq)
            polygon.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    twice = sum(
        x0 * y1 - x1 * y0
        for (x0, y0), (x1, y1) in zip(polygon, polygon[1:] + polygon[:1], strict=True)
    )
    return min(max(abs(twice) / 2.0 / (pressure.length_x * pressure.width_y), 0.0), 1.0)


@functools.lru_cache(maxsize=65536)
def _strip(
    pressure: Pressure, direction: str, lo: float, hi: float, section: float
) -> tuple[float, float]:
    hx, hy = pressure.length_x / 2.0, pressure.width_y / 2.0
    if direction == "x":
        x, _y, q, da = pressure.region(lo, hi, -hy, hy)
        arm = np.abs(x - section)
    else:
        _x, y, q, da = pressure.region(-hx, hx, lo, hi)
        arm = np.abs(y - section)
    return float(q.sum() * da), float((q * arm).sum() * da)


@functools.lru_cache(maxsize=8192)
def soil_pressure(length: float, width: float, n: float, ex: float, ey: float) -> Pressure | None:
    """The compression-only pressure plane under ``n`` at ``(ex, ey)``; None when it overturns.

    Cached: sizing asks for the same plane over and over (the bars of one plan
    and thickness see the same factored pressures), and :class:`Pressure` is frozen.
    """
    if n <= 0.0:
        return None
    hx, hy = length / 2.0, width / 2.0
    if abs(ex) >= hx * (1.0 - 1e-9) or abs(ey) >= hy * (1.0 - 1e-9):
        return None
    area = length * width
    if abs(ex) / length + abs(ey) / width <= 1.0 / 6.0 + 1e-12:
        return Pressure(
            n / area, 12.0 * n * ex / (width * length**3), 12.0 * n * ey / (length * width**3),
            length, width,
        )  # fmt: skip
    small = 1e-9
    if abs(ey) <= small * width:
        lc = 3.0 * (hx - abs(ex))
        q_max = 2.0 * n / (width * lc)
        b = math.copysign(q_max / lc, ex)
        return Pressure(-q_max * (hx - lc) / lc, b, 0.0, length, width)
    if abs(ex) <= small * length:
        lc = 3.0 * (hy - abs(ey))
        q_max = 2.0 * n / (length * lc)
        c = math.copysign(q_max / lc, ey)
        return Pressure(-q_max * (hy - lc) / lc, 0.0, c, length, width)
    return _biaxial(length, width, n, ex, ey)


def _biaxial(length: float, width: float, n: float, ex: float, ey: float) -> Pressure | None:
    """Newton on the contact plane, in coordinates scaled to the half sides."""
    hx, hy = length / 2.0, width / 2.0
    k = GRID
    u = -1.0 + (np.arange(k) + 0.5) * 2.0 / k
    uu, vv = np.meshgrid(u, u, indexing="ij")
    basis = np.stack([np.ones_like(uu), uu, vv]).reshape(3, -1)
    da = 4.0 / k**2
    target = np.array([1.0, ex / hx, ey / hy])
    # Pressure in units of n / area: ∫ q dA over the unit square [-1, 1]² is 4 · mean.
    p = np.array([0.25, 0.75 * target[1], 0.75 * target[2]])

    def residual(params: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        q = np.maximum(params @ basis, 0.0)
        r = basis @ q * da - target
        return r, q

    r, q = residual(p)
    for _ in range(200):
        if np.linalg.norm(r) < 1e-10:
            break
        active = q > 0.0
        if not active.any():
            return None
        jac = (basis[:, active] * da) @ basis[:, active].T
        try:
            step = np.linalg.solve(jac, -r)
        except np.linalg.LinAlgError:
            return None
        t = 1.0
        while t > 1e-6:
            trial = p + t * step
            r_new, q_new = residual(trial)
            if np.linalg.norm(r_new) < np.linalg.norm(r):
                p, r, q = trial, r_new, q_new
                break
            t /= 2.0
        else:
            return None
    if np.linalg.norm(r) > 1e-6:
        return None
    scale = n / (hx * hy)
    return Pressure(scale * p[0], scale * p[1] / hx, scale * p[2] / hy, length, width)


# ───────────────────────────── concrete helpers ─────────────────────────────
size_effect = two_way_shear.size_effect
_sqrt_fc = two_way_shear.sqrt_fc


def beta1(fc: float) -> float:
    return max(0.65, min(0.85, 0.85 - 0.05 * (fc - 28.0) / 7.0))


def flexural_strength(
    steel: float, b: float, d: float, fc: float, fy: float
) -> tuple[float, float]:
    """``(φ Mn, φ)`` of a singly reinforced rectangle."""
    a = steel * fy / (0.85 * fc * b)
    mn = steel * fy * (d - a / 2.0)
    c = a / beta1(fc)
    eps_t = 0.003 * (d - c) / c if c > 0.0 else math.inf
    eps_y = fy / ES
    if eps_t >= eps_y + 0.003:
        phi = 0.90
    elif eps_t <= eps_y:
        phi = 0.65
    else:
        phi = 0.65 + 0.25 * (eps_t - eps_y) / 0.003
    return phi * mn, phi


def required_steel(mu: float, b: float, d: float, fc: float, fy: float) -> float:
    """As that gives ``0.9 Mn = mu`` (inf when the section cannot)."""
    if mu <= 0.0:
        return 0.0
    k = 2.0 * mu / (0.9 * 0.85 * fc * b * d**2)
    if k >= 1.0:
        return math.inf
    return 0.85 * fc * b * d / fy * (1.0 - math.sqrt(1.0 - k))


#: A stress typed in another unit system arrives in MPa with round-off (420000 kPa
#: is 420.00000000000006 MPa, 4282.808 kgf/cm² is 419.99999999999994): a grade
#: within this relative distance of a limit of the code is that limit.
LIMIT_TOLERANCE = 1e-9


def _below(value: float, limit: float) -> bool:
    """``value < limit``, a value at the limit within round-off not below it."""
    return value < limit * (1.0 - LIMIT_TOLERANCE)


def _at_most(value: float, limit: float) -> bool:
    """``value <= limit``, a value at the limit within round-off included."""
    return value <= limit * (1.0 + LIMIT_TOLERANCE)


def min_steel_ratio(fy: float) -> float:
    """ACI 318-19 Table 24.4.3.2 (slabs and footings), on the gross area."""
    return 0.0020 if _below(fy, 420.0) else max(0.0018 * 420.0 / fy, 0.0014)


def development_length(db: float, fc: float, fy: float, lam: float = 1.0) -> float:
    """Straight bar in tension, ACI 318-19 Table 25.4.2.3 (ψt = ψe = 1), mm."""
    psi_g = 1.0 if _at_most(fy, 420.0) else (1.15 if _at_most(fy, 550.0) else 1.3)
    k = 2.1 if _at_most(db, 20.0) else 1.7
    return max(fy * psi_g / (k * lam * _sqrt_fc(fc)) * db, 300.0)


def hook_size_factor(db: float) -> float:
    """``ψs`` of ACI 318-25 Table 25.4.3.2 by the bar's diameter in mm (No. 9, 11, 14, 18)."""
    return 1.0 if db <= 29.0 else 1.15 if db <= 36.0 else 1.3 if db <= 43.5 else 1.5


def hooked_development_length(
    db: float, fc: float, fy: float, lam: float = 1.0, code: str = "ACI 318-19"
) -> float:
    """Standard hook in tension, 25.4.3.1, mm.

    ACI 318-19 with ``ψe = ψo = 1`` and ``ψr = 1.6``; 318-25 with ``ψe = ψcc = ψr = 1``.
    The latter is ``fy ψs / (50 λ √f'c) db`` in psi, so ``4.15`` in MPa: the ``21`` that
    the SI edition prints is a misprint (it gives a fifth of the length).
    """
    if code == "ACI 318-25":
        ldh = fy * hook_size_factor(db) / (4.15 * lam * _sqrt_fc(fc)) * db
        return max(ldh, 8.0 * db, 150.0)
    psi_c = min(1.0, fc / 105.0 + 0.6)  # Table 25.4.3.2, f'c < 42 MPa
    ldh = float(fy * psi_c * 1.6 / (23.0 * lam * _sqrt_fc(fc)) * db**1.5)
    return max(ldh, 8.0 * db, 150.0)


def compression_development_length(db: float, fc: float, fy: float, lam: float = 1.0) -> float:
    """Bar in compression, ACI 318-19 25.4.9.2 (ψr = 1), mm."""
    return max(0.24 * fy / (lam * _sqrt_fc(fc)) * db, 0.043 * fy * db, 200.0)


def perimeter_sides(ox: float, oy: float, b1: float, b2: float, hx: float, hy: float) -> list[bool]:
    """Which sides of the ``b1`` × ``b2`` punching perimeter at ``(ox, oy)`` lie inside the footing.

    ``[-x, +x, -y, +y]``; a side on the edge within round-off is on the edge (not
    inside), so αs (22.6.5.3) does not change with the unit system.
    """
    tol = LIMIT_TOLERANCE * max(hx, hy)
    return [
        ox - b1 / 2.0 > -hx + tol,
        ox + b1 / 2.0 < hx - tol,
        oy - b2 / 2.0 > -hy + tol,
        oy + b2 / 2.0 < hy - tol,
    ]


# ───────────────────────────── the check ─────────────────────────────
def check_footing(
    footing: Footing,
    service: Sequence[FootingLoad],
    strength: Sequence[FootingLoad],
) -> FootingResult:
    """Every soil check over ``service`` and every ACI check over ``strength``."""
    out = FootingResult()
    _static_checks(footing, out)
    for load in service:
        _service_checks(footing, out, load)
    for load in strength:
        _strength_checks(footing, out, load)
    if not footing.column_bar_tension and any(
        base_actions(footing, load, with_weight=False).n <= 0.0 for load in strength
    ):
        _column_bar_check(footing, out, pulled=True)  # the column pulls: bars in tension
    if not service:
        out._note("No service load: the soil was not checked.")
    if not strength:
        out._note("No strength load: the concrete was not checked.")
    cite_edition(footing.code, out)
    return out


def cite_edition(code: str, out: FootingResult) -> None:
    """The checks written with the clauses of 318-19 cite ``code``."""
    for check in out.checks:
        check.reference = check.reference.replace("ACI 318-19", code)


def _static_checks(f: Footing, out: FootingResult) -> None:
    section_checks(f, out)
    _development_checks(f, out)


def section_checks(f: Any, out: FootingResult) -> None:
    """Depth, minimum steel and spacing of a footing slab (isolated or combined)."""
    d = min(f.d_x, f.d_y)
    out._keep(
        FootingCheck(
            "Minimum depth", MIN_DEPTH / d if d > 0 else math.inf, "ACI 318-19 13.3.1.2",
            f"d = {d:.0f} mm ≥ {MIN_DEPTH:.0f} mm",
        )
    )  # fmt: skip
    rho = min_steel_ratio(f.fy)
    for direction, width in (("x", f.width_y), ("y", f.length_x)):
        as_min = rho * width * f.thickness
        provided = f.steel_area(direction)
        out._keep(
            FootingCheck(
                f"Minimum steel ({direction.upper()} bars)", as_min / provided,
                "ACI 318-19 13.3.3, 24.4.3.2",
                f"As = {provided:.0f} mm², As,min = {as_min:.0f} mm²",
            )
        )  # fmt: skip
    s_max = min(3.0 * f.thickness, 450.0)
    spacing = max(f.bar_x_spacing, f.bar_y_spacing)
    out._keep(
        FootingCheck(
            "Bar spacing", spacing / s_max, "ACI 318-19 7.7.2.3",
            f"s = {spacing:.0f} mm, s,max = {s_max:.0f} mm",
        )
    )  # fmt: skip


def _column_bar_check(f: Footing, out: FootingResult, pulled: bool = False) -> None:
    """The column's bars end in the footing: their development fits in its depth.

    The hook or the bar end rests on the bottom mat, so the depth available is
    ``h - cover - the two bar layers``. ``pulled``: a strength load pulls the
    column up, so its bars are developed in tension with a 90° hook.
    """
    db = f.column_bar
    if db <= 0.0:
        return
    available = f.thickness - f.cover - f.bar_x_diameter - f.bar_y_diameter
    if f.column_bar_tension:
        length = hooked_development_length(db, f.fc, f.fy, f.lam, f.code)
        reference, kind = "ACI 318-19 18.13.2.2, 25.4.3.1", "ldh (90° hook, tension)"
    elif pulled:
        length = hooked_development_length(db, f.fc, f.fy, f.lam, f.code)
        reference, kind = "ACI 318-19 25.4.3.1", "ldh (90° hook, column in tension)"
    else:
        length = compression_development_length(db, f.fc, f.fy, f.lam)
        reference, kind = "ACI 318-19 16.3.5, 25.4.9.2", "ldc (compression)"
    out._keep(
        FootingCheck(
            "Column bars into the footing",
            length / available if available > 0 else math.inf,
            reference,
            f"Ø{format_number(db)}: {kind} = {length:.0f} mm, available {available:.0f} mm",
        )
    )


def _development_checks(f: Footing, out: FootingResult) -> None:
    _column_bar_check(f, out)
    for direction in ("x", "y"):
        db = f.bar_x_diameter if direction == "x" else f.bar_y_diameter
        side, off, flex = (
            (f.length_x, f.offset_x, f.flex_cx or f.cx)
            if direction == "x"
            else (f.width_y, f.offset_y, f.flex_cy or f.cy)
        )
        available = side / 2.0 - abs(off) - flex / 2.0 - f.cover
        ld = development_length(db, f.fc, f.fy, f.lam)
        out._keep(
            FootingCheck(
                f"Development ({direction.upper()} bars)",
                ld / available if available > 0 else math.inf,
                "ACI 318-19 25.4.2.3",
                f"ld = {ld:.0f} mm, available {available:.0f} mm (hooks if short)",
            )
        )


def _service_checks(f: Footing, out: FootingResult, load: FootingLoad) -> None:
    soil_checks(f, out, base_actions(f, load, with_weight=True), load.label)


STRENGTH_UPLIFT = "Uplift under strength loads"
"""A strength load pulls the column up: T against 0.9 × the weight of the footing,
pedestal and fill (the footing does not lift while it holds)."""

TIED_SLIDING = "Sliding of the tied footings"
"""The sliding check of footings joined by tie beams: μ Σ N / |Σ H| of all of them."""


def sliding_check(
    friction: float,
    fs_required: float,
    n: float,
    hx: float,
    hy: float,
    label: str,
    name: str = "Sliding",
) -> FootingCheck:
    """``μ N / H ≥ FS`` under one service resultant (N, H in N)."""
    h = math.hypot(hx, hy)
    fs = friction * n / h if h > 0.0 else math.inf
    return FootingCheck(
        name, fs_required / fs if fs > 0 else math.inf, "μ N / H ≥ FS",
        f"FS = {format_number(fs)} (required {format_number(fs_required)})", label,
    )  # fmt: skip


def soil_checks(f: Any, out: FootingResult, act: BaseActions, label: str) -> None:
    """Uplift, overturning, sliding, bearing and contact under one service resultant.

    ``f`` carries the plan (``length_x``, ``width_y``), ``bearing_allowable``,
    ``friction``, ``fs_overturning`` and ``fs_sliding``.
    """
    load = FootingLoad((0.0, 0.0, 0.0), label=label)
    if act.n <= 0.0:
        out._keep(
            FootingCheck(
                "Uplift of the footing", math.inf, "Equilibrium",
                f"net upward {format_number(-act.n / 1e3)} kN", load.label,
            )
        )  # fmt: skip
        return
    out._keep(FootingCheck("Uplift of the footing", 0.0, "Equilibrium", "", load.label))
    for axis, moment, half in (("X", act.my, f.length_x / 2.0), ("Y", act.mx, f.width_y / 2.0)):
        fs = act.n * half / abs(moment) if abs(moment) > 0.0 else math.inf
        out._keep(
            FootingCheck(
                f"Overturning about {'Y' if axis == 'X' else 'X'}",
                f.fs_overturning / fs if fs > 0 else math.inf,
                "N (B/2) / M ≥ FS",
                f"FS = {format_number(fs)} (required {format_number(f.fs_overturning)})",
                load.label,
            )
        )
    if not getattr(f, "tied", False):
        out._keep(sliding_check(f.friction, f.fs_sliding, act.n, act.hx, act.hy, label))
    pressure = soil_pressure(f.length_x, f.width_y, act.n, act.ex, act.ey)
    if pressure is None:
        out._keep(
            FootingCheck(
                "Soil bearing", math.inf, "Soil report",
                "resultant outside the footing (overturns)", load.label,
            )
        )  # fmt: skip
        return
    q_max = pressure.q_max
    if out.pressure is None or q_max > out.q_max:
        out.pressure, out.pressure_load = pressure, load.label
    out.q_max = max(out.q_max, q_max)
    out._keep(
        FootingCheck(
            "Soil bearing", q_max / f.bearing_allowable, "Soil report (qa)",
            f"q,max = {format_number(q_max * 1e3)} kPa, qa = {format_number(f.bearing_allowable * 1e3)} kPa",
            load.label,
        )
    )  # fmt: skip
    contact = pressure.contact()
    out.contact = min(out.contact, contact)
    out._keep(
        FootingCheck(
            "Soil contact", MIN_CONTACT / contact if contact > 0 else math.inf,
            f"≥ {MIN_CONTACT:.0%} of the footing in contact",
            f"{format_number(contact * 100.0)} % in contact", load.label,
        )
    )  # fmt: skip


TOP_FLEXURE = "Flexure (top bars)"
TOP_SPACING = "Bar spacing (top bars)"


def _top_checks(f: Footing, out: FootingResult, act: BaseActions, held: float, label: str) -> None:
    """The column pulls up and 0.9 × the weight holds the footing down: top bars.

    The soil carries the pull's balance, ``0.9 W - T`` (with the moment), while
    0.9 × the weight of the slab and the fill presses down on the slab, so the
    slab hangs from the column: the moment at the column face is hogging,
    taken by the top bars (ACI 318-19 13.2.7.1, 22.3).
    """
    total = replace(act, n=act.n + held)
    pressure = soil_pressure(f.length_x, f.width_y, total.n, total.ex, total.ey)
    if pressure is None:
        out._keep(
            FootingCheck(
                TOP_FLEXURE, math.inf, "Equilibrium", "resultant outside the footing", label
            )
        )
        return
    pedestal = f.cx * f.cy * f.pedestal_height * f.concrete_weight
    deduct = DEAD_FACTOR_MIN * (f.weight() - pedestal) / f.area
    hx, hy = f.length_x / 2.0, f.width_y / 2.0
    for direction in ("x", "y"):
        if direction == "x":
            width, flex, o, half = f.width_y, f.flex_cx or f.cx, f.offset_x, hx
        else:
            width, flex, o, half = f.length_x, f.flex_cy or f.cy, f.offset_y, hy
        worst = 0.0
        for sign in (1.0, -1.0):
            section = o + sign * flex / 2.0
            lo, hi = (section, half) if sign > 0 else (-half, section)
            if hi <= lo:
                continue
            _force, moment = pressure.strip(direction, lo, hi, section)
            worst = max(worst, deduct * width * (hi - lo) ** 2 / 2.0 - moment)
        if worst <= 0.0:
            continue
        steel = f.top_steel_area(direction)
        if steel <= 0.0:
            out._keep(
                FootingCheck(
                    TOP_FLEXURE, math.inf, "ACI 318-19 13.2.7.1",
                    f"Mu = {format_number(worst / 1e6)} kN·m hogging, no top bars", label,
                )
            )  # fmt: skip
            continue
        phi_mn, phi = flexural_strength(steel, width, f.d_top, f.fc, f.fy)
        out._keep(
            FootingCheck(
                TOP_FLEXURE, worst / phi_mn if phi_mn > 0 else math.inf, "ACI 318-19 13.2.7.1",
                f"Mu = {format_number(worst / 1e6)} kN·m, φMn = {format_number(phi_mn / 1e6)} "
                f"kN·m (φ = {phi:.2f}, {direction.upper()} bars)", label,
            )
        )  # fmt: skip
    if f.top_bar_diameter > 0.0:
        s_max = min(3.0 * f.thickness, 450.0)
        out._keep(
            FootingCheck(
                TOP_SPACING, f.top_bar_spacing / s_max, "ACI 318-19 7.7.2.3",
                f"s = {f.top_bar_spacing:.0f} mm, s,max = {s_max:.0f} mm",
            )
        )  # fmt: skip


def one_way_vc(f: Any, rho: float, d: float) -> float:
    """``Vc / (√f'c b d)`` of a footing: 22.5.5.1 (c), or 13.2.6.2 (a) of ACI 318-25."""
    if f.code == "ACI 318-25":
        return float(0.17 * f.lam)
    return float(min(0.66 * size_effect(d) * f.lam * rho ** (1.0 / 3.0), 0.42 * f.lam))


def one_way_clause(f: Any) -> str:
    return "ACI 318-19 13.2.6.2" if f.code == "ACI 318-25" else "ACI 318-19 22.5.5.1"


def punching_size_effect(f: Any) -> float | None:
    """``λs`` of the punching of a footing: 1 with ACI 318-25 (13.2.6.2 (b)), None = by its d."""
    return 1.0 if f.code == "ACI 318-25" else None


def _strength_checks(f: Footing, out: FootingResult, load: FootingLoad) -> None:
    act = base_actions(f, load, with_weight=False)
    if act.n <= 0.0:
        held = DEAD_FACTOR_MIN * f.weight()
        out._keep(
            FootingCheck(
                STRENGTH_UPLIFT, -act.n / held if held > 0.0 else math.inf,
                f"T ≤ {DEAD_FACTOR_MIN:g} W",
                f"T = {format_number(-act.n / 1e3)} kN, {DEAD_FACTOR_MIN:g} W = "
                f"{format_number(held / 1e3)} kN", load.label,
            )
        )  # fmt: skip
        if held > -act.n:
            _top_checks(f, out, act, held, load.label)
        return
    pressure = soil_pressure(f.length_x, f.width_y, act.n, act.ex, act.ey)
    weight, deduct = 0.0, 0.0
    if pressure is None:
        # The column's reaction alone falls outside the footing (a large base
        # moment): the soil also carries the factored weight above it, which then
        # pushes down on the slab again. Pressure from the total, minus the
        # weight of the footing and the fill spread on its plan.
        weight = DEAD_FACTOR_MIN * f.weight()
        pedestal = f.cx * f.cy * f.pedestal_height * f.concrete_weight
        deduct = DEAD_FACTOR_MIN * (f.weight() - pedestal) / f.area
        total = replace(act, n=act.n + weight)
        pressure = soil_pressure(f.length_x, f.width_y, total.n, total.ex, total.ey)
        if pressure is None:
            out._keep(
                FootingCheck(
                    "Factored soil pressure", math.inf, "Equilibrium",
                    "resultant outside the footing", load.label,
                )
            )  # fmt: skip
            return
        out._note(
            "Under some strength loads the column's reaction alone falls outside the "
            f"footing: the factored pressure includes {DEAD_FACTOR_MIN:g} × the weight of "
            "the footing, pedestal and fill, which loads the slab back."
        )
    hx, hy = f.length_x / 2.0, f.width_y / 2.0
    ox, oy = f.offset_x, f.offset_y
    sqrt_fc = _sqrt_fc(f.fc)

    # One-way shear and flexure, each direction and side.
    for direction in ("x", "y"):
        if direction == "x":
            d, width, flex, o, half = f.d_x, f.width_y, f.flex_cx or f.cx, ox, hx
        else:
            d, width, flex, o, half = f.d_y, f.length_x, f.flex_cy or f.cy, oy, hy
        As = f.steel_area(direction)
        vc = one_way_vc(f, As / (width * d), d) * sqrt_fc * width * d
        worst_v, worst_m = 0.0, 0.0
        for sign in (1.0, -1.0):
            # 13.2.7.2: shear is measured from the section of 13.2.7.1.
            section_v = o + sign * (flex / 2.0 + d)
            section_m = o + sign * flex / 2.0
            for section, kind in ((section_v, "v"), (section_m, "m")):
                lo, hi = (section, half) if sign > 0 else (-half, section)
                if hi <= lo:
                    continue
                force, moment = pressure.strip(direction, lo, hi, section)
                if deduct:
                    force -= deduct * width * (hi - lo)
                    moment -= deduct * width * (hi - lo) ** 2 / 2.0
                if kind == "v":
                    worst_v = max(worst_v, force)
                else:
                    worst_m = max(worst_m, moment)
        label = direction.upper()
        out._keep(
            FootingCheck(
                f"One-way shear ({label} direction)", worst_v / (PHI_SHEAR * vc),
                one_way_clause(f),
                f"Vu = {format_number(worst_v / 1e3)} kN, φVc = {format_number(PHI_SHEAR * vc / 1e3)} kN", load.label,
            )
        )  # fmt: skip
        phi_mn, phi = flexural_strength(As, width, d, f.fc, f.fy)
        out._keep(
            FootingCheck(
                f"Flexure ({label} bars)", worst_m / phi_mn, "ACI 318-19 13.2.7.1, 22.2",
                f"Mu = {format_number(worst_m / 1e6)} kN·m, φMn = {format_number(phi_mn / 1e6)} kN·m (φ = {phi:.2f})",
                load.label,
            )
        )  # fmt: skip
        long_side, short_side = max(f.length_x, f.width_y), min(f.length_x, f.width_y)
        short_bars = "y" if f.width_y < f.length_x else "x"
        if direction == short_bars and long_side > short_side * (1.0 + 1e-9):
            beta = long_side / short_side
            need = max(required_steel(worst_m, width, d, f.fc, f.fy),
                       min_steel_ratio(f.fy) * width * f.thickness)  # fmt: skip
            band = need * 2.0 / (beta + 1.0)
            in_band = As * short_side / long_side
            out._keep(
                FootingCheck(
                    f"Short-direction band ({label} bars)", band / in_band,
                    "ACI 318-19 13.3.3.3",
                    f"band {short_side:.0f} mm needs {band:.0f} mm², has {in_band:.0f} mm²",
                    load.label,
                )
            )  # fmt: skip

    # Two-way shear around the footprint.
    d = (f.d_x + f.d_y) / 2.0
    # 13.2.7.2: the d/2 perimeter is measured from the section of 13.2.7.1 (halfway
    # to the base plate's edge under a steel column), not from the plate's edge.
    load_x, load_y = f.flex_cx or f.cx, f.flex_cy or f.cy
    b1, b2 = load_x + d, load_y + d
    x0, x1 = max(ox - b1 / 2.0, -hx), min(ox + b1 / 2.0, hx)
    y0, y1 = max(oy - b2 / 2.0, -hy), min(oy + b2 / 2.0, hy)
    sides = perimeter_sides(ox, oy, b1, b2, hx, hy)
    b0 = (sides[0] + sides[1]) * (y1 - y0) + (sides[2] + sides[3]) * (x1 - x0)
    if sum(sides) >= 2 and b0 > 0.0:
        alpha_s = {4: 40.0, 3: 30.0, 2: 20.0}[sum(sides)]
        beta = max(load_x, load_y) / min(load_x, load_y)
        vc = two_way_shear.punching_vc(f.fc, d, b0, beta, alpha_s, f.lam, punching_size_effect(f))
        # With the weight: column + pedestal - (soil - weight of the slab) inside.
        inside = pressure.force(x0, x1, y0, y1) - deduct * (x1 - x0) * (y1 - y0)
        vu_force = act.n + weight - deduct * f.area - inside
        vu = vu_force / (b0 * d)
        mx, my = top_moments(f, load)
        if sum(sides) == 4:
            for moment, span, across in ((my, b1, b2), (mx, b2, b1)):
                critical = two_way_shear.critical_section(span - d, across - d, d, "interior")
                vu += critical.gamma_v * abs(moment) * critical.c_ab / critical.jc
        elif abs(mx) + abs(my) > 1e-9 * max(act.n, 1.0) * max(f.cx, f.cy):
            out._note(
                "The punching perimeter reaches the footing's edge: its shear is checked, the "
                "transfer of the column moment by eccentric shear (8.4.4.2) is not."
            )
        out._keep(
            FootingCheck(
                "Two-way shear (punching)", vu / (PHI_SHEAR * vc), "ACI 318-19 22.6.5.2, 8.4.4.2",
                f"vu = {format_number(vu)} MPa, φvc = {format_number(PHI_SHEAR * vc)} MPa (b0 = {b0:.0f} mm, αs = {format_number(alpha_s)})",
                load.label,
            )
        )  # fmt: skip
    else:
        out._note("The punching perimeter does not fit in the footing: one-way shear governs.")

    # Bearing of the footprint on the footing.
    a1 = f.cx * f.cy
    r_plan = min(2.0 * (hx - abs(ox)) / f.cx, 2.0 * (hy - abs(oy)) / f.cy)
    r_depth = min((f.cx + 4.0 * f.thickness) / f.cx, (f.cy + 4.0 * f.thickness) / f.cy)
    root = min(max(min(r_plan, r_depth), 1.0), 2.0)
    bearing = PHI_BEARING * 0.85 * f.fc * a1 * root
    out._keep(
        FootingCheck(
            "Bearing on the footing", act.n / bearing, "ACI 318-19 22.8",
            f"Pu = {format_number(act.n / 1e3)} kN, φBn = {format_number(bearing / 1e3)} kN", load.label,
        )
    )  # fmt: skip


# ───────────────────────────── sizing ─────────────────────────────
SOIL_CHECKS = ("Soil bearing", "Soil contact", "Overturning about X", "Overturning about Y")
SHEAR_CHECKS = (
    "One-way shear (X direction)",
    "One-way shear (Y direction)",
    "Two-way shear (punching)",
    "Minimum depth",
)
BAR_DIAMETERS = (12.0, 16.0, 20.0, 25.0, 32.0)


def _ok(result: FootingResult, names: Sequence[str], limit: float) -> bool:
    return all(result.ratio(name) <= limit for name in names)


def _steel_ok(result: FootingResult, limit: float, *, top: bool = False) -> bool:
    """The bottom bars' checks (or, with ``top``, the top bars') within ``limit``."""
    return all(
        c.ratio <= limit
        for c in result.checks
        if c.name.startswith(("Flexure", "Minimum steel", "Short-direction", "Bar spacing"))
        and ("(top bars)" in c.name) == top
    )


def _top_bars(trial: Footing, strength: Sequence[FootingLoad], limit: float) -> Footing | None:
    """``trial`` with the lightest top bars that pass, itself when none are needed."""
    if _steel_ok(check_footing(trial, [], strength), limit, top=True):
        return trial
    for db in BAR_DIAMETERS:
        top = int(min(3.0 * trial.thickness, 450.0) // 25) * 25
        for spacing in range(top, 74, -25):
            found = replace(trial, top_bar_diameter=db, top_bar_spacing=float(spacing))
            if _steel_ok(check_footing(found, [], strength), limit, top=True):
                return found
    return None


def size_footing(
    footing: Footing,
    service: Sequence[FootingLoad],
    strength: Sequence[FootingLoad],
    *,
    limit: float = 1.0,
    step: float = 50.0,
    max_side: float = 8000.0,
) -> Footing | None:
    """The smallest footing (plan, then thickness, then bars) passing every check.

    The plan grows in ``step`` keeping the aspect ratio, the thickness from 300 mm
    in ``step``, then the bars: the largest spacing (multiple of 25 mm) of the
    smallest diameter that passes. None when no footing up to ``max_side`` does.
    """
    aspect = footing.width_y / footing.length_x
    min_side = max(footing.cx, footing.cy) + 2.0 * step

    def plan(base: Footing, length: float) -> Footing:
        width = max(round(length * aspect / step) * step, step)
        return replace(base, length_x=length, width_y=width)

    def bars_for(base: Footing) -> Footing | None:
        for db in BAR_DIAMETERS:
            top = int(min(3.0 * base.thickness, 450.0) // 25) * 25
            for spacing in range(top, 74, -25):
                trial = replace(
                    base,
                    bar_x_diameter=db, bar_x_spacing=float(spacing),
                    bar_y_diameter=db, bar_y_spacing=float(spacing),
                )  # fmt: skip
                if _steel_ok(check_footing(trial, [], strength), limit):
                    return _top_bars(trial, strength, limit)
        return None

    length = max(round(min_side / step) * step, step)
    thickness = 300.0
    while length <= max_side and thickness <= 3000.0:
        trial = plan(footing, length).with_thickness(thickness)
        if not _ok(check_footing(trial, service, []), SOIL_CHECKS, limit):
            length += step
            continue
        if not _ok(check_footing(trial, [], strength), SHEAR_CHECKS, limit):
            thickness += step
            continue
        bars = bars_for(trial)
        if bars is None:
            thickness += step
            continue
        final = check_footing(bars, service, strength)
        if final.governing is None or final.governing.ratio <= limit:
            return bars
        failing = {c.name for c in final.checks if c.ratio > limit}
        if any(
            name.startswith(("Development", "Bearing", "Sliding", "Overturning", "Uplift"))
            for name in failing
        ):
            length += step
        else:
            thickness += step
    return None


# ───────────────────────────── project data ─────────────────────────────
class FootingDesign(BaseModel):
    """The isolated footing under one support, as a project saves it (project units).

    ``column_x`` by ``column_y`` is what sits on the footing: the pedestal when
    ``pedestal_height > 0``, else the column, or the steel column's base plate.
    ``steel_x`` and ``steel_y`` are the steel column's own size on that plate:
    with them the moment is taken halfway between the column and the plate edge
    (ACI 318-19 13.2.7.1). Unit weights are force per length³.
    """

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)

    node_id: PositiveInt
    length_x: PositiveFloat
    width_y: PositiveFloat
    thickness: PositiveFloat
    offset_x: float = 0.0
    offset_y: float = 0.0
    column_x: PositiveFloat
    column_y: PositiveFloat
    steel_x: PositiveFloat | None = None
    steel_y: PositiveFloat | None = None
    pedestal_height: float = Field(default=0.0, ge=0.0)
    soil_cover: float = Field(default=0.0, ge=0.0)
    fc: PositiveFloat
    fy: PositiveFloat
    lam: float = Field(default=1.0, gt=0.0, le=1.0)
    cover: PositiveFloat
    bar_x_diameter: PositiveFloat
    bar_x_spacing: PositiveFloat
    bar_y_diameter: PositiveFloat
    bar_y_spacing: PositiveFloat
    concrete_weight: PositiveFloat
    soil_weight: PositiveFloat
    bearing_allowable: PositiveFloat
    friction: PositiveFloat = 0.45
    fs_overturning: PositiveFloat = 1.5
    fs_sliding: PositiveFloat = 1.5
    depth: float = Field(default=0.0, ge=0.0)
    """Df, the support to the underside, kept when the footing is sized (0 = free)."""
    tied: bool = False
    """Joined to the other tied footings by tie beams: sliding is checked on all
    of them together (μ Σ N / |Σ H|), not on this footing alone."""
    top_bar_diameter: float = Field(default=0.0, ge=0.0)
    """Top bars, the same both ways (0 = none): where a column pulls up."""
    top_bar_spacing: PositiveFloat = 0.2
    support_at_base: bool = False
    """The support node is the underside of the footing: the model has the
    pedestal (a member from the column base down to it), so its reaction is
    already there. ``depth`` stays the column base to the underside."""

    serialize_without_defaults = omit_when_default(
        "depth", "tied", "top_bar_diameter", "top_bar_spacing", "support_at_base"
    )

    def plate_support_area(self) -> float:
        """A2 this footing gives a base plate on it: the pedestal top, else the footing plan.

        The concrete under the plate is at most this; AISC J8 caps the benefit at
        ``√(A2/A1) ≤ 2``.
        """
        if self.pedestal_height > 0.0:
            return self.column_x * self.column_y
        return self.length_x * self.width_y
