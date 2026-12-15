"""ASCE 41-23 Nonlinear Static Procedure: the idealized curve and the target displacement.

What Section 7.4.3 asks of a pushover curve (base shear against the roof
displacement of the control node), from the text of ASCE/SEI 41-23:

- **7.4.3.2.5, Figure 7-3**: the curve is replaced by a bilinear one. The first
  segment starts at the origin with the effective stiffness ``Ke``, the secant
  at 60 % of the effective yield strength ``Vy``; the second goes from
  ``(Δy, Vy)`` to the point ``(Δd, Vd)`` of the curve at the target
  displacement or at the maximum base shear, whichever is less, with ``Vy``
  chosen so that the areas above and below the curve balance (equal areas up
  to ``Δd``); ``Vy`` is never above the largest base shear. A third segment,
  ``α2 Ke``, joins ``(Δd, Vd)`` to where the curve has fallen to ``0.6 Vy``.
- **7.4.3.2.6, Eq. 7-28**: ``Te = Ti √(Ki / Ke)``.
- **7.4.3.3.2, Eq. 7-29**: ``δt = C0 C1 C2 Sa Te² g / (4π²)``, with
  ``C1 = 1 + (μ - 1) / (a Te²)`` (7-30; ``a`` = 130, 90 or 60 for site class
  A-B, C or D-F; ``Te`` not below 0.2 s; 1.0 above 1.0 s),
  ``C2 = 1 + ((μ - 1) / Te)² / 800`` (7-31; 1.0 above 0.7 s),
  ``μstrength = Sa / (Vy / W) · Cm`` (7-32), ``C0`` from Table 7-5 (or the
  first mode, Γ φ at the control node) and ``Cm`` from Table 7-4 (1.0 above
  T = 1.0 s).
- **Eq. 7-33 and 7-34**: with a negative post-yield slope, the NSP is allowed
  only while ``μstrength ≤ μmax = Δd/Δy + |αe|^(-h)/4``, ``h = 1 + 0.15 ln Te``,
  ``αe = αPΔ + λ (α2 - αPΔ)``, ``λ`` = 0.8 where SX1 ≥ 0.6 g for BSE-2N, else 0.2.

``δt`` depends on ``Ke`` through ``Te`` and ``Ke`` on ``Δd`` through the
balance of areas, so :func:`target_displacement` repeats the two until ``δt``
stops moving. ``μstrength`` below 1 (an elastic building) gives C1 = C2 = 1.

Pure: numpy only, any consistent units (``g`` in the curve's length units per
second squared).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

import numpy as np

#: Table 7-5 (ASCE 41-23): C0 by the number of stories (1, 2, 3, 5, 10+).
C0_STORIES = (1.0, 2.0, 3.0, 5.0, 10.0)
C0_TABLE: dict[str, tuple[float, ...]] = {
    "shear_triangular": (1.0, 1.2, 1.2, 1.3, 1.3),
    "shear_uniform": (1.0, 1.15, 1.2, 1.2, 1.2),
    "other": (1.0, 1.2, 1.3, 1.4, 1.5),
}
C0Kind = Literal["shear_triangular", "shear_uniform", "other"]

#: Table 7-4 (ASCE 41-23): Cm for three stories or more (1.0 for one or two).
CM_TABLE: dict[str, float] = {
    "concrete_moment_frame": 0.9,
    "concrete_shear_wall": 0.8,
    "concrete_pier_spandrel": 0.8,
    "steel_moment_frame": 0.9,
    "steel_cbf": 0.9,
    "steel_ebf": 0.9,
    "other": 1.0,
}

#: Site class factor ``a`` of Eq. 7-30.
SITE_FACTOR = {"A": 130.0, "B": 130.0, "C": 90.0, "D": 60.0, "E": 60.0, "F": 60.0}


def c0_from_table(stories: int, kind: C0Kind = "other") -> float:
    """C0 of Table 7-5, linearly interpolated between the tabulated story counts."""
    return float(np.interp(max(1, stories), C0_STORIES, C0_TABLE[kind]))


def cm_from_table(stories: int, system: str = "other", period: float = 0.0) -> float:
    """Cm of Table 7-4: 1.0 for one or two stories and for T above 1.0 s."""
    if stories <= 2 or period > 1.0:
        return 1.0
    return CM_TABLE.get(system, 1.0)


@dataclass(frozen=True)
class Bilinear:
    """The idealized curve of Figure 7-3."""

    ke: float
    vy: float
    dy: float
    dd: float
    vd: float
    alpha1: float
    """Positive post-yield slope ratio (of Ke)."""
    alpha2: float | None
    """Negative post-yield slope ratio, or None where the curve never falls to 0.6 Vy."""
    d60: float | None
    """Displacement at which the curve has fallen to 0.6 Vy past Δd."""

    def points(self) -> list[tuple[float, float]]:
        out = [(0.0, 0.0), (self.dy, self.vy), (self.dd, self.vd)]
        if self.d60 is not None:
            out.append((self.d60, 0.6 * self.vy))
        return out


@dataclass
class TargetDisplacement:
    """Every quantity of Eq. 7-29, and how it was reached."""

    delta_t: float
    curve: Bilinear
    ti: float
    ki: float
    te: float
    sa: float
    """Spectral acceleration at Te, in g."""
    c0: float
    c1: float
    c2: float
    cm: float
    mu_strength: float
    weight: float
    mu_max: float | None = None
    iterations: int = 0
    notes: list[str] = field(default_factory=list)

    @property
    def permitted(self) -> bool:
        """False where μstrength exceeds μmax (Eq. 7-33): the NSP is not permitted."""
        return self.mu_max is None or self.mu_strength <= self.mu_max


def _area(disp: np.ndarray, shear: np.ndarray, upto: float) -> float:
    """Area under the curve from 0 to ``upto`` (trapezoids, curve interpolated at ``upto``)."""
    inside = disp < upto
    x = np.append(disp[inside], upto)
    y = np.append(shear[inside], np.interp(upto, disp, shear))
    return float(np.sum(0.5 * (y[1:] + y[:-1]) * np.diff(x)))


def _first_reaching(disp: np.ndarray, shear: np.ndarray, value: float) -> float:
    """Displacement where the curve first reaches ``value`` (linear between points)."""
    k = int(np.argmax(shear >= value))
    if k == 0:
        return float(disp[0])
    x0, x1, y0, y1 = disp[k - 1], disp[k], shear[k - 1], shear[k]
    return float(x0 + (value - y0) * (x1 - x0) / (y1 - y0)) if y1 != y0 else float(x1)


def _monotone(disp: np.ndarray, shear: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The curve from the origin, in the push direction, with strictly increasing displacement.

    Each array takes the sign of its own largest value, so a base shear summed
    from the reactions (opposite to the push) reads as positive too.
    """
    d, v = np.asarray(disp, float), np.asarray(shear, float)
    d = d if d[np.argmax(np.abs(d))] >= 0 else -d
    v = v if v[np.argmax(np.abs(v))] >= 0 else -v
    keep = np.concatenate(([True], np.diff(np.maximum.accumulate(d)) > 0))
    d, v = d[keep], v[keep]
    if d[0] != 0.0:
        d, v = np.concatenate(([0.0], d)), np.concatenate(([0.0], v))
    return d, v


def idealize(disp: np.ndarray, shear: np.ndarray, delta_d: float) -> Bilinear:
    """The bilinear curve of 7.4.3.2.5 with its second segment ending at ``delta_d``.

    ``delta_d`` is clipped to the displacement of the largest base shear and to
    the end of the curve.
    """
    d, v = _monotone(disp, shear)
    peak = int(np.argmax(v))
    dd = min(max(delta_d, d[1]), float(d[peak]))
    vd = float(np.interp(dd, d, v))
    area = _area(d, v, dd)
    vmax = float(v[peak])

    def mismatch(vy: float) -> tuple[float, float, float]:
        ke = 0.6 * vy / max(_first_reaching(d, v, 0.6 * vy), 1e-300)
        dy = vy / ke
        bilinear = 0.5 * vy * dy + 0.5 * (vy + vd) * (dd - dy) if dy < dd else 0.5 * vd * dd
        return bilinear - area, ke, dy

    lo, hi = 1e-9 * vmax, vmax
    if mismatch(hi)[0] <= 0.0:
        vy = hi  # 7.4.3.2.5: Vy is never above the largest base shear
    else:
        for _ in range(200):
            mid = 0.5 * (lo + hi)
            if mismatch(mid)[0] > 0.0:
                hi = mid
            else:
                lo = mid
            if hi - lo <= 1e-12 * vmax:
                break
        vy = 0.5 * (lo + hi)
    _, ke, dy = mismatch(vy)
    dy = min(dy, dd)
    alpha1 = (vd - vy) / (dd - dy) / ke if dd > dy else 0.0
    past = np.nonzero((d > dd) & (v <= 0.6 * vy))[0]
    d60 = alpha2 = None
    if past.size:
        k = int(past[0])
        x0, x1, y0, y1 = d[k - 1], d[k], v[k - 1], v[k]
        d60 = float(x0 + (0.6 * vy - y0) * (x1 - x0) / (y1 - y0)) if y1 != y0 else float(x1)
        alpha2 = (0.6 * vy - vd) / (d60 - dd) / ke
    return Bilinear(ke, vy, dy, dd, vd, alpha1, alpha2, d60)


def initial_stiffness(disp: np.ndarray, shear: np.ndarray, fraction: float = 0.1) -> float:
    """``Ki``: the secant of the curve at ``fraction`` of its largest base shear."""
    d, v = _monotone(disp, shear)
    return float(fraction * v.max() / max(_first_reaching(d, v, fraction * v.max()), 1e-300))


def _c1_c2(mu: float, te: float, a: float) -> tuple[float, float]:
    excess = max(mu - 1.0, 0.0)
    t1 = min(max(te, 0.2), 1.0)
    c1 = 1.0 if te > 1.0 else 1.0 + excess / (a * t1 * t1)
    c2 = 1.0 if te > 0.7 else 1.0 + (excess / te) ** 2 / 800.0
    return c1, c2


def target_displacement(
    disp: np.ndarray,
    shear: np.ndarray,
    *,
    ti: float,
    sa: Callable[[float], float],
    weight: float,
    g: float,
    c0: float,
    cm: float,
    site_class: str = "D",
    ki: float | None = None,
    alpha_pdelta: float = 0.0,
    near_field: bool = False,
    tolerance: float = 1e-6,
) -> TargetDisplacement:
    """Eq. 7-29 on a pushover curve, iterated with the idealization of 7.4.3.2.5.

    ``sa(T)`` is the spectral acceleration in g at ``T`` (the BSE spectrum at the
    building's damping), ``weight`` the effective seismic weight in the
    curve's force units, ``ki`` the elastic stiffness (default: the curve's own
    initial secant), ``alpha_pdelta`` the P-Δ slope ratio of Eq. 7-34 and
    ``near_field`` whether SX1 ≥ 0.6 g (λ = 0.8).
    """
    d, v = _monotone(disp, shear)
    if v.max() <= 0.0:
        raise ValueError("The pushover curve has no positive base shear.")
    k_init = ki if ki is not None else initial_stiffness(d, v)
    a = SITE_FACTOR[site_class.upper()]
    delta = float(d[int(np.argmax(v))])
    notes: list[str] = []
    iterations = 0
    for step in range(1, 101):
        iterations = step
        curve = idealize(d, v, delta)
        te = ti * math.sqrt(k_init / curve.ke)
        s = float(sa(te))
        mu = s / (curve.vy / weight) * cm
        c1, c2 = _c1_c2(mu, te, a)
        new = c0 * c1 * c2 * s * te * te / (4.0 * math.pi**2) * g
        if abs(new - delta) <= tolerance * max(abs(new), 1e-300):
            delta = new
            break
        delta = new
    else:
        notes.append("δt did not settle in 100 iterations; the last value is reported.")
    if delta > d[-1]:
        notes.append(
            "δt is beyond the end of the pushover: push further to read the "
            "components at the target displacement."
        )
    mu_max = None
    if curve.alpha2 is not None:
        lam = 0.8 if near_field else 0.2
        alpha_e = alpha_pdelta + lam * (curve.alpha2 - alpha_pdelta)
        h = 1.0 + 0.15 * math.log(te)
        if alpha_e != 0.0:
            mu_max = curve.dd / curve.dy + abs(alpha_e) ** (-h) / 4.0
            if mu > mu_max:
                notes.append(
                    f"μstrength = {mu:.3g} exceeds μmax = {mu_max:.3g} (Eq. 7-33): "
                    "the NSP is not permitted; use the NDP."
                )
    return TargetDisplacement(
        delta_t=delta,
        curve=curve,
        ti=ti,
        ki=k_init,
        te=te,
        sa=s,
        c0=c0,
        c1=c1,
        c2=c2,
        cm=cm,
        mu_strength=mu,
        weight=weight,
        mu_max=mu_max,
        iterations=iterations,
        notes=notes,
    )
