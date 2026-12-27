"""TIA-222-H earthquake on telecom structures (section 2.7): the equivalent lateral force.

A port of the seismic functions of openXtorre (``src/calc.rs``: ``coef_sitio``,
``sds_sd1``, ``importancia_sismo``, ``coef_sismico``, ``exponente_ke`` and
``sismo_equivalente``), pinned against its own Rust functions
(``tests/data/tia222_seismic_openxtorre.json``).

* :func:`site_coefficients` - ``Fa`` and ``Fv`` of tables 2-11 and 2-12 by
  site class A to E, interpolated in ``Ss`` and ``S1``; class D taken by
  default (no geotechnical data) has ``Fa`` at least 1.2. Class E with
  ``Ss >= 1.0`` and class F need a site study (2.7.4.1): class E is used as a
  reference;
* :func:`design_accelerations` - ``SDS = 2/3 Fa Ss`` (not less than ``SD1``) and
  ``SD1 = 2/3 Fv S1``;
* :func:`seismic_importance` - ``Ie`` of table 2-3: 1.0, 1.25 in risk category
  III, 1.5 in IV;
* :func:`seismic_coefficient` - ``Cs`` of 2.7.7.1.1 with ``R`` = 3.0 for a
  lattice and 1.5 for a pole: ``SDS Ie / R``, at most ``SD1 Ie / (T R)`` (or
  ``SD1 TL Ie / (T² R)`` past ``TL``), at least ``0.044 SDS Ie`` and 0.03, and
  ``0.8 S1 Ie / R`` when ``S1 >= 0.6``;
* :func:`distribution_exponent` - ``ke`` of 2.7.7.1.2, 1 up to 0.5 s, 2 from
  2.5 s, linear in between;
* :func:`lattice_period`, :func:`guyed_period` and :func:`rayleigh_period` -
  the fundamental period: the formula of 2.7.7.1.3.2 for a self-supporting
  lattice, ``h^0.75 / 122`` (h in ft) of 2.7.7.1.3.4 for a guyed mast, and
  Rayleigh's quotient from the deflections under the weights applied
  sideways (openXtorre takes it from its 3D model, 2.7.7.1.3.1);
* :func:`lateral_forces` - ``Fsz = Vs Wz z^ke / Σ W z^ke`` with ``Vs = Cs W``.

The combinations are 2.3.2: ``(1.2 + 0.2 SDS) D + 1.0 Eh`` and
``(0.9 - 0.2 SDS) D + 1.0 Eh`` (``Ev = 0.2 SDS D``).

⚠ The clause numbers and the coefficients follow openXtorre; they have not
been read again here against the text of TIA-222-H, which is not on hand.

Pure: no Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

#: Site classes A to E, in the order of the tables.
SITE_CLASSES = ("A", "B", "C", "D", "E")

_SS = (0.25, 0.5, 0.75, 1.0, 1.25, 1.5)
_FA = (
    (0.8,) * 6,
    (0.9,) * 6,
    (1.3, 1.3, 1.2, 1.2, 1.2, 1.2),
    (1.6, 1.4, 1.2, 1.1, 1.0, 1.0),
    (2.4, 1.7, 1.3, 1.3, 1.3, 1.3),
)
_S1 = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6)
_FV = (
    (0.8,) * 6,
    (0.8,) * 6,
    (1.5, 1.5, 1.5, 1.5, 1.5, 1.4),
    (2.4, 2.2, 2.0, 1.9, 1.8, 1.7),
    (4.2, 3.3, 2.8, 2.4, 2.2, 2.0),
)

#: R of 2.7.7.1.1: a lattice structure and a pole.
R_LATTICE = 3.0
R_POLE = 1.5


@dataclass(frozen=True)
class TowerSeismic:
    """The TIA-222-H earthquake of the site."""

    ss: float
    """Ss, the mapped short-period spectral acceleration, g."""
    s1: float
    """S1, the mapped 1-second spectral acceleration, g."""
    site_class: str = "D"
    """A to E."""
    default_site: bool = True
    """Class D taken without geotechnical data (Fa at least 1.2)."""
    risk_category: int = 2
    tl: float = 8.0
    """Long-period transition TL, s."""
    period: float | None = None
    """Fundamental period, s; None: the plan computes it."""


def _interpolate(xs: Sequence[float], ys: Sequence[float], x: float) -> float:
    if x <= xs[0]:
        return ys[0]
    for k in range(1, len(xs)):
        if x <= xs[k]:
            return ys[k - 1] + (ys[k] - ys[k - 1]) * (x - xs[k - 1]) / (xs[k] - xs[k - 1])
    return ys[-1]


def _site_index(site_class: str) -> int:
    if site_class not in SITE_CLASSES:
        raise ValueError("The site class is A, B, C, D or E.")
    return SITE_CLASSES.index(site_class)


def site_coefficients(
    site_class: str, ss: float, s1: float, *, default_site: bool = False
) -> tuple[float, float]:
    """``(Fa, Fv)`` of tables 2-11 and 2-12."""
    k = _site_index(site_class)
    fa = _interpolate(_SS, _FA[k], ss)
    if k == 3 and default_site:
        fa = max(fa, 1.2)
    return fa, _interpolate(_S1, _FV[k], s1)


def design_accelerations(
    site_class: str, ss: float, s1: float, *, default_site: bool = False
) -> tuple[float, float]:
    """``(SDS, SD1)`` of 2.7.5, g; ``SDS`` not less than ``SD1``."""
    fa, fv = site_coefficients(site_class, ss, s1, default_site=default_site)
    sd1 = 2.0 / 3.0 * fv * s1
    return max(2.0 / 3.0 * fa * ss, sd1), sd1


def seismic_importance(risk_category: int) -> float:
    """``Ie`` of table 2-3."""
    if risk_category not in (1, 2, 3, 4):
        raise ValueError("The risk category is 1, 2, 3 or 4.")
    return {3: 1.25, 4: 1.5}.get(risk_category, 1.0)


def seismic_coefficient(
    sds: float,
    sd1: float,
    s1: float,
    period: float,
    *,
    importance: float = 1.0,
    pole: bool = False,
    tl: float = 8.0,
) -> float:
    """``Cs`` of 2.7.7.1.1 at ``period`` (s)."""
    r = R_POLE if pole else R_LATTICE
    t = max(period, 1e-3)
    top = sd1 * importance / (t * r) if t <= tl else sd1 * tl * importance / (t * t * r)
    cs = max(min(sds * importance / r, top), 0.044 * sds * importance, 0.03)
    if s1 >= 0.6:
        cs = max(cs, 0.8 * s1 * importance / r)
    return cs


def distribution_exponent(period: float) -> float:
    """``ke`` of 2.7.7.1.2."""
    return min(max(1.0 + (period - 0.5) / 2.0, 1.0), 2.0)


def lattice_period(
    height_ft: float,
    mean_width_ft: float,
    base_width_ft: float,
    weight: float,
    top_weight: float,
) -> float:
    """Period of a self-supporting lattice by 2.7.7.1.3.2, s.

    ``mean_width_ft`` is the average width over the height; ``weight`` the
    whole weight and ``top_weight`` the part in the top 5 % of the height, in
    any one unit.
    """
    w1 = weight * ((mean_width_ft / max(base_width_ft, 1e-9)) ** 2 + 0.15)
    frequency = 4540.0 * mean_width_ft / (height_ft * height_ft) * math.sqrt(w1 / (w1 + top_weight))
    return 1.0 / frequency


def guyed_period(height_ft: float) -> float:
    """Period of a guyed mast by 2.7.7.1.3.4, s."""
    return math.pow(height_ft, 0.75) / 122.0


def rayleigh_period(weights: Sequence[float], deflections: Sequence[float], g: float) -> float:
    """``2π √(Σ W δ² / (g Σ W δ))``: the deflections ``δ`` under the weights applied sideways."""
    num = sum(w * d * d for w, d in zip(weights, deflections, strict=True))
    den = sum(w * d for w, d in zip(weights, deflections, strict=True))
    if den <= 0.0:
        raise ValueError("The weights do not move the structure sideways.")
    return 2.0 * math.pi * math.sqrt(num / (g * den))


def cantilever_deflections(
    levels: Sequence[float], stiffness: Sequence[float], forces: Sequence[float]
) -> list[float]:
    """Deflections at ``levels`` of a cantilever fixed at ``levels[0]``.

    ``stiffness[k]`` is the ``EI`` between ``levels[k]`` and ``levels[k+1]``;
    ``forces[k]`` the lateral force at ``levels[k]``. Bending only: the moment
    is linear in each segment, so its rotation and deflection are exact.
    """
    n = len(levels)
    moment = [0.0] * n
    for k in range(n):
        moment[k] = sum(forces[j] * (levels[j] - levels[k]) for j in range(k + 1, n))
    rotation, deflection = [0.0] * n, [0.0] * n
    for k in range(n - 1):
        h = levels[k + 1] - levels[k]
        m0, m1, ei = moment[k], moment[k + 1], stiffness[k]
        rotation[k + 1] = rotation[k] + (m0 + m1) / 2.0 * h / ei
        deflection[k + 1] = deflection[k] + rotation[k] * h + (2.0 * m0 + m1) * h * h / (6.0 * ei)
    return deflection


def lateral_forces(
    heights: Sequence[float], weights: Sequence[float], base_shear: float, exponent: float
) -> list[float]:
    """``Fsz`` at each weight: ``Vs Wz z^ke / Σ W z^ke`` (``z`` above the base)."""
    shares = [w * math.pow(max(z, 0.0), exponent) for z, w in zip(heights, weights, strict=True)]
    total = max(sum(shares), 1e-12)
    return [base_shear * s / total for s in shares]


__all__ = [
    "R_LATTICE",
    "R_POLE",
    "SITE_CLASSES",
    "TowerSeismic",
    "cantilever_deflections",
    "design_accelerations",
    "distribution_exponent",
    "guyed_period",
    "lateral_forces",
    "lattice_period",
    "rayleigh_period",
    "seismic_coefficient",
    "seismic_importance",
    "site_coefficients",
]
